"""Recheck two independent search datasets with only the Python standard library.

Each processing worker projects a different ranker and presentation order.
The read-only worker recomputes both projections, then joins the hidden labels.
It never imports code from a job, interprets a model instruction or calls a model.
"""
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

HISTORY = "esci-us-heldout-20261208"
ROWS = "cda2f4c55ec4c6077eb0c305dbf766c73b3d90b407676ab8ac39a41517e133b9"
ARCHIVE = "708bd26741942d54672440fbae0d0da3ad46a4208b1ce707b6bbf00b207a32c6"
PACKET = "678fd9a96dc98fbe9fc7b1af3bd262787eefc9837adab168b683f436139c4fa0"
ANSWERS = "192c746a9ee8e4b341d5b761fa27b8cca60fd19debd50b1b11a5e46e2e719c0a"
ASSIGNMENT = "dad4f3b31089f8b6b8340934df58b402213437611c38789c1261fd06ab05eb6b"
QUESTIONS = "bcea9b4b80f2965f0da0e161957f0782ab935fb009d8817e22f53df68c4663a7"
QUEUE = "d7b58cdf65bd197beba536a39d2324466f186edb4bfa7c670b3a67718c371dd4"
NAMES = ("baseline", "attributes")
FIELDS = ("exact", "substitute", "complement", "irrelevant")
RULES = {"priority": ("EC", "EI"), "irrelevant": ("EI",)}
STUDY = "search-a-us-release-v2"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parsed(raw):
    def unique(entries):
        obj = dict(entries)
        require(len(entries) == len(obj), "Ambiguous field")
        return obj
    def invalid(_):
        raise ValueError("Invalid JSON number")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def checked(path, digest, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        require(stat.S_ISREG(meta.st_mode) and 0 < meta.st_size <= limit, "Unexpected input")
        raw = stream.read(limit + 1)
    require(len(raw) == meta.st_size and sha(raw) == digest, "Changed evidence")
    return raw


def check_rating(record):
    require(type(record) is dict and record.keys() == {"a", "b"}, "Missing comparison")
    values = {}
    for slot in ("a", "b"):
        obj = record[slot]
        require(type(obj) is dict and obj.keys() == {*FIELDS, "reason"} and type(obj["reason"]) is str,
                "Invalid rating shape")
        scores = [obj[field] for field in FIELDS]
        require(all(type(v) is int and 0 <= v <= 100 for v in scores), "Invalid probability")
        values[slot] = scores
    return values


def one_case(row, position, ratings, invalid):
    identity = f"pair-{position + 1:03d}"
    query = row["query_id"]
    require(row["case"] == identity and type(query) is int, "Changed case")
    require(row["tie"] == sha(f"sidework-triage-v1|queue|{query}".encode()), "Changed tie rule")
    views = row["views"]
    require(len(views) == 2 and {views[0]["a"], views[0]["b"]} == {"before", "after"}
            and views[1]["a"] == views[0]["b"] and views[1]["b"] == views[0]["a"], "Invalid reversal")
    risks = []
    for j, view in enumerate(views):
        require(view["id"] == f"{identity}-{j + 1}", "Wrong presentation")
        sample = ratings[j][position]
        sums = [sum(sample[key]) for key in ("a", "b")]
        if sums != [100, 100]:
            invalid.append({"id": view["id"], "sums": sums})
            continue
        products = {view[slot]: sample[slot] for slot in ("a", "b")}
        risks.append(products["before"][0] * sum(products["after"][2:]))
    return (-min(risks), row["tie"], identity) if len(risks) == 2 else None


def rank(rows, left, right):
    require(len(rows) == len(left) == len(right) and len(rows) >= 20, "Incomplete assignments")
    require(len({r["query_id"] for r in rows}) == len(rows), "Duplicate case")
    invalid, manual, candidates = [], [], []
    for i, row in enumerate(rows):
        case = one_case(row, i, (left, right), invalid)
        if case is None:
            manual.append(row["case"])
        else:
            candidates.append(case)
    require(len(invalid) <= 1, "This diagnostic covers exactly one invalid view at most")
    # Reserve a real slot for manual inspection. Never use its surviving score.
    suggested = [entry[2] for entry in sorted(candidates)[:20 - len(manual)]]
    selected = manual + suggested
    # The held-out judgments are first consulted after selection.
    labels = {r["case"]: r["labels"]["before"] + r["labels"]["after"] for r in rows}
    require(all(len(v) == 2 and set(v) <= set("ESCI") for v in labels.values()), "Malformed label")
    counts = {}
    for key, losses in RULES.items():
        counts[key] = {"manual": sum(labels[k] in losses for k in manual),
                       "assisted": sum(labels[k] in losses for k in suggested),
                       "reverse": sum(labels[k][::-1] in losses for k in selected)}
    return {"strict": "withheld" if invalid else "complete", "invalid": invalid,
            "queue": selected, "counts": counts}


def historical(raw):
    unpacked = gzip.decompress(raw)
    require(sha(unpacked) == ROWS, "Historical records changed")
    seen = set()
    for line in unpacked.splitlines():
        entry = json.loads(line)
        qid = entry["query_id"]
        require(entry["run_id"] == HISTORY and entry["locale"] == "us" and qid not in seen, "Historical run")
        seen.add(qid)
        yield entry


def projection(inbox, side):
    archive = checked(inbox / "history.gz", ARCHIVE, 8 << 20)
    top = []
    for row in historical(archive):
        product = row["rankings"][NAMES[side]]["top"][0]
        top.append([row["query_id"], product["product_id"], product["label"]])
    require(len(top) == 8956, "Historical coverage")
    replies = checked(inbox / "replies.jsonl", ANSWERS, 1 << 20).splitlines()
    require(len(replies) == 400, "Reply coverage")
    scores = []
    for pos, raw in enumerate(replies[side::2]):
        row = parsed(raw)
        require(row["slot"] == pos * 2 + side and row["id"] == f"pair-{pos + 1:03d}-{side + 1}"
                and row["status"] == "completed" and sha(row["text"].encode()) == row["text_hash"], "Reply changed")
        scores.append(check_rating(parsed(row["text"])))
    return canonical({"side": side, "first": top, "ratings": scores})


def recount(archive, views, packet, rule):
    pair_count = 0
    codes = []
    examples = {}
    for i, row in enumerate(historical(archive)):
        pair_count += row["candidate_count"]
        earlier, later = [v["first"][i] for v in views]
        if earlier[1] == later[1]:
            continue
        qid = row["query_id"]
        if qid in (31889, 80253, 91984):
            examples[f"us:{qid}"] = row, len(codes)
        codes.append(earlier[2] + later[2])
    require(len(codes) == 1455 and pair_count == 181701 and packet["judged_pairs"] == pair_count
            and packet["queries"] == 8956 and packet["source_rows_sha256"] == ROWS and packet["run_id"] == HISTORY
            and "".join(codes) == packet["transition_codes"], "Packet disagrees with previous ranking")
    require(len(packet["cases"]) == 3 and {c["id"] for c in packet["cases"]} == examples.keys(), "Case set")
    for case in packet["cases"]:
        row, index = examples[case["id"]]
        require(case["offset"] == index and case["query"] == row["query"], "Wrong anchor")
        for field, ranker in zip(("before", "after"), NAMES):
            item = row["rankings"][ranker]["top"][0]
            require(all(item[k] == v for k, v in case[field].items()), "Changed product")
    totals = Counter(codes)
    return {"queries": len(views[0]["first"]), "pairs": pair_count, "changed": len(codes),
            "losses": sum(totals[c] for c in RULES[rule]), "gains": sum(totals[c[::-1]] for c in RULES[rule])}


def grade(root, rule):
    require(rule in RULES, "Unknown rule")
    inbox = root / "input"
    views, pins = [], []
    for side, folder in enumerate(("left", "right")):
        expected = projection(inbox, side)
        pin = sha(expected)
        views.append(parsed(checked(root / folder / "snapshot.json", pin, 1 << 20)))
        pins.append(pin)
    packet = parsed(checked(root / "audit" / "packet.json", PACKET, 65536))
    scores = recount(checked(inbox / "history.gz", ARCHIVE, 8 << 20), views, packet, rule)
    assignment = parsed(checked(root / "audit" / "assignment.json", ASSIGNMENT, 131072))
    require(assignment["requests_sha256"] == QUESTIONS and assignment["study"] == STUDY, "Wrong study")
    decision = rank(assignment["cases"], *[v["ratings"] for v in views])
    queue_pin = sha(canonical(decision["queue"]))
    require(queue_pin == QUEUE and decision["invalid"] == [{"id": "pair-117-2", "sums": [100, 102]}],
            "Review order or invalid case changed")
    return {"rule": rule, "archive": ROWS, "packet": PACKET, "responses": ANSWERS, "queue": queue_pin,
            "artifacts": pins, "historical": scores, "invalid": decision["invalid"],
            "status": decision["strict"], "diagnostic": decision["counts"][rule]}


def run(root, task, challenge, parent):
    boot = sha(Path("/proc/sys/kernel/random/boot_id").read_bytes())
    if task in NAMES:
        payload = projection(root / "input", NAMES.index(task))
        with (root / "output" / "snapshot.json").open("xb") as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        result = {"size": len(payload), "sha": sha(payload)}
    else:
        if task == "irrelevant":
            require(sha(canonical(grade(root, "priority"))) == parent, "Earlier grade mismatch")
        else:
            require(task == "priority" and parent == "-", "Check review order")
        result = grade(root, task)
    print(canonical({"task": task, "challenge": challenge, "boot": boot,
                     "parent": parent, "result": result}).decode(), end="")


if __name__ == "__main__":
    run(Path("/mnt/archil"), *sys.argv[1:])
