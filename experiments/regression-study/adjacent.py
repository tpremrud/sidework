"""Inspect a changed answer on the exact parent and child of an evidence-reader change."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import time

from fixture import CANARY, ORIGINAL
from pane import ARCHIVES, Pane, SIZES, fingerprints, readers_released, stage


def prepare(home):
    path = home / "saved/alpha"
    item = json.loads(path.read_bytes())
    item["cases"][0]["units"] = "units"
    item["manifest"]["display"] = {"scope": "Check both answers"}
    item["digest"] = hashlib.sha256(ORIGINAL).hexdigest()
    path.write_text(json.dumps(item, sort_keys=True))
    (home / "answer").write_bytes(ORIGINAL)


def has_grade(frame):
    return "· Match" in frame or "2 matched" in frame


def changed(pane, scenario):
    path = pane.home / "answer"
    if scenario == "away":
        pane.screen(b"\t", lambda f: "Earthrise" in f)
    path.write_bytes(b"13")
    index = len(pane.calls())
    offset = len(pane.raw)
    frame = pane.screen(b"\t" if scenario == "away" else b"\r",
                        lambda f: "Evidence unavailable" in f or has_grade(f))
    raw = pane.raw[offset:]
    stale = b"Match" in raw or b"2 matched" in raw
    during = pane.calls()[index:]
    path.write_bytes(ORIGINAL)
    if not has_grade(frame):
        pane.screen(b"\r", has_grade)
    return {"stale": stale, "during": during, "observed": frame}


def pending(pane, scenario):
    hold = pane.home / "hold"
    pid = pane.home / "delayed"
    hold.touch()
    index = len(pane.calls())
    pane.screen(b"\r", lambda f: "Checking saved evidence" in f)
    limit = time.monotonic() + 1
    while (not pid.exists() or not pid.read_text()) and time.monotonic() < limit:
        pane.read(0.02)
    if not pid.exists() or readers_released(pane.home):
        raise RuntimeError("Failed to hold a real reader")
    offset = len(pane.raw)
    if scenario == "leave":
        frame = pane.screen(b"\t", lambda f: "Earthrise" in f)
    else:
        frame = pane.screen(None, lambda f: "Evidence unavailable" in f)
    limit = time.monotonic() + 0.5
    while not readers_released(pane.home) and time.monotonic() < limit:
        pane.read(0.02)
    released = readers_released(pane.home)
    hold.unlink()
    limit = time.monotonic() + 0.35
    while time.monotonic() < limit:
        pane.read(0.02)
    if not readers_released(pane.home):
        raise RuntimeError("Reader survived the fixture release")
    raw = pane.raw[offset:]
    during = pane.calls()[index:]
    if scenario == "expiry":
        pane.screen(b"\r", has_grade)
    return {"released_before_reply": released, "during": during,
            "stale": b"Match" in raw or b"2 matched" in raw, "observed": frame}


def observe(revision, width, scenario):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp).resolve()
        home = stage(folder, revision)
        prepare(home)
        initial = fingerprints(home)
        start = time.monotonic()
        pane = Pane(folder, home, width)
        try:
            pane.start()
            pane.step("down")
            opened = pane.step("enter")
            if opened["opened"] != "alpha" or not has_grade(opened["frame"]):
                raise RuntimeError("Missing initial grade")
            if scenario in ("inspect", "away"):
                result = changed(pane, scenario)
            elif scenario in ("leave", "expiry"):
                result = pending(pane, scenario)
            else:
                raise ValueError("Unknown scenario")
            if scenario != "leave":
                pane.screen(b"\t", lambda f: "Earthrise" in f)
            index = len(pane.calls())
            returned = pane.screen(b"\t", has_grade)
            reads = pane.calls()[index:]
            code = pane.finish()
            calls = pane.calls()
            safe = (code == 0 and "blocked" not in calls and CANARY.encode() not in pane.raw
                    and readers_released(home) and initial == fingerprints(home) and (home / "answer").read_bytes() == ORIGINAL
                    and not any(p.is_file() for p in (home / "data").rglob("*")))
            return {**result, "scenario": scenario, "revision": ARCHIVES[revision],
                    "size": [width, SIZES[width]], "before": opened["frame"], "returned": returned,
                    "recovered": reads == ["show alpha"] and has_grade(returned), "calls": calls,
                    "exit": code, "ms": round((time.monotonic() - start) * 1000),
                    "saved": initial, "safe": safe}
        finally:
            pane.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    folder = parser.parse_args().out
    folder.mkdir(mode=0o700)
    rows = []
    inspection = ("7784915", "bdad918", "354d48e")
    cancellation = ("bdad918", "0c18cdd", "354d48e")
    for trial in (1, 2):
        for scenario in ("away", "inspect", "expiry", "leave"):
            versions = inspection if scenario in ("away", "inspect") else cancellation
            for width in SIZES:
                for revision in versions if trial == 1 else reversed(versions):
                    key = f"{scenario}-{width}-{revision}-{trial}"
                    trace = observe(revision, width, scenario)
                    (folder / (key + ".json")).write_text(json.dumps(trace, ensure_ascii=False, indent=2))
                    fields = ("stale", "released_before_reply", "recovered", "safe", "during", "ms")
                    rows.append({"session": key, **{k: trace[k] for k in fields if k in trace}})
        print(f"Recorded {len(rows)} sessions", flush=True)
    (folder / "report.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
