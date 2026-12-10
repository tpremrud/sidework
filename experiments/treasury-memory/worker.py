"""Model-guided, read-only cash-flow tools; each process handles one date and arm."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

MOUNT = Path("/mnt/archil")
PERIOD = {
    "day": "transaction_today_amt",
    "month": "transaction_mtd_amt",
    "year": "transaction_fytd_amt",
}
MODEL_SHA = "fffa2c856422c743e572e3e926b191708ade54ff2fbb71b4c302648ce0f8d143"


def action_prompt(case, question, book, detail):
    tools = (
        "INSPECT returns several source rows, grouped by account_type and transaction_type. "
        "RUN <rows> <period> <orientation> <debt> computes the amount with the ledger tool. "
        "headings uses Treasury General Account Total Deposits and Total Withdrawals; details uses Treasury General Account (TGA) category rows; everything uses both. "
        "day/month/year read today/month-to-date/fiscal-year-to-date fields. "
        "in-out adds deposits and subtracts withdrawals; out-in does the reverse. "
        "included keeps debt financing; excluded removes the two public-debt cash issues/redemptions from the flow. "
        "The requested target determines whether the tool adds the opening balance. Choose exactly one action."
    )
    context = f"Question: {question}\nOpening balance (USD millions): {case['opening']}\nTable II rows: {len(case['flow'])}. Tools: {tools}"
    if book:
        context += "\nProcedure left by a previous analyst:\n" + book
    if detail:
        context += "\nInspection result:\n" + detail + "\nNow choose RUN."
    return (
        "<|im_start|>system\nYou reconcile published financial tables. Choose a tool action.<|im_end|>\n<|im_start|>user\n"
        + context
        + "<|im_end|>\n<|im_start|>assistant\n"
    )


def query(case, action):
    _, grain, period, orientation, debt = action.split()
    field = PERIOD[period]
    total = 0
    for r in case["flow"]:
        summary = r["account_type"] in (
            "Treasury General Account Total Deposits",
            "Treasury General Account Total Withdrawals",
        )
        if (grain == "headings" and not summary) or (grain == "details" and summary):
            continue
        total += r[field] * (1 if r["transaction_type"] == "Deposits" else -1)
    if debt == "excluded":
        for r in case["flow"]:
            if r["transaction_catg"] == "Public Debt Cash Issues (Table IIIB)":
                total -= r[field]
            if r["transaction_catg"] == "Public Debt Cash Redemp. (Table IIIB)":
                total += r[field]
    if orientation == "out-in":
        total = -total
    return total + (case["opening"] if case["target"] == "close" else 0)


def choose(model, prompt, allow_inspect):
    grammar = (
        "root ::= "
        + ('"INSPECT" | ' if allow_inspect else "")
        + '"RUN " ("headings" | "details" | "everything") " " ("day" | "month" | "year") " " ("in-out" | "out-in") " " ("included" | "excluded")'
    )
    cmd = [
        "/bin/sh",
        str(model),
        "--cli",
        "--gpu",
        "disable",
        "-ngl",
        "0",
        "-t",
        "2",
        "-tb",
        "2",
        "--temp",
        "0",
        "--seed",
        "190",
        "-c",
        "2048",
        "-b",
        "128",
        "-n",
        "24",
        "--no-display-prompt",
        "--grammar",
        grammar,
        "-p",
        prompt,
    ]
    t = time.monotonic()
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=90,
        env={**os.environ, "HOME": str(model.parent)},
    )
    if p.returncode:
        raise RuntimeError(
            "Inference exit " + str(p.returncode) + " " + p.stderr[-220:]
        )

    def metric(name):
        m = re.search(name + r"\s*=.*?/\s*(\d+)\s+(?:tokens|runs)", p.stderr)
        return int(m.group(1)) if m else None

    return {
        "action": p.stdout.strip(),
        "seconds": time.monotonic() - t,
        "prompt_tokens": metric("prompt eval time"),
        "sample_steps": metric("sample time"),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
    }


def main():
    start = time.time_ns()
    case = json.loads((MOUNT / "data/case.json").read_text())
    question = (MOUNT / "common/question.md").read_text().strip()
    runbook = MOUNT / "memory/runbook.md"
    book = runbook.read_text() if runbook.exists() else ""
    temp = Path("/tmp/sidework-inference")
    temp.mkdir(exist_ok=False)
    model = temp / "model"
    shutil.copyfile(MOUNT / "weights/model", model)
    model.chmod(0o755)
    h = hashlib.sha256()
    with model.open("rb") as fp:
        for chunk in iter(lambda: fp.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    if h.hexdigest() != MODEL_SHA:
        raise ValueError("Model checksum")
    row = {
        "started_ns": start,
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "model_sha256": MODEL_SHA,
        "book_sha256": hashlib.sha256(book.encode()).hexdigest() if book else None,
        "input_sha256": hashlib.sha256(
            (MOUNT / "data/case.json").read_bytes()
        ).hexdigest(),
        "actions": [],
        "answer_millions": None,
        "failure": None,
    }
    detail = ""
    try:
        for step in range(2):
            outcome = choose(
                model, action_prompt(case, question, book, detail), step == 0
            )
            row["actions"].append(outcome)
            if outcome["action"] == "INSPECT" and step == 0:
                groups = {}
                for r in case["flow"]:
                    key = r["account_type"] + " | " + r["transaction_type"]
                    groups.setdefault(key, []).append(r["transaction_today_amt"])
                detail = json.dumps(
                    {
                        k: {"count": len(v), "examples": v[:2]}
                        for k, v in groups.items()
                    },
                    sort_keys=True,
                )
                outcome["observed"] = detail
            else:
                row["answer_millions"] = query(case, outcome["action"])
                break
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, KeyError) as exc:
        row["failure"] = str(exc)[:260]
    row["ended_ns"] = time.time_ns()
    (MOUNT / "out/answer.json").write_text(json.dumps(row, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "boot_id": row["boot_id"],
                "started_ns": start,
                "ended_ns": row["ended_ns"],
                "failure": row["failure"],
            }
        )
    )


if __name__ == "__main__":
    main()
