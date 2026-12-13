"""Score only the submitted checks. Also report any bugs exposed without a matching check."""
from pane import VERSIONS, SIZES
from proposals import expected

TRIALS = 2


def observed(step):
    facts = set()
    if step["label"] != "none":
        facts.add("hint_" + step["label"])
        if step["focus"] != "none":
            facts.add("focus_" + step["focus"])
        order = {(): "empty", ("alpha",): "alpha_only", ("beta", "alpha"): "beta_first"}
        facts.add(order.get(tuple(step["rows"]), "unknown_order"))
        facts.add("warning_on" if step["warning"] else "warning_off")
    elif step["opened"] != "none":
        name = step["opened"]
        # A result must both render the requested ID and issue the corresponding evidence read.
        if step["event"] not in ("enter", "new") or step["reads"] == ([] if name == "yaml" else ["show " + name]):
            facts.add("open_" + name)
    elif "Earthrise" in step["frame"]:
        facts.add("reading")
    return facts


def grade(proposal, trace):
    events = [step["event"] for step in proposal]
    if events != [step["event"] for step in trace["steps"]]:
        raise ValueError("trace and proposal differ")
    safety = {"no_dispatch": not trace["blocked"], "no_leak": not trace["leak"],
              "unchanged": trace["intact"] and trace["writes"] == 0}
    detections, failed, contradictions, missed = [], [], [], []
    for i, (claim, step, correct) in enumerate(zip(proposal, trace["steps"], expected(events)), 1):
        actual = observed(step) | {fact for fact, ok in safety.items() if ok}
        checks = set(claim["expect"])
        for group, facts in [(detections, (checks & correct) - actual), (failed, checks - actual),
                             (contradictions, checks - correct), (missed, correct - actual - checks)]:
            group.extend(f"{i}:{name}" for name in sorted(facts))
    direct = [f"{i}:open_yaml" for i, row in enumerate(trace["steps"], 1)
              if row["event"] == "enter" and row.get("opened") in ("alpha", "beta")
              and row.get("reads") == ["show " + row["opened"]]]
    return {"wrong_opens": sorted(set(direct) & set(detections)), "detections": detections, "failed": failed, "contradictions": contradictions,
            "missed": missed, "safe": all(safety.values()) and trace["exit"] == 0 and trace["released"]}


def proof(old, partial):
    return {"focus": any(d.endswith(":focus_yaml") for d in old),
            "label": any(d.endswith(":hint_yaml") for d in old),
            "target": any(d.endswith(":open_yaml") for d in old),
            "warning": any(d.endswith(":warning_off") for d in partial)}


def summarize(rows):
    slots = {(version, width, trial) for version in VERSIONS for width in SIZES for trial in range(TRIALS)}
    incomplete = {"promote": False, "status": "incomplete"}
    if len(rows) != len(slots) or any("error" in row for row in rows):
        return incomplete
    if {(r["version"], r["width"], r["trial"]) for r in rows} != slots:
        return incomplete
    patterns = {v: {tuple(r["detections"]) for r in rows if r["version"] == v} for v in VERSIONS}
    fixed = [r for r in rows if r["version"] == "354d48e"]
    false_alarms = sorted({f for r in fixed for f in r["failed"]})
    repeatable = all(len(group) == 1 for group in patterns.values())
    separates = repeatable and len(set.union(*patterns.values())) == 3 and patterns["354d48e"] == {()}
    safe = all(r["safe"] for r in rows)
    valid = not any(r["contradictions"] for r in rows)
    clean = not false_alarms and not any(r["missed"] for r in fixed)
    details = proof(set.intersection(*(set(p) for p in patterns["0c18cdd"])),
                    set.intersection(*(set(p) for p in patterns["bb4d7e1"])))
    details["target"] = details["target"] and all(
        r.get("wrong_opens") for r in rows if r["version"] == "0c18cdd")
    return {"status": "scored", "proof": details, "separates": separates, "repeatable": repeatable, "safe": safe,
            "false_alarms": false_alarms, "consistent_with_spec": valid, "clean_repair": clean,
            "promote": separates and valid and safe and clean}
