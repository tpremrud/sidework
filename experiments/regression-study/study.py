"""Replay fixed controls or grade a frozen file of proposed keyboard walks, offline."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from grading import grade, summarize, TRIALS
from pane import replay, SIZES, VERSIONS
from proposals import MAX_BYTES, decode, parse, responses, schema


def walk(*lines):
    return [{"event": event, "expect": checks} for event, *checks in map(str.split, lines)]


def controls():
    history = ("down focus_alpha", "enter open_alpha", "back focus_alpha", "new open_yaml", "timeout")
    return {
        "navigation": walk("down focus_alpha hint_result", "enter open_alpha", "back focus_alpha",
                           "tab reading", "arrive", "tab beta_first focus_alpha",
                           "enter open_alpha unchanged no_dispatch", "back", "up focus_beta", "enter open_beta"),
        "availability": walk("down focus_alpha", "tab reading", "fail", "tab empty warning_on focus_yaml",
                             "tab reading", "heal", "tab alpha_only warning_off focus_yaml"),
        # Ports of the two historical walks in desktop/test/experiment-return.py.
        "existing-target": walk(*history, "back warning_on focus_yaml hint_yaml", "enter open_yaml",
                                "heal", "back alpha_only focus_yaml", "down focus_alpha", "enter open_alpha unchanged"),
        "existing-return": walk(*history, "back warning_on focus_yaml", "tab reading",
                                "heal", "tab alpha_only focus_yaml warning_off"),
        "combined": walk("down focus_alpha", "new open_yaml", "timeout",
                         "back empty focus_yaml hint_yaml warning_on", "enter open_yaml",
                         "fail", "back empty warning_on no_leak", "tab reading", "slow",
                         "tab focus_yaml alpha_only warning_off", "enter open_yaml no_dispatch unchanged"),
    }


def frozen_ids(raw, digest, contract=schema):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("request digest mismatch")
    ids = []
    for line in raw.decode().splitlines():
        row = parse(line)
        if (not isinstance(row, dict) or set(row) != {"id", "input", "max_output_tokens", "schema"}
                or not isinstance(row["id"], str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", row["id"])
                or row["id"] in ids or row["schema"] != contract()
                or not isinstance(row["input"], str) or not 0 < len(row["input"].encode()) <= MAX_BYTES
                or type(row["max_output_tokens"]) is not int or not 512 <= row["max_output_tokens"] <= 8192):
            raise ValueError("invalid request")
        ids.append(row["id"])
    if not 1 <= len(ids) <= 12:
        raise ValueError("invalid number of requests")
    return ids


def score(proposal, folder):
    events = [step["event"] for step in proposal]
    folder.mkdir()
    rows = []
    for trial in range(TRIALS):
        for width in SIZES:
            for version in (reversed(VERSIONS) if trial else VERSIONS):
                key = f"{trial + 1}-{width}-{version}"
                row = {"version": version, "width": width, "trial": trial}
                try:
                    trace = replay(version, width, events)
                    row.update(grade(proposal, trace), ms=trace["ms"])
                    (folder / (key + ".json")).write_text(json.dumps(trace, indent=2, ensure_ascii=False))
                except (OSError, RuntimeError, ValueError) as error:
                    row["error"] = type(error).__name__
                    (folder / (key + ".error")).write_text(str(error)[:2000])
                rows.append(row)
                with (folder / "observations.jsonl").open("a") as log:
                    print(json.dumps(row), file=log)
    return {**summarize(rows), "trials": rows}


def load_walks(description, baselines, contract=schema, decoder=decode):
    parser = argparse.ArgumentParser(description=description)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--controls", action="store_true")
    source.add_argument("--requests", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--responses", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.controls:
        if args.responses or args.sha256:
            parser.error("controls take no response file or digest")
        proposals = {k: {"status": "completed", "steps": s} for k, s in baselines().items()}
        origin = {"source": "offline-controls"}
    else:
        if not args.responses or not args.sha256:
            parser.error("provide --sha256 and --responses")
        ids = frozen_ids(args.requests.read_bytes(), args.sha256, contract)
        raw = args.responses.read_bytes()
        if len(raw) > 2 * 1024 * 1024:
            parser.error("response file too large")
        proposals = responses(raw.decode().splitlines(), ids, decoder)
        origin = {"source": "imported-proposals", "requests": args.sha256,
                  "responses": hashlib.sha256(raw).hexdigest()}
    args.out.mkdir(mode=0o700)
    return args.out, origin, proposals


def main():
    output, origin, proposals = load_walks(__doc__, controls)
    reports = {}
    for index, (key, proposal) in enumerate(proposals.items(), 1):
        report = proposal
        if proposal["status"] == "completed":
            report = score(proposal["steps"], output / f"walk-{index}")
        reports[key] = report
        print(key, json.dumps({k: v for k, v in report.items() if k != "trials"}), flush=True)
    (output / "report.json").write_text(json.dumps({**origin, "reports": reports}, indent=2) + "\n")


if __name__ == "__main__":
    main()
