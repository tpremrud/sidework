"""Run a frozen one-turn model on its mounted public packet and optional analyst note."""

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

MODEL_FILE = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
GRAMMAR = r'''root ::= "{" ws "\"numbers\"" ws ":" ws numbers ws "," ws "\"evidence\"" ws ":" ws evidence ws "," ws "\"explanation\"" ws ":" ws string ws "}"
ws ::= [ \t\n\r]*
string ::= "\"" ([^"\\\x00-\x1f] | "\\" ["\\/bfnrt])* "\""
integer ::= "-"? ("0" | [1-9] [0-9]*)
value ::= integer | "null" | string
pair ::= string ws ":" ws value
numbers ::= "{" ws (pair (ws "," ws pair)*)? ws "}"
cell ::= "{" ws "\"row\"" ws ":" ws string ws "," ws "\"column\"" ws ":" ws string ws "," ws "\"value\"" ws ":" ws value ws "}"
evidence ::= "[" ws (cell (ws "," ws cell)*)? ws "]"'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def calculate(expr):
    """The same whole-number addition/subtraction tool is available on every task."""
    if len(expr) > 160 or not re.fullmatch(r"[0-9() +\-]+", expr):
        raise ValueError("unsupported expression")

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            left, right = visit(node.left), visit(node.right)
            return left + right if isinstance(node.op, ast.Add) else left - right
        raise ValueError("unsupported expression")

    return visit(ast.parse(expr.strip(), mode="eval").body)


def prompt(request, note):
    p = request["packet"]
    sections = [
        request["question"],
        "You may give a signed integer, null for inapplicable, or a quoted whole-number addition/subtraction expression for a numeric field. The calculator will evaluate the expression exactly as written. Cite actual source cells using their supplied row and column IDs. Give a short explanation of your conclusions.",
    ]
    if note:
        sections.append("Earlier analyst handoff:\n" + note)
    sections.extend(
        [
            f"Statement: {p['case_date']}. Units: {p['unit']}. {p['presentation']}",
            "Schema: " + json.dumps(p["schema"], ensure_ascii=False),
            "Source rows (id | table/side | printed label | cells):",
        ]
    )
    for row in p["rows"]:
        sections.append(
            f"{row['id']} | {row['table']} {row['side']} | {row['label']} | "
            + json.dumps(row["cells"], ensure_ascii=False)
        )
    sections.append("Statement notes:")
    sections.extend(n["id"] + " | " + n["text"] for n in p["notes"])
    sections.append("Return the JSON answer.")
    return (
        "<|im_start|>system\nYou are a financial statement analyst. Work from the supplied records. Return a verifiable answer with the requested numbers, citations, and a concise explanation.<|im_end|>\n<|im_start|>user\n"
        + "\n".join(sections)
        + "<|im_end|>\n<|im_start|>assistant\n"
    )


def main():
    m = Path("/mnt/archil")
    start = time.time_ns()
    request_bytes = (m / "input/request.json").read_bytes()
    nb = m / "memory/note.md"
    note = nb.read_bytes() if nb.exists() else b""
    req = json.loads(request_bytes)
    msg = prompt(req, note.decode())
    local = Path("/tmp/pilot-engine")
    local.mkdir()
    binary = local / "llamafile"
    shutil.copyfile(m / "weights/llamafile", binary)
    binary.chmod(0o755)
    cmd = [
        "/bin/sh",
        str(binary),
        "--cli",
        "--gpu",
        "disable",
        "-ngl",
        "0",
        "-m",
        str(m / "weights" / MODEL_FILE),
        "-t",
        "4",
        "-tb",
        "4",
        "--temp",
        "0",
        "--seed",
        "191",
        "-c",
        "8192",
        "-b",
        "256",
        "-n",
        "1200",
        "--no-display-prompt",
        "--grammar",
        GRAMMAR,
        "-p",
        msg,
    ]
    row = {
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "start_ns": start,
        "request_sha256": sha(request_bytes),
        "note_sha256": sha(note) if note else None,
        "prompt_sha256": sha(msg.encode()),
        "visible_row_ids": [r["id"] for r in req["packet"]["rows"]],
        "presentation": "all listed rows displayed in one prompt",
        "model_calls": 1,
        "arithmetic": [],
        "answer": None,
        "raw": "",
        "error": None,
    }
    try:
        t = time.time_ns()
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=261,
            env={**os.environ, "HOME": str(local)},
        )
        row["inference_ns"] = time.time_ns() - t
        row["raw"] = out.stdout.strip()
        row["inference_exit"] = out.returncode
        row["timings"] = [
            s.strip()
            for s in out.stderr.splitlines()
            if s.startswith("llama_print_timings:")
        ]
        if out.returncode:
            raise RuntimeError("Inference failed: " + out.stderr[-500:])
        answer = json.loads(row["raw"])
        row["answer"] = answer
        for k, v in list(answer["numbers"].items()):
            if not isinstance(v, str):
                continue
            action = {"field": k, "expression": v}
            try:
                answer["numbers"][k] = calculate(v)
                action["result"] = answer["numbers"][k]
            except (SyntaxError, ValueError) as exc:
                action["error"] = type(exc).__name__
            row["arithmetic"].append(action)
    except (
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
    ) as exc:
        row["error"] = str(exc)[:1000]
    row["end_ns"] = time.time_ns()
    payload = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
    (m / "output/result.json").write_text(payload)
    print(
        json.dumps(
            {
                "boot_id": row["boot_id"],
                "start_ns": start,
                "end_ns": row["end_ns"],
                "error": row["error"],
                "sha256": sha(payload.encode()),
            }
        )
    )


if __name__ == "__main__":
    main()
