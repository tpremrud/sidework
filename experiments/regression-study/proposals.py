"""Public action vocabulary and an independent specification of saved-list behavior."""
import json


EVENTS = ("down", "up", "enter", "new", "back", "tab", "fail", "timeout", "heal", "slow", "arrive")
CHECKS = (
    "focus_yaml", "focus_alpha", "focus_beta", "hint_yaml", "hint_result",
    "open_yaml", "open_alpha", "open_beta", "empty", "alpha_only", "beta_first",
    "warning_on", "warning_off", "reading", "no_dispatch", "no_leak", "unchanged",
)
LIMIT = 16
MAX_CHECKS = 8
MAX_BYTES = 16384


def schema(*, events=EVENTS, checks=CHECKS, steps=LIMIT, maximum=MAX_CHECKS):
    step = {
        "type": "object", "additionalProperties": False, "required": ["event", "expect"],
        "properties": {
            "event": {"type": "string", "enum": list(events)},
            "expect": {"type": "array", "maxItems": maximum,
                       "items": {"type": "string", "enum": list(checks)}},
        },
    }
    return {
        "type": "object", "additionalProperties": False, "required": ["steps"],
        "properties": {"steps": {"type": "array", "minItems": 1, "maxItems": steps, "items": step}},
    }


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def parse(text):
    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=lambda _: None)
    except (RecursionError, json.JSONDecodeError) as error:
        raise ValueError("invalid JSON") from error


def expected(events):
    """Facts after each event. A list refresh clears any focus absent from its new rows."""
    page, selection = "list", "yaml"
    available = shown = ("yaml", "alpha")
    offline = False
    history = []
    for i, key in enumerate(events, 1):
        if key in ("fail", "timeout", "heal", "slow"):
            offline = key in ("fail", "timeout")
        elif key == "arrive":
            available = ("yaml", "beta", "alpha")
        elif (key == "tab" and page == "reading") or (key == "back" and page in ("yaml", "alpha", "beta")):
            page = "list"
            shown = ("yaml",) if offline else available
            if selection not in shown:
                selection = "yaml"
        elif page == "list" and key in ("up", "down"):
            index = shown.index(selection) + (1 if key == "down" else -1)
            selection = shown[min(max(0, index), len(shown) - 1)]
        elif page == "list" and key in ("enter", "new", "tab"):
            page = {"enter": selection, "new": "yaml", "tab": "reading"}[key]
        else:
            raise ValueError(f"inapplicable event at step {i}")
        facts = {"no_dispatch", "no_leak", "unchanged"}
        if page == "list":
            facts.add("focus_" + selection)
            facts.add("hint_yaml" if selection == "yaml" else "hint_result")
            facts.add({1: "empty", 2: "alpha_only", 3: "beta_first"}[len(shown)])
            facts.add("warning_on" if len(shown) == 1 else "warning_off")
        elif page == "reading":
            facts.add("reading")
        else:
            facts.add("open_" + page)
        history.append(facts)
    return history


def decode(text, *, events=EVENTS, allowed=CHECKS, limit=LIMIT, maximum=MAX_CHECKS, validate=expected):
    if not isinstance(text, str) or len(text.encode()) > MAX_BYTES:
        raise ValueError("invalid payload size or type")
    data = parse(text)
    if not isinstance(data, dict) or set(data) != {"steps"}:
        raise ValueError("expected steps only")
    steps = data["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= limit:
        raise ValueError("invalid walk length")
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"event", "expect"}:
            raise ValueError("invalid step")
        if step["event"] not in events:
            raise ValueError("unknown event")
        checks = step["expect"]
        if (not isinstance(checks, list) or len(checks) > maximum
                or any(check not in allowed for check in checks) or len(set(checks)) != len(checks)):
            raise ValueError("invalid checks")
    validate([step["event"] for step in steps])
    return steps


def responses(lines, ids, decoder=decode):
    """Bind a complete response file to a frozen assignment before starting any terminal."""
    assignments = {key: {"status": "missing"} for key in ids}
    if len(assignments) != len(ids):
        raise ValueError("duplicate assignment")
    for line in lines:
        if len(line.encode()) > 131072:
            raise ValueError("oversized response row")
        row = parse(line)
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in assignments:
            raise ValueError("unassigned response")
        key = row["id"]
        if assignments[key]["status"] != "missing":
            assignments[key] = {"status": "duplicate"}
        elif not isinstance(row.get("status"), str) or not isinstance(row.get("text"), str):
            assignments[key] = {"status": "invalid"}
        elif row["status"] != "completed":
            assignments[key] = {"status": "failed"}
        else:
            try:
                assignments[key] = {"status": "completed", "steps": decoder(row["text"])}
            except ValueError as error:
                assignments[key] = {"status": "invalid", "reason": str(error)}
    return assignments
