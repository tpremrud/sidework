"""Build date-isolated worker inputs and a separate scorer-only answer file."""

import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile

HERE = Path(__file__).parent
MODEL_SHA = "fffa2c856422c743e572e3e926b191708ade54ff2fbb71b4c302648ce0f8d143"
EXCLUDED = {"2024-12-17", "2024-12-26", "2024-12-27", "2024-12-31"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def prepare(args):
    dest = args.phase
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "inputs").mkdir()
    sources = json.loads((args.raw / "sources.json").read_text())
    rows = {}
    for f in sources["files"]:
        name = f["file"]
        if name not in (
            "treasury-cash.json",
            "treasury-flow.json",
            "treasury-flow2.json",
        ):
            continue
        blob = (args.raw / name).read_bytes()
        assert sha(blob) == f["sha256"]
        rows[name] = json.loads(blob)["data"]
    flows = rows["treasury-flow.json"] + rows["treasury-flow2.json"]
    cash = rows["treasury-cash.json"]
    dates = sorted(
        {r["record_date"] for r in cash if r["record_date"].startswith(args.month)}
        - EXCLUDED,
        key=lambda d: sha(("sidework-treasury-190-v1/" + d).encode()),
    )[: args.count]
    assert len(dates) == args.count and args.count <= 10
    copyfile(args.book, dest / "runbook.md")
    copyfile(args.question, dest / "question.md")
    for file in ["worker.py", "verifier.py"]:
        copyfile(HERE / file, dest / file)
    gold = {
        "book_sha256": sha(args.book.read_bytes()),
        "model_sha256": MODEL_SHA,
        "tolerance": 1,
        "cases": {},
    }
    keys = [
        "account_type",
        "transaction_type",
        "transaction_catg",
        "transaction_today_amt",
        "transaction_mtd_amt",
        "transaction_fytd_amt",
    ]
    for i, date in enumerate(dates):
        case = f"case-{i + 1:02d}"
        statement = {
            r["account_type"]: int(r["open_today_bal"])
            for r in cash
            if r["record_date"] == date
        }
        day = [
            {k: (int(r[k]) if k.endswith("_amt") else r[k]) for k in keys}
            for r in flows
            if r["record_date"] == date
        ]
        opening = statement["Treasury General Account (TGA) Opening Balance"]
        close = statement["Treasury General Account (TGA) Closing Balance"]
        inputs = {"opening": opening, "target": args.target, "flow": day}
        path = dest / "inputs" / (case + ".json")
        save(path, inputs)
        truth = close
        if args.target != "close":
            # These published PDF subtotal lines are absent from the worker tables.
            pdf = json.loads((args.pdf_gold / (date + ".json")).read_text())
            truth = pdf["deposits"] - pdf["withdrawals"]
        gold["cases"][case] = {
            "date": date,
            "amount": truth,
            "input_sha256": sha(path.read_bytes()),
            "opening": opening,
            "published_close": close,
        }
    save(dest / "gold.json", gold)
    files = sorted(p for p in dest.rglob("*") if p.is_file())
    save(
        dest / "freeze.json",
        {
            "cases": list(gold["cases"]),
            "sha256": {
                p.relative_to(dest).as_posix(): sha(p.read_bytes()) for p in files
            },
            "month": args.month,
            "selector": "first 10 SHA256(sidework-treasury-190-v1/ + date), minus four pre-exposed December dates",
            "model": "Qwen2.5-0.5B-Instruct-Q4_K_M (Mozilla llamafile)",
            "model_sha256": MODEL_SHA,
            "source_revision": "ae13108d0e13583774fa54b9478cd58f800501a2",
            "tools": ["INSPECT", "RUN"],
            "max_actions": 2,
            "max_output_tokens_per_action": 24,
            "seed": 190,
            "temperature": 0,
            "threads": 2,
            "vm_timeout_seconds": 270,
            "pool_size": 4,
            "primary": "matched date, absolute error <= 1 USD million against separate published source",
            "secondary": "exact score, action count, elapsed time, sample steps, failures, costs",
            "driver_sha256": sha((HERE / "cloud.py").read_bytes()),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("phase", type=Path)
    p.add_argument("month")
    p.add_argument("target", choices=["close", "nondebt"])
    p.add_argument("question", type=Path)
    p.add_argument("book", type=Path)
    p.add_argument("--pdf-gold", type=Path)
    p.add_argument("--count", type=int, default=10)
    prepare(p.parse_args())
