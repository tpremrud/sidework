"""Exercise verifier with fake receipts and answers, including intentional failure cases."""

import argparse
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

from controller import GROUPS, prepare, save
from verify_worker import import_file, read, sha, verify

PFX = "sidework-five-task-development-20261211"


def expect_fail(what, run, text):
    try:
        run()
    except ValueError as exc:
        if text not in str(exc):
            raise
        return what
    raise AssertionError("Corruption accepted: " + what)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--evidence", type=Path, default=Path("/private/tmp/treasury191-evidence")
    )
    p.add_argument(
        "--grader", type=Path, default=Path("/private/tmp/treasury-dev-grader")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(exist_ok=False)
    sys.path.insert(0, str(a.grader))
    import blind_review

    fake = a.output / "fake"
    fake.mkdir()
    ratings = a.output / "fake-ratings"
    ratings.mkdir()
    blind = ratings / "blind"
    shutil.copy(a.evidence / "grade-frozen.py", fake / "grade-frozen.py")
    records = []
    for group in GROUPS:
        real = a.evidence / group
        dst = fake / group
        dst.mkdir()
        # Only the frozen PUBLIC inputs. No scored development or diagnostic outputs are read.
        for d in ("cases", "notes", "common"):
            shutil.copytree(
                real / d, dst / d, ignore=shutil.ignore_patterns("__pycache__")
            )
        freeze = (real / "freeze.json").read_bytes()
        (dst / "freeze.json").write_bytes(freeze)
        snapshot = PFX + "/freeze/" + sha(freeze)
        out = PFX + "/outputs/" + group + "-1234"
        save(dst / "namespace.json", {"snapshot": snapshot, "outputs": out})
        save(dst / "meter-after.json", {})
        (dst / "answers").mkdir()
        (dst / "receipts").mkdir()
        producer = import_file("rehearsal_producer", dst / "common/model_worker.py")
        for case, arm in json.loads(freeze)["schedule"]:
            key = case + "-" + arm
            req_bytes = (dst / "cases" / case / "request.json").read_bytes()
            req = json.loads(req_bytes)
            note = b"" if arm == "A" else (dst / "notes" / arm / "note.md").read_bytes()
            missing = key == "dev1-t1-A"
            errored = key == "dev1-t1-B"
            packet = req["packet"]
            flag = not case.startswith("dev2-")
            original = {
                "numbers": {"synthetic": "2+3"},
                "evidence": [],
                "explanation": "Synthetic test text.",
            }
            answer = {**original, "numbers": {"synthetic": 5}}
            if missing or errored:
                answer = None
            error = "synthetic model error" if errored else None
            stat = dict(boot_id=str(uuid4()), error=error, start_ns=100, end_ns=200)
            raw = {
                **stat,
                "answer": answer,
                "raw": json.dumps(original),
                "arithmetic": [
                    {"field": "synthetic", "expression": "2+3", "result": 5}
                ],
                "request_sha256": sha(req_bytes),
                "note_sha256": sha(note) if note else None,
                "prompt_sha256": sha(producer.prompt(req, note.decode()).encode()),
                "visible_row_ids": [r["id"] for r in packet["rows"]],
            }
            raw_bytes = (json.dumps(raw) + "\n").encode()
            if not missing:
                (dst / "answers" / (key + ".json")).write_bytes(raw_bytes)
            mounts = {
                "common": [snapshot + "/common", False],
                "input": [snapshot + "/cases/" + case, False],
                "weights": [PFX + "/model", False],
                "output": [out + "/" + key, True],
            }
            if arm != "A":
                mounts["memory"] = [snapshot + "/notes/" + arm, False]
            save(
                dst / "receipts" / (key + ".json"),
                dict(
                    returned_ns=222,
                    state="error" if missing else "completed",
                    exit=None if missing else 0,
                    stdout=""
                    if missing
                    else json.dumps({**stat, "sha256": sha(raw_bytes)}),
                    command="python3 -B /mnt/archil/common/model_worker.py",
                    egress="deny",
                    mounts=mounts,
                ),
            )
            records.append(
                {
                    "id": key,
                    "packet": packet,
                    "gross_claim": flag,
                    "answer": answer,
                    "technical_failure": (
                        "synthetic provider failure" if missing else error
                    ),
                }
            )
    save(ratings / "records.json", records)
    blind_review.export(records, blind)
    package = read(blind / "reader-packet.json")
    ids = read(blind / "blind-map.json")["mapping"]
    r1 = {
        i["id"]: {
            "predicates": dict.fromkeys(package["cases"][i["case"]]["rubric"], False),
            "material_contradiction": False,
            "reason": "Synthetic review, all omitted.",
        }
        for i in package["answers"]
    }
    r2 = json.loads(json.dumps(r1))
    disagreement = next(k for k, v in ids.items() if v == "dev1-t2-B")
    r2[disagreement]["material_contradiction"] = True
    adj = {disagreement: r1[disagreement]}
    for k, obj in (("r1", r1), ("r2", r2), ("adj", adj)):
        save(ratings / (k + ".json"), obj)
    scores = blind_review.apply(records, blind, r1, r2, adj)
    save(ratings / "scores.json", scores)
    root = a.output / "mounts"
    bundle, _ = prepare(fake, ratings, blind, root, PFX)
    boot = str(uuid4())

    def validate():
        return verify(root, boot)

    report = validate()
    checks = []
    # Change the expected answer verdict and re-bind the stub score file to the input manifest.
    f = bundle / "scores.json"
    old = f.read_bytes()
    scores["scores"][0]["full"] = True
    save(f, scores)
    manifest = bundle / "manifest.json"
    meta = read(manifest)
    meta["review_files"]["scores.json"] = sha(f.read_bytes())
    save(manifest, meta)
    checks.append(
        expect_fail(
            "edited score fails independent recompute", validate, "score mismatch: full"
        )
    )
    f.write_bytes(old)
    meta["review_files"]["scores.json"] = sha(old)
    save(manifest, meta)
    f = fake / "pilot/answers/dev1-t2-B.json"
    old = f.read_bytes()
    f.write_bytes(old + b" ")
    checks.append(
        expect_fail(
            "corrupt saved bytes fail producer SHA", validate, "saved/exported bytes"
        )
    )
    f.write_bytes(old)
    f = root / "pilotinputs/notes/B/note.md"
    old = f.read_bytes()
    f.write_bytes(old + b" ")
    checks.append(
        expect_fail("altered note fails frozen SHA", validate, "snapshot bytes")
    )
    f.write_bytes(old)
    reused = read(fake / "pilot/answers/dev1-t2-B.json")["boot_id"]
    checks.append(
        expect_fail(
            "reused verifier boot rejected", lambda: verify(root, reused), "reused boot"
        )
    )
    report = {
        "type": "synthetic_local_rehearsal",
        "provider_calls": 0,
        "counts": report["counts"],
        "disputes_handled": report["adjudicated_outputs"],
        "negative_tests_passed": checks,
    }
    save(a.output / "rehearsal-report.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
