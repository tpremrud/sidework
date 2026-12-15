"""Answer a two-job SideWork numeric refund task with a local Qwen2.5 Instruct GGUF."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

FIELDS = ("eft", "checks", "issued")
SCHEMA = {"type": "object", "properties": {k: {"type": "integer"} for k in FIELDS},
          "required": list(FIELDS), "additionalProperties": False}
GRAMMAR = r'''root ::= "{\"eft\":" number ",\"checks\":" number ",\"issued\":" number "}"
number ::= "-"? ("0" | [1-9] [0-9]{0,12})'''
MAX_CELL = 10**12


def check(ok, reason="Expected an unedited pair of numeric refund tasks."):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    check(len(pairs) == len(dict(pairs)), "Duplicate field.")
    return dict(pairs)


def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def read_task(path):
    check(path.is_file() and not path.is_symlink(), "Choose a regular task file.")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    check(len(raw) <= 65536)
    t = json.loads(raw, object_pairs_hook=unique)
    check(set(t) == {"version", "run", "task", "dataset_sha256", "case_ids", "variants", "items"})
    check(t["version"] == "sidework.task/1" and t["task"] == "daily-refunds-v1")
    check(re.fullmatch("[0-9a-f]{32}", t["run"]) and t["variants"] == ["documents", "with-note"])
    check(type(t["case_ids"]) is list and len(t["case_ids"]) == 1 and type(t["items"]) is list
          and len(t["items"]) == 2 and all(type(v) is dict for v in t["items"]))
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", t["case_ids"][0]))
    source = t["items"][0]["data"]
    check(sha256(encoded([source])).hexdigest() == t["dataset_sha256"])
    check(type(source) is dict and type(source["table_II"]) is dict and type(source["table_V"]) is dict)
    check(set(source) == {"units", "table_II", "table_V"} and source["units"] == "USD millions")
    eft = {"business_eft", "individual_eft"}
    check(set(source["table_II"]) == eft and set(source["table_V"]) == eft | {"business_checks", "individual_checks"})
    for tab in ("table_II", "table_V"):
        check(all(type(v) is int and abs(v) <= MAX_CELL for v in source[tab].values()))
    for i, item in enumerate(t["items"]):
        check(set(item) == {"id", "case_id", "variant", "attempt", "input", "input_sha256",
                            "max_output_tokens", "data", "schema"})
        check(item["id"] == f"job-{i+1}" and item["case_id"] == t["case_ids"][0])
        check(type(item["attempt"]) is int and item["attempt"] == 1)
        check(item["variant"] == t["variants"][i] and encoded(item["schema"]) == encoded(SCHEMA))
        check(type(item["max_output_tokens"]) is int and 64 <= item["max_output_tokens"] <= 8192)
        check(encoded(item["data"]) == encoded(source))
        text = item["input"]
        check(type(text) is str and 0 < len(text) <= 4096 and "<|" not in text and encoded(source).decode() in text)
        check(all(c.isprintable() or c == "\n" for c in text))
        unsigned = {k: v for k, v in item.items() if k != "input_sha256"}
        check(sha256(encoded([t["run"], t["task"], unsigned])).hexdigest() == item["input_sha256"])
    return t, sha256(raw).hexdigest()


def prompt(item):
    return ("<|im_start|>system\nAnswer the question from the supplied statement. "
            "Return only a JSON object with integer amounts eft, checks, issued in the given units. "
            "Do not include prose or citations.<|im_end|>\n<|im_start|>user\n"
            + item["input"] + "<|im_end|>\n<|im_start|>assistant\n")


def parse_answer(raw):
    result = json.loads(raw.strip().removesuffix("[end of text]").strip(), object_pairs_hook=unique)
    check(type(result) is dict and result.keys() == set(FIELDS))
    for key, factor in zip(FIELDS, (2, 2, 4)):
        check(type(result[key]) is int and abs(result[key]) <= MAX_CELL * factor)
    return result


def infer(item, binaries, model):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "prompt.txt"
        source.write_text(prompt(item), encoding="utf-8")

        def local(name, *flags):
            args = [str(binaries / name), "--offline", "--no-escape", "-m", str(model), *flags, "-f", str(source)]
            result = subprocess.run(args, cwd=tmp, text=True, stdin=subprocess.DEVNULL, capture_output=True,
                                    env={"HOME": tmp, "TMPDIR": tmp, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                                    timeout=90, check=True)
            return result.stdout

        try:
            ids = json.loads(local("llama-tokenize", "--ids"))
            check(type(ids) is list and len(ids) < 8000 and all(type(i) is int for i in ids))
            # On our local build a Qwen turn ending on a logical batch boundary produced empty text.
            ends = [i for i, token in enumerate(ids, start=1) if token == 151645]
            check(len(ends) == 2)
            batch = next((b for b in (256, 320) if all(pos % b for pos in ends)), None)
            if batch is None:
                return "declined", None
        except (TypeError, ValueError, RecursionError, OSError, subprocess.SubprocessError):
            return "declined", None

        try:
            output = local("llama-completion", "--no-warmup", "--no-conversation", "--no-display-prompt",
                           "--simple-io", "-t", "3", "-tb", "3", "--temp", "0", "-c", "8192", "-b", str(batch),
                           "-n", "64", "--seed", "191", "--grammar", GRAMMAR)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return "uncertain", None
        try:
            return "answered", parse_answer(output)
        except (TypeError, ValueError, RecursionError):
            return "invalid", None


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"Specify {option_string} only once.")
        setattr(namespace, self.dest, values)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("task", type=Path)
    parser.add_argument("--run", action=Once, metavar="TASK_SHA256", help="Confirm the reviewed task digest")
    parser.add_argument("--model", action=Once, type=Path, help="A trusted local GGUF file or its first shard")
    parser.add_argument("--bin-dir", action=Once, type=Path, help="Trusted directory with llama-tokenize and llama-completion")
    parser.add_argument("--output", action=Once, type=Path, help="New file for SideWork to inspect")
    a = parser.parse_args(argv)
    try:
        task, digest = read_task(a.task)
        if a.run is None:
            print("Preview only. Two local generations at most, 64 tokens each. Review both inputs.")
            for item in task["items"]:
                print(item["id"], json.dumps(prompt(item)))
            print("Task SHA-256", digest)
            return
        check(digest == a.run, "Task changed. Preview it again.")
        check(a.output and a.model and a.bin_dir, "Supply --output, --model and --bin-dir.")
        model = a.model.resolve(strict=True)
        binaries = a.bin_dir.resolve(strict=True)
        check(model.is_file() and model.suffix == ".gguf", "Choose an installed Qwen2.5 Instruct GGUF.")
        for name in ("llama-completion", "llama-tokenize"):
            check((binaries/name).is_file() and os.access(binaries/name, os.X_OK), "Check both llama.cpp commands.")
    except (KeyError, IndexError, TypeError, OSError, ValueError, RecursionError):
        parser.error("Check the task, preview digest and local resource paths. No model was started.")
    try:
        parent = a.output.parent.resolve(strict=True)
        if (a.output.suffix != ".json" or parent.samefile(a.task.parent)
                or (parent / "task.json").exists() or parent.name == task["run"]):
            parser.error("Save a new .json in a separate folder, outside exported tasks.")
        fd = os.open(parent / a.output.name, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    except OSError:
        parser.error("Choose a new writable output path. No model was started.")
    records = []
    with os.fdopen(fd, "wb") as out:
        for item in task["items"]:
            start = datetime.now(timezone.utc)
            status, answer = infer(item, binaries, model)
            records.append(dict(id=item["id"], input_sha256=item["input_sha256"], status=status,
                                started_at=start.isoformat(), finished_at=datetime.now(timezone.utc).isoformat(),
                                output=answer))
        out.write(encoded(dict(version="sidework.answers/1", run=task["run"], producer="local-qwen",
                               task_sha256=digest, answers=records)) + b"\n")


if __name__ == "__main__":
    main()
