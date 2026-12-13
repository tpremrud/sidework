"""Store and check small personal search golden sets locally."""

import argparse
from collections import Counter
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata


SCHEMA = "sidework.search-checks.v1"
SNAPSHOT = "sidework.search-checks.snapshot.v1"
ASSIGNMENT = "sidework.search-checks.assignment.v1"
REPLY = "sidework.search-checks.reply.v1"
CANDIDATE = "sidework.search-checks.candidate.v1"
REGRESSION = "sidework.search-regression.v1"
FILE_LIMIT = 262_144
SNAPSHOT_LIMIT = 1_048_576
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
DIGEST = re.compile(r"[0-9a-f]{64}")
UNSAFE = re.compile(
    r"[\\/]|\b(?:https?|file|mailto):|\b(?:[a-z0-9-]+\.)+[a-z]{2,63}\b|\b[\w.+-]+@[\w.-]+\b"
    r"|\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b"
    r"|(?<![a-z0-9])(?:sk-[a-z0-9]|pk_(?:live|test)_|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|npm_|ya29\.|eyJ[a-z0-9_-]+\.)"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\b(?:bearer\s+|(?:api[_ -]?key|password|token)\s*[:=])",
    re.IGNORECASE,
)
ROW_KEYS = {"id", "query", "expected", "before", "after"}
ROW_KEYS_WITH_ALTERNATIVES = ROW_KEYS | {"alternatives"}
REVIEW_OUTCOMES = ("lost", "gained", "stayed_right", "both_wrong")
CANDIDATE_OUTCOMES = ("fixed_loss", "lost_win", "new_regression", "corrected_other", "still_right", "wrong", "missing")


class Invalid(ValueError):
    """An actionable error whose text never echoes an input value or path."""


def require(ok, message):
    if not ok:
        raise Invalid(message)


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "JSON contains a duplicate key.")
    return result


def reject_constant(_):
    raise Invalid("JSON numbers must be finite.")


def parse(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    except Invalid:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Invalid("Expected valid UTF-8 JSON.") from None


def checked_string(value, label, limit, identifier=False):
    valid = (type(value) is str and 0 < len(value) <= limit and value.isprintable()
             and value == value.strip() and not UNSAFE.search(unicodedata.normalize("NFKC", value)))
    if valid and identifier:
        valid = bool(ID.fullmatch(value))
    require(valid, f"{label} must be a short, safe {'identifier' if identifier else 'string'}.")
    return value


def require_digest(value):
    require(type(value) is str and DIGEST.fullmatch(value), "Expected a full lowercase SHA-256 ID.")
    return value


def checked_rows(rows):
    require(type(rows) is list and 1 <= len(rows) <= 100, "Provide 1 to 100 golden-set rows.")
    ids = set()
    for row in rows:
        require(type(row) is dict and set(row) in (ROW_KEYS, ROW_KEYS_WITH_ALTERNATIVES),
                "Each row needs id, query, expected, before and after.")
        identifier = checked_string(row["id"], "Query ID", 64, identifier=True)
        require(identifier.casefold() not in ids, "Query IDs must be distinct even ignoring case.")
        ids.add(identifier.casefold())
        checked_string(row["query"], "Query", 120)
        for field in ("expected", "before", "after"):
            checked_string(row[field], "Product ID", 64, identifier=True)
        alternatives = row.get("alternatives", [])
        require(type(alternatives) is list and len(alternatives) <= 100, "Provide up to 100 alternative product IDs.")
        seen = {row["expected"]}
        for value in alternatives:
            product_id = checked_string(value, "Alternative product ID", 64, identifier=True)
            require(product_id not in seen, "Alternative product IDs must be distinct and exclude the expected ID.")
            seen.add(product_id)
    return rows


def read_file(path, limit=FILE_LIMIT):
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as file:
        info = os.fstat(file.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit,
                "Expected a small, nonempty regular file.")
        raw = file.read(limit + 1)
    require(len(raw) == info.st_size, "File changed while reading.")
    return raw


def directory(path, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(stat.S_ISDIR(path.lstat().st_mode), "Expected a local search-check directory.")
    return path


def store():
    default = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "sidework"
    return Path(os.environ.get("SIDEWORK_DATA_DIR", default)).expanduser().resolve() / "search-checks"


def present(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def fsync_folder(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(path, data):
    """Create once, then let an exact replay reuse the original bytes."""
    if not present(path):
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".stage-") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            try:
                os.link(file.name, path)
                fsync_folder(path.parent)
            except OSError as error:
                if error.errno != errno.EEXIST:
                    raise
    require(read_file(path, limit=len(data)) == data, "This saved artifact already has different evidence.")


def import_run(root, path, name):
    name = checked_string(name, "Run name", 64)
    try:
        lines = read_file(path, limit=SNAPSHOT_LIMIT).decode("utf-8").removesuffix("\n").split("\n")
    except UnicodeDecodeError:
        raise Invalid("Provide a UTF-8 JSONL file.") from None
    require(1 <= len(lines) <= 100, "Provide 1 to 100 golden-set rows.")
    snapshot = {"schema": SNAPSHOT, "name": name, "rows": checked_rows([parse(line) for line in lines])}
    raw = canonical(snapshot)
    run_id = sha(raw)
    directory(root, create=True)
    check = directory(root / run_id, create=True)
    publish(check / "snapshot.json", raw)
    fsync_folder(root)
    return run_id


def snapshot_from(root, run_id):
    check = directory(directory(root) / require_digest(run_id))
    raw = read_file(check / "snapshot.json", limit=SNAPSHOT_LIMIT)
    require(sha(raw) == run_id, "The saved snapshot failed its integrity check.")
    state = parse(raw)
    require(type(state) is dict and set(state) == {"schema", "name", "rows"}
            and state["schema"] == SNAPSHOT, "Invalid saved snapshot.")
    checked_string(state["name"], "Run name", 64)
    checked_rows(state["rows"])
    require(canonical(state) == raw, "Invalid saved snapshot.")
    return check, state


def matches_rule(row, actual, rule):
    return actual == row["expected"] or (rule == "accepted" and actual in row.get("alternatives", ()))


def outcome(row, rule):
    was_right = matches_rule(row, row["before"], rule)
    is_right = matches_rule(row, row["after"], rule)
    return {(True, False): "lost", (False, True): "gained",
            (True, True): "stayed_right", (False, False): "both_wrong"}[was_right, is_right]


def rule_fields(rows, rule):
    if rule == "accepted" or any(row.get("alternatives") for row in rows):
        return {"rule": rule}
    return {}


def result(**fields):
    return {"schema": SCHEMA, "status": "verified", **fields}


def overview(run_id, state):
    return {"run_id": run_id, "name": state["name"], "total": len(state["rows"])}


def show(root, run_id, candidate_id=None, rule="target"):
    check, state = snapshot_from(root, run_id)
    versions = saved_versions(check, run_id, state["rows"], rule)
    selected = None
    if candidate_id is not None:
        require_digest(candidate_id)
        selected = next((item for item in versions if item["candidate_id"] == candidate_id), None)
        require(selected is not None, "Candidate does not belong to this run.")
    rows = [{**row, "outcome": outcome(row, rule)} for row in state["rows"]]
    counts = Counter(row["outcome"] for row in rows)
    first = next((row["id"] for row in rows if row["outcome"] == "lost"), rows[0]["id"])
    return result(
        **overview(run_id, state), before_matches=counts["lost"] + counts["stayed_right"],
        after_matches=counts["gained"] + counts["stayed_right"],
        counts={kind: counts[kind] for kind in REVIEW_OUTCOMES}, selected_id=first, rows=rows,
        candidates=[{key: item[key] for key in ("version", "candidate_id")} for item in versions],
        latest_candidate_id=versions[-1]["candidate_id"] if versions else None, candidate=selected,
        **rule_fields(state["rows"], rule),
    )


def regression_pair(root, run_id, candidate_id, rule, case_id, pin_id):
    require(case_id != pin_id, "Choose different regression and protected cases.")
    run = show(root, run_id, candidate_id, rule)
    candidate = run["candidate"]
    baseline = {row["id"]: row for row in run["rows"]}
    reviewed = {row["id"]: row for row in candidate["rows"]}
    require(case_id in baseline and pin_id in baseline, "Both cases must belong to this run.")
    require(reviewed[case_id]["outcome"] in ("lost_win", "new_regression"),
            "The selected case must be a lost win or new regression under this rule.")
    pinned = baseline[pin_id]
    require(any(outcome(pinned, mode) == "gained" for mode in ("target", "accepted"))
            and matches_rule(pinned, reviewed[pin_id]["actual"], rule),
            "The protected case must be a gain that still matches in this candidate under this rule.")

    cases = []
    for role, row_id in (("regression", case_id), ("protected", pin_id)):
        row = reviewed[row_id]
        alternatives = baseline[row_id].get("alternatives", []) if rule == "accepted" else []
        cases.append({
            "role": role, "alternatives": alternatives,
            **{key: row[key] for key in ("id", "query", "expected", "actual", "outcome")},
        })
    return {
        "schema": REGRESSION, "label": "Disclosed regression examples", "rule": rule, "cases": cases,
        **{key: candidate[key] for key in ("run_id", "candidate_id", "version", "assignment_sha256")},
    }


def assignment(run_id, rows):
    public = {"schema": ASSIGNMENT, "rows": [{"id": row["id"], "query": row["query"]} for row in rows]}
    return {**public, "assignment_sha256": sha(canonical({**public, "run_id": run_id}))}


def results_from(rows, entries):
    ids = {row["id"] for row in rows}
    require(type(entries) is list and len(entries) <= len(rows), "Expected a results array for this run.")
    results = {}
    for entry in entries:
        require(type(entry) is dict and set(entry) == {"id", "actual"}, "Each result needs id and actual.")
        key = checked_string(entry["id"], "Query ID", 64, identifier=True)
        require(key in ids and key not in results, "Reply contains an unknown or duplicate query ID.")
        results[key] = checked_string(entry["actual"], "Actual product ID", 64, identifier=True)
    return results


def candidate_outcome(row, actual, matches, rule):
    if actual is None:
        return "missing"
    transition = outcome(row, rule)
    if matches:
        return {"lost": "fixed_loss", "both_wrong": "corrected_other"}.get(transition, "still_right")
    return {"gained": "lost_win", "stayed_right": "new_regression"}.get(transition, "wrong")


def candidate_result(rows, supplied, run_id, candidate_id, version, task_sha, rule):
    entries = []
    matches = 0
    for row in rows:
        actual = supplied.get(row["id"])
        matched = matches_rule(row, actual, rule)
        matches += matched
        entries.append({
            "id": row["id"], "query": row["query"], "expected": row["expected"], "actual": actual,
            "outcome": candidate_outcome(row, actual, matched, rule),
        })
    counts = Counter(row["outcome"] for row in entries)
    return result(
        run_id=run_id, candidate_id=candidate_id, version=version, assignment_sha256=task_sha,
        coverage="incomplete" if counts["missing"] else "complete", matched=matches, total=len(rows),
        counts={kind: counts[kind] for kind in CANDIDATE_OUTCOMES}, rows=entries, **rule_fields(rows, rule),
    )


def candidate_paths(check, version):
    return check / f"candidate-{version}.pin", check / f"candidate-{version}.json"


def read_pin(marker):
    try:
        pin = read_file(marker, 65).decode("ascii")
    except UnicodeDecodeError:
        raise Invalid("The saved candidate pin is invalid.") from None
    require(len(pin) == 65 and pin.endswith("\n"), "The saved candidate pin is invalid.")
    return require_digest(pin[:-1])


def saved_candidate(check, run_id, rows, version, rule="target"):
    marker, body = candidate_paths(check, version)
    if not present(marker) and not present(body):
        return None
    require(present(marker) and present(body), "A saved candidate is incomplete. Check the original reply again.")
    candidate_id = read_pin(marker)
    raw = read_file(body)
    require(sha(raw) == candidate_id, "The saved candidate failed its integrity check.")
    payload = parse(raw)
    task_sha = assignment(run_id, rows)["assignment_sha256"]
    require(type(payload) is dict and set(payload) == {"schema", "run_id", "version", "assignment_sha256", "results"}
            and payload["schema"] == CANDIDATE and payload["run_id"] == run_id
            and type(payload["version"]) is int and payload["version"] == version
            and payload["assignment_sha256"] == task_sha,
            "Saved candidate belongs to different evidence.")
    supplied = results_from(rows, payload["results"])
    require(canonical(payload) == raw, "Invalid saved candidate.")
    return candidate_result(rows, supplied, run_id, candidate_id, version, task_sha, rule)


def saved_versions(check, run_id, rows, rule="target"):
    first = saved_candidate(check, run_id, rows, 1, rule)
    second = saved_candidate(check, run_id, rows, 2, rule)
    require(first is not None or second is None, "The first candidate version is missing.")
    return [item for item in (first, second) if item is not None]


def check_reply(root, run_id, path, version):
    check, snapshot = snapshot_from(root, run_id)
    rows = snapshot["rows"]
    task_sha = assignment(run_id, rows)["assignment_sha256"]
    try:
        reply = parse(read_file(path).decode("utf-8"))
    except UnicodeDecodeError:
        raise Invalid("Provide a UTF-8 reply file.") from None
    require(type(reply) is dict and set(reply) == {"schema", "assignment_sha256", "results"}
            and reply["schema"] == REPLY and reply["assignment_sha256"] == task_sha,
            "Reply does not match this run's exported assignment.")
    supplied = results_from(rows, reply["results"])
    payload = {
        "schema": CANDIDATE, "run_id": run_id, "version": version, "assignment_sha256": task_sha,
        "results": [{"id": key, "actual": supplied[key]} for key in sorted(supplied)],
    }
    raw = canonical(payload)
    marker, body = candidate_paths(check, version)
    other_marker, other_body = candidate_paths(check, 3 - version)
    restoring_both = present(marker) and not present(body) and present(other_marker) and not present(other_body)
    if restoring_both:
        read_pin(other_marker)
    else:
        other = saved_candidate(check, run_id, rows, 3 - version)
        if version == 2:
            require(other is not None, "Check candidate version 1 before using version 2.")
        else:
            require(other is None or present(marker), "The first candidate version is missing.")
    require(not present(body) or present(marker), "The saved candidate pin is missing.")
    publish(marker, (sha(raw) + "\n").encode())
    publish(body, raw)
    if restoring_both:
        require(present(other_body), "Candidate restored. Check the other version with its original reply.")
    return saved_versions(check, run_id, rows)[version - 1]


def list_runs(root):
    runs, unavailable = [], []
    if present(root):
        for path in directory(root).iterdir():
            if not DIGEST.fullmatch(path.name):
                continue
            try:
                check, state = snapshot_from(root, path.name)
                saved_versions(check, path.name, state["rows"])
                runs.append(overview(path.name, state))
            except (OSError, Invalid):
                unavailable.append(path.name)
    runs.sort(key=lambda item: (item["name"].casefold(), item["run_id"]))
    return result(runs=runs, unavailable_run_ids=sorted(unavailable))


def invalid_result(message):
    return {"schema": SCHEMA, "status": "invalid", "error": message}


class SearchParser(argparse.ArgumentParser):
    def error(self, _message):
        sys.stdout.buffer.write(canonical(invalid_result("Invalid arguments. Use --help for the local commands.")))
        raise SystemExit(1)


def main():
    parser = SearchParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("import")
    new.add_argument("file", type=Path)
    new.add_argument("--name", required=True)
    commands.add_parser("list")
    opened = commands.add_parser("show")
    opened.add_argument("run_id")
    opened.add_argument("--candidate")
    opened.add_argument("--rule", choices=("target", "accepted"), default="target")
    commands.add_parser("export").add_argument("run_id")
    grading = commands.add_parser("check")
    grading.add_argument("run_id")
    grading.add_argument("reply", type=Path)
    grading.add_argument("--version", type=int, choices=(1, 2), default=1)
    pair = commands.add_parser("pair", help="Read two intentionally disclosed regression examples.")
    pair.add_argument("run_id")
    pair.add_argument("--candidate", required=True)
    pair.add_argument("--rule", choices=("target", "accepted"), required=True)
    pair.add_argument("--case", required=True)
    pair.add_argument("--pin", required=True)
    args = parser.parse_args()
    try:
        root = store()
        if args.command == "import":
            data = show(root, import_run(root, args.file, args.name))
        elif args.command == "list":
            data = list_runs(root)
        elif args.command == "export":
            _, snapshot = snapshot_from(root, args.run_id)
            data = assignment(args.run_id, snapshot["rows"])
        elif args.command == "check":
            data = check_reply(root, args.run_id, args.reply, args.version)
        elif args.command == "pair":
            data = regression_pair(root, args.run_id, args.candidate, args.rule, args.case, args.pin)
        else:
            data = show(root, args.run_id, args.candidate, args.rule)
    except (Invalid, OSError) as error:
        message = str(error) if isinstance(error, Invalid) else "Could not access the local search-check file."
        sys.stdout.buffer.write(canonical(invalid_result(message)))
        return 1
    sys.stdout.buffer.write(canonical(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
