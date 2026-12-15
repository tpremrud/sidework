"""Check the recorded job sequence and optionally recount both bundled review packets."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

HERE = Path(__file__).resolve().parent
PINS = {
    "receipt.json": "1df1e68549ec4812a450b6f6dd158368cf190a978f000189a2461ce1821888a7",
    "trace.json": "248139f9a75a4881b3ea33bd7ce5397254c7219b0b6dd3a7b39aadb8434319ee",
    "evidence.py": "b2bf0dac755bd8d57c9d70e27845242ae139324d2c877a963c901d4f7051c8af",
    "historical-us-v1.json": "678fd9a96dc98fbe9fc7b1af3bd262787eefc9837adab168b683f436139c4fa0",
    "study-us-v2.json": "8c5b2bb4a42d6e32c9ba1fad019ba143ca834e582352f39450596a8da7c43b36",
}
ORDER = ("baseline", "attributes", "priority", "irrelevant")
RULES = {"priority": ("EC", "EI"), "irrelevant": ("EI",)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected a file")
        data = f.read(262145)
    require(len(data) <= 262144 and sha256(data).hexdigest() == PINS[path.name], f"Changed {path.name}")
    return data


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def validate(receipt, trace):
    require(trace["schema"] == "sidework.review-record.v1" and receipt["schema"] == "sidework.disk-review.v1"
            and receipt["status"] == "verified", "Wrong review record")
    jobs, inputs = trace["jobs"], trace["inputs"]
    cloud, history, study = receipt["archil"], receipt["historical"], receipt["study"]
    require(trace["worker_sha256"] == inputs["input/evidence.py"]["sha"] == PINS["evidence.py"], "Changed worker")
    require(trace["operator_steps"] == ["inventory", "stage", "process", "priority", "irrelevant", "clean", "inventory"]
            and trace["requested"]["egress"] == cloud["egress"] == "deny" and cloud["read_only"] is True,
            "Unexpected steps or mounts")
    require(cloud["worker_count"] == len(jobs) == 4 and len(inputs) == 7 and len(trace["outputs"]) == 2,
            "Missing job or object")
    require(cloud["source_upload_bytes"] == sum(i["size"] for i in inputs.values()), "Wrong staged size")
    require(cloud["regrade_model_calls"] == cloud["regrade_upload_bytes"] == 0
            and cloud["regrade_reply_bytes"] == jobs[-1]["reply_bytes"], "Wrong recheck totals")
    require(study["verdict"] == "withheld" and (study["valid"], study["delivered"], study["complete"], study["pairs"])
            == (399, 400, 199, 200), "Trial must remain withheld")
    boots, artifacts = set(), []
    previous = stamp(trace["staged"])
    for i, (job, name) in enumerate(zip(jobs, ORDER)):
        reply = job["reply"]
        require(job["task"] == reply["task"] == name and job["exit"] == 0, "Unexpected operation")
        require(previous <= stamp(job["intent"]) <= stamp(job["started"]) <= stamp(job["completed"]), "Out of order")
        previous = stamp(job["completed"])
        require(reply["boot"] == cloud["boots"][i] and reply["boot"] not in boots, "Repeated worker")
        boots.add(reply["boot"])
        require(sha256(encode(reply)).hexdigest() == job["reply_sha256"] and len(encode(reply)) == job["reply_bytes"],
                "Reply changed")
        mounts = {m["path"]: (m["folder"], m["read_only"], m["conditional"]) for m in job["mounts"]}
        expected = {"input": ("input", True, False)}
        if i < 2:
            folder = ("left", "right")[i]
            expected["output"] = (folder, False, True)
            require(reply["result"] == trace["outputs"][f"{folder}/snapshot.json"], "Different saved snapshot")
            artifacts.append(reply["result"]["sha"])
        else:
            expected.update({k: (k, True, False) for k in ("audit", "left", "right")})
            value = reply["result"]
            require(value["artifacts"] == artifacts and value["rule"] == name and value["status"] == study["verdict"],
                    "Wrong projections, rule or verdict")
            require(value["historical"] == {**{k: history[k] for k in ("queries", "pairs", "changed")}, **history[name]},
                    "Wrong historical count")
            require(value["responses"] == inputs["input/replies.jsonl"]["sha"] == study["responses_sha256"]
                    and value["packet"] == inputs["audit/packet.json"]["sha"] == history["packet_sha256"]
                    and value["archive"] == history["rows_sha256"] and value["queue"] == study["queue_sha256"],
                    "Another source or queue")
        require(len(mounts) == len(job["mounts"]) and mounts == expected, "Unexpected access")
        parent = sha256(encode(jobs[2]["reply"]["result"]) + b"\n").hexdigest() if i == 3 else "-"
        require(reply["parent"] == parent, "Original grade not linked")
    end = trace["cleanup"]
    require(receipt["completed_at"] == jobs[-1]["completed"] and stamp(end["completed"]) >= previous
            and end["deleted"] == 9 and end["remaining"] == end["incomplete_uploads"] == 0
            and end["second_listing"] is True, "Incomplete closeout")


def recount(receipt, trace):
    folder = HERE.parent / "search/review/fixtures"
    original = json.loads(read(folder/"historical-us-v1.json"))
    study = json.loads(read(folder/"study-us-v2.json"))
    pairs = original["transition_codes"]
    codes = [pairs[i:i+2] for i in range(0, len(pairs), 2)]
    history = receipt["historical"]
    require((original["run_id"], original["queries"], original["judged_pairs"], len(codes), original["source_rows_sha256"])
            == tuple(history[k] for k in ("run_id", "queries", "pairs", "changed", "rows_sha256")), "Different archive")
    order = [row["id"] for row in study["queue"]]
    require(len(order) == len(set(order)) == 20 and sha256(encode(order)+b"\n").hexdigest()
            == study["queue_sha256"] == receipt["study"]["queue_sha256"], "Different queue")
    coverage = study["strict_coverage"]
    require(study["status"] == "withheld" and coverage["valid_completions"] == 399 and coverage["pairs_complete"] == 199
            and study["provenance"]["responses_sha256"] == receipt["study"]["responses_sha256"]
            and study["provenance"]["manifest_sha256"] == trace["inputs"]["audit/assignment.json"]["sha"],
            "Different trial")
    labels = [row["transition"] for row in study["queue"]]
    for name, rule in RULES.items():
        require(history[name] == dict(losses=sum(c in rule for c in codes), gains=sum(c[::-1] in rule for c in codes)),
                "Historical counts changed")
        value = next(j for j in trace["jobs"] if j["task"] == name)["reply"]["result"]
        require(value["diagnostic"] == dict(manual=int(labels[0] in rule), assisted=sum(c in rule for c in labels[1:]),
                                            reverse=sum(c[::-1] in rule for c in labels)), "Diagnostic counts changed")
        require(value["invalid"] == [dict(id=study["failure_id"], sums=sorted(study["malformed_slot_sums"].values()))],
                "Different failure")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", action="store_true", help="also check the two search fixtures")
    options = parser.parse_args()
    read(HERE/"evidence.py")
    receipt = json.loads(read(HERE/"receipt.json"))
    trace = json.loads(read(HERE/"trace.json"))
    validate(receipt, trace)
    if options.packets:
        recount(receipt, trace)
    print("Recorded Archil review · 4 distinct boot hashes · checked locally")
    for key in RULES:
        counts = receipt["historical"][key]
        print(f"{key.capitalize()} · {counts['losses']} losses, {counts['gains']} gains")
    print("Separate trial · 399 of 400 valid · release verdict withheld")
    print("Recorded recheck · 939 JSON bytes · no new input upload or model call")
    if options.packets:
        print("Recounted 1,455 changes and 20 diagnostic slots from the bundled packets.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        sys.exit("Could not verify this recording. Restore the complete original files and try again.")
