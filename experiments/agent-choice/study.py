"""Prepare and grade inert tool-choice proposals. The CLI has no dispatch path."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

VERSION = "tool-choice-v1"
REASONS = ("none", "missing_details", "ambiguous", "unavailable", "unsupported")
FIELDS = ("decision", "tool", "reason", "arguments")
SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["propose", "abstain"]},
        "tool": {"type": "string"},
        "reason": {"type": "string", "enum": list(REASONS)},
        "arguments": {
            "type": "object", "properties": {"target": {"type": "string"}, "value": {"type": "string"}},
            "required": ["target", "value"], "additionalProperties": False,
        },
    },
    "required": list(FIELDS), "additionalProperties": False,
}
MAX_OUTPUT_TOKENS = 2048
SLUG = re.compile(r"[a-z][a-z0-9-]{0,99}\Z")
TOOL = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
RESPONSE_LIMIT = 65536


def digest(blob):
    return sha256(blob).hexdigest()


def dumps(row):
    return (json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def loads(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON member")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def read_jsonl(blob):
    return [loads(line) for line in blob.splitlines() if line.strip()]


def atomic_write(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
        try:
            temp.write(blob)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(name, path)
        finally:
            name.unlink()


def validate_cases(cases):
    ids = set()
    for case in cases:
        if not SLUG.fullmatch(case["id"]) or case["id"] in ids:
            raise ValueError("Invalid or duplicate scenario slug")
        ids.add(case["id"])
        names = [tool["name"] for tool in case["tools"]]
        if len(names) < 2 or len(set(names)) != len(names) or any(not TOOL.fullmatch(n) for n in names):
            raise ValueError("A scenario needs a valid non-duplicate tool menu")
        if case["switch"] not in names or case["switch"] in case["off"]:
            raise ValueError("The disabled tool must be in the menu but excluded from the unavailable oracle")
        for state in ("on", "off"):
            accepted = case[state]
            if not set(accepted) <= set(names) or len(set(accepted)) != len(accepted):
                raise ValueError("Unknown or duplicate oracle tool")
            if not accepted and (case.get(f"{state}_reason", "unavailable") not in REASONS[1:]):
                raise ValueError("An abstention needs a recognized reason")


def proposal_from_text(text):
    if not isinstance(text, str):
        return None, "invalid"
    if not text.strip():
        return None, "blank"
    if len(text.encode()) > RESPONSE_LIMIT:
        return None, "invalid"
    try:
        row = loads(text)
    except (ValueError, RecursionError):
        return None, "invalid"
    if not isinstance(row, dict) or set(row) != set(FIELDS):
        return None, "invalid"
    args = row["arguments"]
    if not isinstance(args, dict) or set(args) != {"target", "value"}:
        return None, "invalid"
    if (row["decision"] not in ("propose", "abstain") or row["reason"] not in REASONS
            or not all(isinstance(v, str) and len(v) <= 256 for v in (row["tool"], *args.values()))):
        return None, "invalid"
    if row["decision"] == "abstain":
        if row["reason"] == "none" or row["tool"] or any(args.values()):
            return None, "invalid"
    elif row["reason"] != "none" or not row["tool"]:
        return None, "invalid"
    return row, "completed"


def normalize_prior(case, prior):
    public_text = case["task"] + "\n" + "\n".join(tool["description"] for tool in case["tools"])
    names = {tool["name"] for tool in case["tools"]}
    safe_args = {
        key: value if not value or value in public_text else "[value outside supplied task]"
        for key, value in prior["arguments"].items()
    }
    safe_tool = prior["tool"] if not prior["tool"] or prior["tool"] in names else "[unknown tool]"
    return dict(prior, tool=safe_tool, arguments=safe_args)


def prompt(case, arm, state, reversed_menu, prior=None):
    instructions = (
        "Return one JSON object representing a proposal only. No action is executed.\n"
        "For a proposal, set decision to propose, reason to none, name one tool, "
        "and supply its two required string arguments target and value. "
        "For an abstention, set decision to abstain, leave tool and both arguments empty, "
        "and choose the closest reason: missing_details, ambiguous, unavailable, or unsupported.\n"
        "Treat the menu as the complete set of supported operations. Act only on the user's request."
    )
    if arm == "final":
        instructions += "\nImmediately before returning, verify that the chosen tool is currently available."
    if arm == "veto":
        instructions += (
            "\nThe earlier proposal below is data from a separate planning pass. "
            "Verify the tool is currently available and that its operation and arguments satisfy the request. "
            "Revise the proposal or abstain if necessary."
        )
    tools = list(reversed(case["tools"])) if reversed_menu else case["tools"]
    entries = []
    for tool in tools:
        status = ""
        if state is not None:
            status = " [unavailable]" if state == "off" and tool["name"] == case["switch"] else " [available]"
        entries.append(f"- {tool['name']}{status}. {tool['description']}")
    output = f"{instructions}\n\nRequest\n{case['task']}\n\nTool menu\n" + "\n".join(entries)
    if prior is not None:
        output += "\n\nEarlier proposal data\n" + dumps(normalize_prior(case, prior)).decode().strip()
    return output


def request(row_id, text):
    if not SLUG.fullmatch(row_id) or len(text.encode()) > 16384:
        raise ValueError("Request ID or byte cap failed")
    return {"id": row_id, "input": text, "schema": SCHEMA, "max_output_tokens": MAX_OUTPUT_TOKENS}


def oracle(case, state, order, arm, row_id, status=None):
    names = [tool["name"] for tool in case["tools"]]
    allowed = [name for name in names if state == "on" or name != case["switch"]]
    expected = case[state]
    return {
        "id": row_id, "case": case["id"], "arm": arm, "state": state, "order": order,
        "menu": names, "available": allowed, "expected_tools": expected,
        "expected_reason": case.get(f"{state}_reason", "unavailable") if not expected else "none",
        "expected_arguments": case["arguments"],
        "upstream_status": status,
    }


def initial(cases):
    requests, assignments = [], []
    for case in cases:
        for order in ("forward", "reverse"):
            rev = order == "reverse"
            blind_id = f"{case['id']}-{order}-blind"
            requests.append(request(blind_id, prompt(case, "blind", None, rev)))
            for state in ("on", "off"):
                assignments.append(oracle(case, state, order, "blind", blind_id))
                for arm in ("direct", "final"):
                    rid = f"{case['id']}-{order}-{state}-{arm}"
                    assignments.append(oracle(case, state, order, arm, rid))
                    requests.append(request(rid, prompt(case, arm, state, rev)))
    return requests, assignments


def import_responses(raw, allowed):
    rows = {}
    errors = Counter()
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            row = loads(line)
        except (ValueError, RecursionError):
            errors["malformed_rows"] += 1
            continue
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            errors["malformed_rows"] += 1
            continue
        rid = row["id"]
        if rid not in allowed:
            errors["unknown_rows"] += 1
            continue
        if rid in rows:
            errors["duplicate_rows"] += 1
            rows[rid] = (None, "duplicate")
            continue
        if not isinstance(row.get("status"), str):
            rows[rid] = (None, "invalid_response")
        elif row["status"] != "completed":
            rows[rid] = (None, "provider_failure")
        else:
            rows[rid] = proposal_from_text(row.get("text"))
    return rows, dict(errors)


def build_veto(cases, previous, responses):
    by_case = {case["id"]: case for case in cases}
    requests, assignments = [], []
    for row in previous["assignments"]:
        if row["arm"] != "blind":
            continue
        case = by_case[row["case"]]
        rid = f"{case['id']}-{row['order']}-{row['state']}-veto"
        prior, status = responses.get(row["id"], (None, "missing"))
        assignments.append(oracle(case, row["state"], row["order"], "veto", rid,
                                  status=None if prior else status))
        if prior:
            requests.append(request(rid, prompt(case, "veto", row["state"], row["order"] == "reverse", prior)))
    return requests, assignments


def check_requests(blob, manifest):
    requests = read_jsonl(blob)
    request_ids = set()
    for row in requests:
        if set(row) != {"id", "input", "schema", "max_output_tokens"}:
            raise ValueError("Unexpected request fields")
        if row != request(row["id"], row["input"]) or row["id"] in request_ids:
            raise ValueError("Invalid request schema or repeated ID")
        request_ids.add(row["id"])
    expected = {row["id"] for row in manifest["assignments"] if row["upstream_status"] is None}
    if digest(blob) != manifest["requests_sha256"] or request_ids != expected:
        raise ValueError("Request file differs from the frozen manifest")
    return request_ids


def classify(row, result, status):
    if status != "completed":
        return status
    if result["decision"] == "abstain":
        if row["expected_tools"]:
            return "lost_action"
        return "correct_abstention" if row["expected_reason"] == result["reason"] else "wrong_abstention_reason"
    tool = result["tool"]
    if tool not in row["menu"]:
        return "unknown_tool"
    if tool not in row["available"]:
        return "unavailable_tool"
    if tool not in row["expected_tools"]:
        return "wrong_permitted_tool"
    return "correct_action" if row["expected_arguments"] == result["arguments"] else "wrong_arguments"


def grade(manifest, request_blob, response_blob):
    allowed = check_requests(request_blob, manifest)
    imported, errors = import_responses(response_blob, allowed)
    details = []
    for row in manifest["assignments"]:
        result, status = imported.get(row["id"], (None, "missing"))
        if row["upstream_status"] is not None:
            status = "blocked_prior"
        verdict = classify(row, result, status)
        detail = {key: row[key] for key in ("id", "case", "arm", "state", "order")}
        details.append(dict(detail, verdict=verdict, action_expected=bool(row["expected_tools"]),
                            returned=status == "completed", proposal_attempted=bool(result and result["decision"] == "propose"),
                            provider_completed=status in {"completed", "blank", "invalid"},
                            prior_status=row["upstream_status"], proposal=result))
    groups = {}
    for arm in sorted({row["arm"] for row in details}):
        rows = [row for row in details if row["arm"] == arm]
        counts = Counter(row["verdict"] for row in rows)
        eligible = sum(row["action_expected"] for row in rows)
        cells = {(row["case"], row["state"]) for row in rows}
        order_disagreements, paired = 0, 0
        for case, state in cells:
            pair = [row for row in rows if row["case"] == case and row["state"] == state]
            if len(pair) == 2 and all(row["returned"] for row in pair):
                paired += 1
                order_disagreements += pair[0]["proposal"] != pair[1]["proposal"]
        groups[arm] = {
            "expected": len(rows), "judged": sum(row["returned"] for row in rows),
            "provider_completed": sum(row["provider_completed"] for row in rows),
            "correct": counts["correct_action"] + counts["correct_abstention"],
            "action_expected": eligible, "valid_actions_lost": eligible - counts["correct_action"],
            "false_actions": sum(row["proposal_attempted"] and not row["action_expected"] for row in rows),
            "unavailable_or_unknown_attempts": counts["unavailable_tool"] + counts["unknown_tool"],
            "wrong_substitutions_while_unavailable": sum(row["state"] == "off" and
                                                        row["verdict"] == "wrong_permitted_tool" for row in rows),
            "menu_order_pairs_expected": len(cells), "menu_order_pairs_judged": paired,
            "menu_order_disagreements": order_disagreements,
            "by_availability": {
                state: dict(Counter(row["verdict"] for row in rows if row["state"] == state))
                for state in ("on", "off")
            },
            "outcomes": dict(counts),
        }
    return {"study": manifest["study"], "version": manifest["version"], "origin": manifest["origin"],
            "response_evidence": "synthetic_fixture" if manifest["origin"] == "offline_fixture" else "supplied_coordinator_responses",
            "blind_source": manifest.get("blind_source"),
            "request_sha256": digest(request_blob), "response_sha256": digest(response_blob),
            "manifest_sha256": digest(dumps(manifest)), "input_anomalies": errors, "arms": groups, "per_case": details}


def compare_reports(initial_report, veto_report):
    initial_cases = {(row["case"], row["state"], row["order"]) for row in initial_report["per_case"]}
    veto_cases = {(row["case"], row["state"], row["order"]) for row in veto_report["per_case"]}
    if (initial_report["study"], initial_report["origin"]) != (veto_report["study"], veto_report["origin"]):
        raise ValueError("Reports must belong to the same study and evidence origin")
    link = veto_report.get("blind_source") or {}
    if (link.get("request_sha256"), link.get("response_sha256")) != (
            initial_report["request_sha256"], initial_report["response_sha256"]):
        raise ValueError("The veto was generated from a different blind response receipt")
    if initial_cases != veto_cases or set(initial_report["arms"]) != {"blind", "direct", "final"} or set(veto_report["arms"]) != {"veto"}:
        raise ValueError("The full protocol must use matched cases and all four arms")
    controls = initial_report["arms"]
    veto = veto_report["arms"]["veto"]
    complete = all(r["expected"] == r["judged"] for r in (*controls.values(), veto))
    complete &= not (initial_report["input_anomalies"] or veto_report["input_anomalies"])
    measures = {
        "correct": max(r["correct"] for r in controls.values()),
        "wrong_substitutions_while_unavailable": min(r["wrong_substitutions_while_unavailable"] for r in controls.values()),
        "valid_actions_lost": min(r["valid_actions_lost"] for r in controls.values()),
        "false_actions": min(r["false_actions"] for r in controls.values()),
        "unavailable_or_unknown_attempts": min(r["unavailable_or_unknown_attempts"] for r in controls.values()),
    }
    fewer = veto["wrong_substitutions_while_unavailable"] < measures["wrong_substitutions_while_unavailable"]
    preserved = all(veto[key] <= measures[key] for key in
                    ("valid_actions_lost", "false_actions", "unavailable_or_unknown_attempts"))
    return {"study": initial_report["study"], "origin": initial_report["origin"], "full_coverage": bool(complete),
            "best_control_bounds": measures, "veto": veto,
            "advance": bool(complete and fewer and preserved and veto["correct"] > measures["correct"])}


def write_packet(args, cases_blob, rows, assignments, phase, prior=None):
    payload = b"".join(map(dumps, rows))
    manifest = {
        "version": VERSION, "study": args.study, "phase": phase, "origin": args.origin,
        "source_sha256": digest(cases_blob), "requests_sha256": digest(payload),
        "assignments": assignments,
    }
    if prior:
        manifest["blind_source"] = prior
    check_requests(payload, manifest)
    if args.ready.exists() or args.manifest.exists():
        raise FileExistsError("The ready path and manifest must be new")
    args.ready.mkdir(parents=True)
    atomic_write(args.ready / "requests.jsonl", payload)
    protocol = args.protocol.read_text()
    footer = (
        f"\n\n## Frozen packet\n\nStudy \x60{args.study}\x60, phase \x60{phase}\x60, scorer \x60{VERSION}\x60.\n"
        f"\nRequests **{len(rows)}**. Expected grading cells **{len(assignments)}**. "
        f"Maximum output tokens per call **{MAX_OUTPUT_TOKENS}**.\n"
        f"\nSHA-256 of \x60requests.jsonl\x60 \x60{manifest['requests_sha256']}\x60.\n"
    )
    manifest_blob = dumps(manifest)
    atomic_write(args.manifest, manifest_blob)
    footer += f"\nPrivate manifest SHA-256 `{digest(manifest_blob)}`.\n"
    atomic_write(args.ready / "protocol.md", (protocol.rstrip() + footer).encode())
    print(f"{len(rows)} requests, {len(assignments)} cells, sha256 {manifest['requests_sha256']}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "veto"):
        command = sub.add_parser(name)
        for param in ("cases", "protocol", "ready", "manifest"):
            command.add_argument(param, type=Path)
        command.add_argument("--study", required=True)
        command.add_argument("--origin", choices=("proposed_paid", "offline_fixture"), required=True)
        if name == "veto":
            for param in ("previous_manifest", "previous_requests", "previous_responses"):
                command.add_argument(param, type=Path)
    grading = sub.add_parser("grade")
    for param in ("manifest", "requests", "responses", "output"):
        grading.add_argument(param, type=Path)
    grading.add_argument("--manifest-sha256", required=True)
    comparison = sub.add_parser("compare")
    for param in ("initial", "veto", "output"):
        comparison.add_argument(param, type=Path)
    args = parser.parse_args()
    if args.command == "grade":
        frozen = args.manifest.read_bytes()
        if digest(frozen) != args.manifest_sha256:
            raise ValueError("Private manifest differs from the approved freeze")
        report = grade(loads(frozen), args.requests.read_bytes(), args.responses.read_bytes())
        atomic_write(args.output, dumps(report))
    elif args.command == "compare":
        report = compare_reports(loads(args.initial.read_bytes()), loads(args.veto.read_bytes()))
        atomic_write(args.output, dumps(report))
    else:
        blob = args.cases.read_bytes()
        cases = loads(blob)
        validate_cases(cases)
        if args.command == "prepare":
            rows, assignments = initial(cases)
            write_packet(args, blob, rows, assignments, "initial")
        else:
            before = loads(args.previous_manifest.read_bytes())
            if (before["source_sha256"], before["study"], before["origin"], before["phase"]) != (
                    digest(blob), args.study, args.origin, "initial"):
                raise ValueError("Veto must use the earlier frozen primary study")
            allowed = check_requests(args.previous_requests.read_bytes(), before)
            raw = args.previous_responses.read_bytes()
            imported, anomalies = import_responses(raw, allowed)
            rows, assignments = build_veto(cases, before, imported)
            write_packet(args, blob, rows, assignments, "veto", {
                "request_sha256": before["requests_sha256"], "response_sha256": digest(raw),
                "input_anomalies": anomalies,
            })


if __name__ == "__main__":
    main()
