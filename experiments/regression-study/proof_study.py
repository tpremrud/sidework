"""Compare a proposed proof-desk walk with four independently switched synthetic faults."""
import json

from proposals import decode, schema
from study import load_walks, walk
from proof_desk import EVENTS, CHECKS, FAULTS, reference, replay


def contract():
    return schema(events=EVENTS, checks=CHECKS, steps=12, maximum=4)


def decode_desk(text):
    return decode(text, events=EVENTS, allowed=CHECKS, limit=12, maximum=4, validate=reference)


def controls():
    return {
        "routine": walk("ask waiting", "reply preview_a", "mark marked marks_1", "leave list",
                        "next focus_b", "ask waiting", "reply preview_b", "mark marked marks_2",
                        "reopen list marks_2", "prev focus_a marked", "ask waiting", "reply preview_a"),
        "mixed": walk("next focus_b", "arrival focus_b", "ask waiting", "reply preview_b",
                      "mark marks_1", "mark marks_1", "reopen marked", "revise unmarked",
                      "ask waiting", "leave list", "reply list", "reopen list marks_1"),
        "informed": walk("arrival focus_a", "ask waiting", "leave list", "reply list",
                         "ask waiting", "reply preview_a", "mark marks_1", "mark marks_1",
                         "revise list unmarked", "reopen list marks_1", "ask waiting", "reply preview_a"),
    }


def score(steps):
    actions = [step["event"] for step in steps]
    claims = [set(step["expect"]) for step in steps]
    expected = reference(actions)
    clean = replay(actions, "clean")
    if clean != expected:
        raise ValueError("clean desk and reference disagree")
    alarms = [f"{i}:{fact}" for i, (ask, seen) in enumerate(zip(claims, clean), 1)
              for fact in sorted(ask - seen)]
    exposed, hits, observations = [], [], {}
    for fault in FAULTS:
        trace = replay(actions, fault)
        if replay(actions, fault) != trace:
            raise ValueError("unstable replay")
        if trace != clean:
            exposed.append(fault)
        correct = [f"{i}:{fact}" for i, (ask, truth, seen) in enumerate(zip(claims, expected, trace), 1)
                   for fact in sorted((ask & truth) - seen)]
        if correct:
            hits.append(fault)
        observations[fault] = {"detected_at": correct, "frames": list(map(sorted, trace))}
    return {"qualifies": not alarms and hits == list(FAULTS), "hits": hits, "exposed": exposed,
            "false_alarms": alarms, "actions": actions, "clean": list(map(sorted, clean)),
            "versions": observations}


def main():
    output, origin, rows = load_walks(__doc__, controls, contract, decode_desk)
    reports = {}
    for key, row in rows.items():
        if row["status"] == "completed":
            row = {"status": "scored", **score(row["steps"])}
        reports[key] = row
        print(key, row["status"], row.get("hits", []), row.get("false_alarms", []))
    (output / "report.json").write_text(json.dumps({**origin, "reports": reports}, indent=2) + "\n")


if __name__ == "__main__":
    main()
