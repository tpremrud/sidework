"""Self-contained producer. Only the selected source rows and optional note enter the prompt."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

WEIGHT = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
GRAMMAR = r'''root ::= "{" ws "\"evidence\"" ws ":" ws "[" ws cell ws "," ws cell ws "," ws cell ws "," ws cell ws "," ws cell ws "," ws cell ws "]" ws "," ws "\"numbers\"" ws ":" ws amounts ws "}"
ws ::= [ \t\n\r]*
integer ::= "-"? ("0" | [1-9] [0-9]*)
field ::= "\"" [A-Za-z0-9_-]+ "\""
cell ::= "{" ws "\"row\"" ws ":" ws field ws "," ws "\"column\"" ws ":" ws field ws "," ws "\"value\"" ws ":" ws integer ws "}"
amounts ::= "{" ws "\"eft\"" ws ":" ws integer ws "," ws "\"checks\"" ws ":" ws integer ws "," ws "\"issued\"" ws ":" ws integer ws "}"'''


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def task_text(request, note):
    case = request["case"]
    rows = ["Row ID | Table and side | Label | USD millions"]
    for row in case["rows"]:
        values = " | ".join(f"{k}={row['cells'][k]}" for k in ("today", "mtd", "fytd"))
        rows.append(f"{row['id']} | {row['table']} {row['side']} | {row['label']} | {values}")
    task = request["prompt"].replace("{{case_id}}", case["case_id"]).replace("{{source_rows}}", "\n".join(rows))
    if note:
        task += "\nEarlier analyst note:\n" + note
    task += ("\nReturn JSON with evidence first. Cite each distinct row once, using its row ID, column name and "
             "integer value. Then give numbers (eft, checks, issued). The mtd and fytd columns are cumulative. "
             "Check the sum. No prose.")
    return task


def render(request, note):
    task = task_text(request, note)
    return ("<|im_start|>system\nUse the displayed records. Return a verifiable answer in JSON.<|im_end|>\n"
            "<|im_start|>user\n" + task + "<|im_end|>\n<|im_start|>assistant\n")


def main():
    root = Path("/mnt/archil")
    raw = (root / "input/request.json").read_bytes()
    req = json.loads(raw)
    note_file = root / "note/analyst.md"
    memo = note_file.read_bytes() if note_file.exists() else b""
    text = render(req, memo.decode())
    exe = Path("/tmp/runner")
    shutil.copyfile(root / "model/llamafile", exe)
    exe.chmod(0o700)
    limits = req["decoding"]
    command = ["/bin/sh", str(exe), "--cli", "--gpu", "disable", "-ngl", "0", "-m", str(root / "model" / WEIGHT),
               "-t", "4", "-tb", "4", "--temp", str(limits["temperature"]), "--seed", str(limits["seed"]),
               "-c", str(limits["context"]), "-b", "256", "-n", str(limits["max_tokens"]),
               "--no-display-prompt", "--grammar", GRAMMAR, "-p", text]
    proof = {"worker": sha(Path("/proc/sys/kernel/random/boot_id").read_bytes()),
             "request_sha": sha(raw), "note_sha": sha(memo) if memo else None, "prompt_sha": sha(text.encode()),
             "start_ns": time.time_ns(), "model_calls": 1, "raw": "", "error": None}
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=252,
                                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp"})
        proof["raw"] = result.stdout[:12288].decode("utf8", "replace").strip()
        if result.returncode or len(result.stdout) > 12288:
            proof["error"] = "Generation failed or exceeded the output limit"
    except subprocess.TimeoutExpired:
        proof["error"] = "Generation timed out"
    proof["end_ns"] = time.time_ns()
    target = root / "output/answer.json"
    with target.open("xb") as f:
        f.write(json.dumps(proof, sort_keys=True, ensure_ascii=True).encode())
        f.flush()
        os.fsync(f.fileno())
    checksum = sha(target.read_bytes())
    with target.with_name("finished.sha256").open("xb") as f:
        f.write(checksum.encode())
        f.flush()
        os.fsync(f.fileno())
    print(checksum)


if __name__ == "__main__":
    main()
