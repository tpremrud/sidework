"""A standalone example agent. Pass task.json and a new answer path. Uses only the Python standard library."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path


def calculate(task, data):
    if task == "word-count-v1":
        return {"words": len(data["text"].split())}
    if task == "customs-deposits-v1":
        return {"gross_today": data["deposits"]["today"], "gross_mtd": data["deposits"]["mtd"]}
    if task != "daily-refunds-v1":
        raise ValueError("Unsupported example task")
    if "rows" in data:
        amounts = {row["id"]: row["cells"]["today"] for row in data["rows"]}
        selected = ["II_BUS_EFT", "II_IND_EFT", "V_BUS_EFT", "V_IND_EFT", "V_BUS_CHECK", "V_IND_CHECK"]
        evidence = [{"row": name, "column": "today", "value": amounts[name]} for name in selected]
        eft = amounts["V_BUS_EFT"] + amounts["V_IND_EFT"]
        checks = amounts["V_BUS_CHECK"] + amounts["V_IND_CHECK"]
        return {"numbers": {"eft": eft, "checks": checks, "issued": eft + checks}, "evidence": evidence}
    row = data["table_V"]
    eft = row["business_eft"] + row["individual_eft"]
    checks = row["business_checks"] + row["individual_checks"]
    return {"eft": eft, "checks": checks, "issued": eft + checks}


def answer(raw):
    task = json.loads(raw)
    if task["version"] != "sidework.task/1" or len(task["items"]) > 20:
        raise ValueError("Use a SideWork v1 task")
    records = []
    for item in task["items"]:
        started = datetime.now(timezone.utc)
        result = calculate(task["task"], item["data"])
        records.append({"id": item["id"], "input_sha256": item["input_sha256"], "status": "answered",
                        "started_at": started.isoformat(), "finished_at": datetime.now(timezone.utc).isoformat(),
                        "output": result})
    return {"version": "sidework.answers/1", "run": task["run"], "task_sha256": hashlib.sha256(raw).hexdigest(),
            "producer": "example-calculator", "answers": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    name = args.destination.name.casefold()
    if (name in ("task.json", "received.json", "receipt.json") or name.startswith(("grade-", "job-", ".pending-"))) \
            and args.destination.parent.samefile(args.task.resolve().parent):
        parser.error("Reserved task filename. Write your answers in a separate folder.")
    with args.task.open("rb") as stream:
        raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        parser.error("Task is too large")
    bundle = answer(raw)
    with os.fdopen(os.open(args.destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump(bundle, stream, indent=2)
        stream.write("\n")
