"""A synthetic proof desk with independent expectations and four isolated fault switches."""
from collections import deque

FAULTS = ("position", "late", "stale", "duplicate")
EVENTS = ("next", "prev", "arrival", "ask", "reply", "leave", "revise", "mark", "reopen")
CHECKS = ("focus_a", "focus_b", "focus_c", "list", "waiting", "preview_a", "preview_b",
          "preview_c", "unmarked", "marked", "marks_0", "marks_1", "marks_2", "marks_3", "marks_4")


def reference(events):
    """Describe each screen using document identities and a log of outstanding requests."""
    order = "ab"
    selected = "a"
    revision = dict.fromkeys("abc", 1)
    requests = {}
    active = None
    stamps = set()
    facts = []
    for tick, key in enumerate(events):
        if key == "arrival":
            order = "cab"
        elif key in ("next", "prev"):
            target = order.index(selected) + (1 if key == "next" else -1)
            if 0 <= target < len(order):
                selected = order[target]
                active = None
        elif key == "ask":
            requests[tick] = selected
            active = tick
        elif key == "reply" and requests:
            del requests[min(requests)]
        elif key in ("leave", "revise", "reopen"):
            active = None
            if key == "revise":
                revision[selected] += 1
            if key == "reopen":
                requests.clear()
        document = (selected, revision[selected])
        if active is None:
            page = "list"
        elif active in requests:
            page = "waiting"
        else:
            page = "preview_" + selected
            if key == "mark":
                stamps.add(document)
        facts.append({"focus_" + selected, page, "marked" if document in stamps else "unmarked",
                      "marks_" + str(len(stamps))})
    return facts


def replay(events, version):
    """Run a disposable queue. Each version differs from clean by exactly one behavior."""
    if version not in ("clean", *FAULTS):
        raise ValueError("unknown fixture")
    cards = [("a", 1), ("b", 1)]
    cursor = 0
    inbox = deque()
    waiting = preview = None
    marks = []
    frames = []
    for sequence, key in enumerate(events):
        if key not in EVENTS:
            raise ValueError("unknown action")
        if key in ("next", "prev"):
            position = max(0, min(cursor + (1 if key == "next" else -1), len(cards) - 1))
            if position != cursor:
                cursor = position
                waiting = preview = None
        elif key == "arrival" and len(cards) == 2:
            cards.insert(0, ("c", 1))
            if version != "position":
                cursor += 1
        elif key == "ask":
            preview = None
            waiting = sequence
            inbox.append((sequence, cards[cursor]))
        elif key == "reply" and inbox:
            token, card = inbox.popleft()
            if token == waiting or version == "late":
                preview = card
                waiting = None
        elif key == "leave":
            waiting = preview = None
        elif key == "reopen":
            inbox.clear()
            waiting = preview = None
        elif key == "revise":
            name, number = cards[cursor]
            cards[cursor] = (name, number + 1)
            waiting = None
            if version != "stale":
                preview = None
        elif key == "mark" and preview == cards[cursor]:
            if version == "duplicate" or preview not in marks:
                marks.append(preview)
        current = cards[cursor]
        view = "waiting" if waiting is not None else "list"
        if preview:
            view = "preview_" + preview[0]
        frames.append({"focus_" + current[0], view, "marked" if current in marks else "unmarked",
                       f"marks_{len(marks)}"})
    return frames
