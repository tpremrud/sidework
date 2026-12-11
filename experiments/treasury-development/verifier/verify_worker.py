"""Independent read-only check, run after the model workers and blind readers finish."""

import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path
from uuid import UUID

GRADE_SHA = "dbc74b0beedb355a2f7d7972cfd8c53215d33838eead0a61b41e25383ef2bbaf"
FREEZE_SHAS = {
    "pilot": "655bdd04ac64e6745c88bc522b08b622c291786279f8a471278a7903fdbd1e8a",
    "diagnostic": "b3742069adb0374d81d4502bc1711ad74976835fedea95ac47071ed33c139bd9",
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    )


def read(path):
    return json.loads(path.read_bytes())


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def indexed(rows):
    by_id = {r["id"]: r for r in rows}
    require(len(by_id) == len(rows), "duplicate record IDs")
    return by_id


def facts(rating, ref):
    keys = set(ref["rubric"])
    require(set(rating["predicates"]) == keys, "reader predicate schema")
    require(
        all(type(v) is bool for v in rating["predicates"].values()), "predicate type"
    )
    require(type(rating["material_contradiction"]) is bool, "contradiction type")
    require(
        isinstance(rating["reason"], str) and rating["reason"].strip(),
        "missing reader reason",
    )
    return {
        **rating["predicates"],
        "material_contradiction": rating["material_contradiction"],
    }


def verify(root, boot):
    payload = root / "review"
    metadata = read(payload / "manifest.json")
    gradepath = payload / "grade.py"
    require(
        sha(gradepath.read_bytes()) == GRADE_SHA,
        "grader is not frozen validated version",
    )
    scoring = import_file("fixed_grade", gradepath)
    for name, h in metadata["review_files"].items():
        require(
            sha((payload / name).read_bytes()) == h, "review artifact changed: " + name
        )
    records = read(payload / "records.json")
    records_by_id = indexed(records)
    blind = read(payload / "reader-packet.json")
    blindmap = read(payload / "blind-map.json")
    r1, r2 = read(payload / "r1.json"), read(payload / "r2.json")
    adj = read(payload / "adj.json") if "adj.json" in metadata["review_files"] else {}
    saved = read(payload / "scores.json")
    scores = indexed(saved["scores"])
    mapping = blindmap["mapping"]
    items = indexed(blind["answers"])
    expected = {f"dev{d}-t{t}-{a}" for d in (1, 2) for t in range(1, 6) for a in "ABCD"}
    expected.update("diag-t4-" + a for a in "ABCD")
    require(
        set(records_by_id) == set(scores) == set(mapping.values()) == expected,
        "44-row coverage",
    )
    require(
        len(mapping) == len(expected)
        and set(mapping) == set(items) == set(r1) == set(r2),
        "review ID coverage",
    )
    require(
        blindmap["records_sha256"] == digest(records) == saved["records_sha256"],
        "records provenance",
    )
    require(
        blindmap["reader_packet_sha256"]
        == digest(blind)
        == saved["reader_packet_sha256"],
        "review package provenance",
    )
    require(
        saved["resolved"] is True and saved["input_count"] == len(expected),
        "unresolved or incomplete",
    )
    opaque_for = {key: opaque for opaque, key in mapping.items()}
    seen_boots = set(metadata["other_boots"])
    require(
        str(UUID(boot)) not in seen_boots, "verifier shares a structural smoke boot"
    )
    seen_boots.add(str(UUID(boot)))
    disputes, core_by_key, rows = {}, {}, {}
    counts = Counter()
    agreements = Counter()
    for group, freeze_sha in FREEZE_SHAS.items():
        mount = root / (group + "inputs")
        output = root / (group + "outputs")
        freeze_file = payload / (group + "-freeze.json")
        require(
            sha(freeze_file.read_bytes()) == freeze_sha, group + " manifest changed"
        )
        freeze = read(freeze_file)
        for name, h in freeze["sha256"].items():
            require(
                sha((mount / name).read_bytes()) == h,
                group + " snapshot bytes: " + name,
            )
        model_worker = import_file(
            "frozen_producer_" + group, mount / "common/model_worker.py"
        )
        counts[group + "_snapshot_files"] = len(freeze["sha256"])
        bindings = metadata["groups"][group]["cases"]
        require(
            {c + "-" + a for c, a in freeze["schedule"]} == set(bindings),
            "receipt coverage",
        )
        for case, arm in freeze["schedule"]:
            key = case + "-" + arm
            b = bindings[key]
            record = records_by_id[key]
            opaque = opaque_for[key]
            item = items[opaque]
            req_bytes = (mount / "cases" / case / "request.json").read_bytes()
            req = json.loads(req_bytes)
            packet = req["packet"]
            flag = record["gross_claim"]
            require(
                type(flag) is bool and digest(record["packet"]) == digest(packet),
                key + " reviewed packet",
            )
            if int(packet["task"]) == 5:
                require(flag == key.startswith("dev1-"), key + " gross/net assignment")
            ref = scoring.reference(packet, flag)
            review_case_id = digest([packet, flag if ref["task"] == 5 else None])[:14]
            require(item["case"] == review_case_id, key + " blind case assignment")
            review_case = dict(
                date=ref["case_date"],
                task=ref["task"],
                question=req["question"],
                rubric=ref["rubric"],
                cells=ref["available"],
                notes=ref["notes"],
            )
            require(
                digest(blind["cases"][review_case_id]) == digest(review_case),
                key + " blind case content",
            )
            raw_path = output / key / "result.json"
            answer = None
            if b["successful_vm"]:
                data = raw_path.read_bytes()
                raw = json.loads(data)
                observed = sha(data)
                require(
                    observed == b["export_sha"] == b["stdout"]["sha256"],
                    key + " saved/exported bytes",
                )
                stat = b["stdout"]
                require(
                    all(
                        raw[k] == stat[k]
                        for k in ("boot_id", "error", "start_ns", "end_ns")
                    ),
                    key + " producer metadata",
                )
                producer_boot = str(UUID(raw["boot_id"]))
                require(producer_boot not in seen_boots, key + " reused boot")
                seen_boots.add(producer_boot)
                nb = (
                    b""
                    if arm == "A"
                    else (mount / "notes" / arm / "note.md").read_bytes()
                )
                require(
                    raw["request_sha256"] == sha(req_bytes),
                    key + " request seen by producer",
                )
                require(
                    raw["note_sha256"] == (sha(nb) if nb else None),
                    key + " note seen by producer",
                )
                require(
                    raw["prompt_sha256"]
                    == sha(model_worker.prompt(req, nb.decode()).encode()),
                    key + " prompt seen by producer",
                )
                require(
                    raw["visible_row_ids"] == [r["id"] for r in packet["rows"]],
                    key + " displayed rows",
                )
                answer = raw["answer"]
                status = "saved_model_error" if raw["error"] is not None else "saved"
                if status == "saved":
                    reconstructed = json.loads(raw["raw"])
                    actions = []
                    for field, expression in list(reconstructed["numbers"].items()):
                        if not isinstance(expression, str):
                            continue
                        action = {"field": field, "expression": expression}
                        try:
                            value = model_worker.calculate(expression)
                            reconstructed["numbers"][field] = value
                            action["result"] = value
                        except (ValueError, SyntaxError) as exc:
                            action["error"] = type(exc).__name__
                        actions.append(action)
                    require(
                        digest(reconstructed) == digest(answer)
                        and digest(actions) == digest(raw["arithmetic"]),
                        key + " answer/calculator trace differs from raw model output",
                    )
                if raw["error"] is not None:
                    require(
                        record.get("technical_failure"),
                        key + " VM error missing from scoring data",
                    )
                else:
                    require(
                        not record.get("technical_failure"),
                        key + " unexpected technical failure",
                    )
                counts[group + "_exports"] += 1
            else:
                require(
                    not raw_path.exists() and b["export_sha"] is None,
                    key + " unexplained result after provider failure",
                )
                require(
                    record.get("technical_failure"),
                    key + " missing provider error designation",
                )
                status = "provider_failure_no_raw_or_boot"
            require(
                digest(record["answer"]) == digest(answer),
                key + " reviewed answer differs from Disk",
            )
            projected = (
                {
                    k: answer[k]
                    for k in ("numbers", "evidence", "explanation")
                    if k in answer
                }
                if isinstance(answer, dict)
                else answer
            )
            require(digest(item["answer"]) == digest(projected), key + " blind answer")
            one, two = facts(r1[opaque], ref), facts(r2[opaque], ref)
            diff = [k for k in one if one[k] != two[k]]
            agreements["component_decisions"] += len(one)
            agreements["component_agreements"] += len(one) - len(diff)
            selected = r1[opaque]
            if diff:
                require(opaque in adj, key + " unresolved reader disagreement")
                selected = adj[opaque]
                facts(selected, ref)
                disputes[opaque] = diff
            computed = scoring.grade(ref, answer, selected)
            score = scores[key]
            more = dict(
                opaque_id=opaque,
                task=ref["task"],
                case_date=ref["case_date"],
                numeric_correct=sum(computed["numeric"].values()),
                numeric_total=len(ref["numbers"]),
                evidence_correct=sum(computed["evidence"].values()),
                evidence_total=len(ref["groups"]),
                explanation_correct=sum(computed["explanation"].values()),
                explanation_total=len(ref["rubric"]),
                answer_missing=answer is None,
                technical_failure=record.get("technical_failure"),
            )
            for field, value in {**computed, **more}.items():
                require(
                    digest(score[field]) == digest(value),
                    key + " score mismatch: " + field,
                )
            core_by_key[key] = computed
            rows[key] = [status, computed["full"]]
            counts[group + "_unique_scores_verified"] += 1
    require(set(adj) == set(disputes), "adjudication scope differs from disagreement")
    require(
        {k: set(v) for k, v in saved["discordant_ids"].items()}
        == {k: set(v) for k, v in disputes.items()},
        "discordance report",
    )
    agreements.update(
        whole_output_agreements=len(expected) - len(disputes),
        whole_output_total=len(expected),
    )
    require(dict(agreements) == saved["reader_agreement"], "reader agreement totals")
    return dict(
        verified=True,
        boot_id=boot,
        grader_sha256=GRADE_SHA,
        counts=dict(counts),
        core_score_sha256=digest(core_by_key),
        unique_observed_producer_boots=sum(
            v for k, v in counts.items() if k.endswith("_exports")
        ),
        adjudicated_outputs=len(disputes),
        reader_agreement=dict(agreements),
        dispositions_and_full_pass=rows,
    )


if __name__ == "__main__":
    try:
        result = verify(
            Path("/mnt/archil"),
            Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "verified": False,
                    "error": type(exc).__name__,
                    "detail": str(exc)[:220],
                }
            )
        )
        raise SystemExit(1)
    print(json.dumps(result, sort_keys=True))
