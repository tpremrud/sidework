"""Validate inert answer data before it can enter the library. Never echo untrusted errors or prose."""
from datetime import datetime
import json
from pathlib import Path
import re

from experiment_plan import fields, no_credentials, read_file, require, unique_fields
from worker import digest, encoded

REASONS = {"declined": "Agent declined", "invalid": "Invalid answer", "uncertain": "Answer unconfirmed",
           "missing": "No answer returned"}
MAX_RETURN = 262144


def read_return(path):
    try:
        require(isinstance(path, str) and not re.search(r"[\x00-\x1f\x7f]", path)
                and (not path.startswith("~") or path.startswith("~/")), "Choose a local JSON file")
        location = Path(path).expanduser()
        require(location.suffix == ".json", "Choose the returned .json file")
        file = location.parent.resolve() / location.name
        no_credentials(str(file))
        raw = read_file(file.parent, file.name, MAX_RETURN)
        bundle = json.loads(raw.decode(), object_pairs_hook=unique_fields)
        no_credentials(json.dumps(bundle, ensure_ascii=False))
    except (UnicodeError, json.JSONDecodeError, RuntimeError, OSError, RecursionError):
        raise ValueError("Check the returned UTF-8 JSON document") from None
    fields(bundle, "version run task_sha256 producer answers", "the return")
    require(bundle["version"] == "sidework.answers/1", "Unsupported return version")
    require(type(bundle["run"]) is str and re.fullmatch("[a-f0-9]{32}", bundle["run"]), "Invalid assignment ID")
    require(type(bundle["producer"]) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,47}", bundle["producer"]),
            "Use a short agent label")
    require(type(bundle["answers"]) is list and len(bundle["answers"]) <= 20, "Expected up to 20 answers")
    return str(file), raw, bundle


def timestamp(value):
    try:
        require(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(Z|\+00:00)", value),
                "Use UTC timestamps")
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Use UTC timestamps") from None


def validate_output(output, schema):
    require(type(output) is dict and set(output) == set(schema["required"]), "Unexpected answer fields")
    for key, rule in schema["properties"].items():
        value = output[key]
        if rule["type"] == "integer":
            limit = {"issued": 4, "checks": 2, "eft": 2}.get(key, 1) * 10**12
            require(type(value) is int and abs(value) <= limit, "Expected a whole number within task limits")
        elif rule["type"] == "object":
            validate_output(value, rule)
        elif rule["type"] == "array":
            require(type(value) is list and len(value) <= 12, "Expected up to 12 citations")
            for item in value:
                validate_output(item, rule["items"])
        else:
            require(type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", value),
                    "Use a short citation ID")


def payload(task, item, producer, row):
    """Construct the common immutable output from an assignment, not from claimed case or grade fields."""
    answer = row.get("output")
    record = {k: item[k] for k in ("id", "case_id", "variant", "attempt", "input_sha256")}
    record.update(run=task["run"], task=task["task"], producer=producer, status=row["status"],
                  started_at=row.get("started_at"), finished_at=row.get("finished_at"), usage=row.get("usage"),
                  output_sha256=digest(encoded(answer)) if answer is not None else None)
    return {"case_id": item["case_id"], "variant": item["variant"], "answer": answer, "record": record}


def validate_return(task, bundle):
    expected = {item["id"]: item for item in task["items"]}
    received = {}
    for row in bundle["answers"]:
        keys = "id input_sha256 status started_at finished_at output"
        fields(row, keys + (" usage" if type(row) is dict and "usage" in row else ""), "a returned answer")
        require(type(row["id"]) is str and row["id"] in expected, "Unknown job ID")
        require(row["id"] not in received, "Duplicate job ID")
        item = expected[row["id"]]
        require(item["input_sha256"] == row["input_sha256"], "Answer belongs to another input")
        require(timestamp(row["started_at"]) <= timestamp(row["finished_at"]), "Check answer times")
        if "usage" in row:
            usage = row["usage"]
            require(type(usage) is dict and usage and set(usage) <= {"input_tokens", "output_tokens", "cost_microusd"}
                    and all(type(x) is int and 0 <= x <= 10**12 for x in usage.values()), "Check reported usage")
        require(type(row["status"]) is str and row["status"] in ("answered", "declined", "invalid", "uncertain"),
                "Unsupported answer status")
        if row["status"] == "answered":
            validate_output(row["output"], item["schema"])
        else:
            require(row["output"] is None, "Use null for an unavailable answer")
        received[item["id"]] = row
    return [payload(task, item, bundle["producer"], received.get(item["id"], {"status": "missing"}))
            for item in task["items"]]
