"""Check the saved experiment offline and print an inspectable pair of answers."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median

from verifier import score

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replay(phase, case_id):
    folder = ROOT / "evidence" / phase
    freeze = read(folder / "freeze.json")
    archive = json.loads(gzip.decompress((folder / "inputs.json.gz").read_bytes()))
    require(set(archive) == set(freeze["cases"]), "Unexpected case coverage")
    for key, expected in freeze["sha256"].items():
        if key.startswith("inputs/"):
            blob = archive[Path(key).stem].encode()
        else:
            path = ROOT / key if key in ("worker.py", "verifier.py") else folder / key
            blob = path.read_bytes()
        require(digest(blob) == expected, f"Frozen input changed: {key}")
    require(
        digest((ROOT / "cloud.py").read_bytes()) == freeze["driver_sha256"],
        "Controller changed",
    )
    truth = read(folder / "gold.json")
    results = read(folder / "results.json")
    scores = score(truth, results)
    require(scores == read(folder / "scores.json"), "Published scores changed")
    receipts = read(folder / "calls.json")
    require(
        scores == json.loads(receipts["verify"]["stdout"]),
        "Remote verification disagrees",
    )
    require(
        set(receipts) == {"verify"} | {key.replace("/", "-") for key in results},
        "Call coverage",
    )
    require(
        all(
            c["state"] == "completed" and c["exit_code"] == 0 for c in receipts.values()
        ),
        "Remote process failed",
    )
    fixed = {}
    examples = {}
    for key in freeze["cases"]:
        case = json.loads(archive[key])
        reference = truth["cases"][key]

        def total(name):
            (row,) = [
                r
                for r in case["flow"]
                if r["account_type"] == "Treasury General Account Total " + name
            ]
            return row["transaction_today_amt"]

        incoming, outgoing = total("Deposits"), total("Withdrawals")
        fixed[key] = case["opening"] + incoming - outgoing
        examples[key] = {
            "date": reference["date"],
            "opening_millions": case["opening"],
            "deposits_millions": incoming,
            "withdrawals_millions": outgoing,
            "published_close_millions": reference["amount"],
            "fixed_recipe_millions": fixed[key],
        }
        for arm in ("base", "book"):
            row = results[f"{arm}/{key}"]
            receipt = receipts[f"{arm}-{key}"]
            mounts = receipt["mounts"]
            boot = json.loads(receipt["stdout"])["boot_id"]
            require(
                boot == row["boot_id"]
                and set(mounts)
                == {"common", "data", "out", "weights"}
                | ({"memory"} if arm == "book" else set()),
                "Worker identity or mounts changed",
            )
            require(
                all(bool(ro) == (name != "out") for name, (_, ro) in mounts.items()),
                "Worker mount permission changed",
            )
            examples[key][arm] = {
                "actions": [a["action"] for a in row["actions"]],
                "answer_millions": row["answer_millions"],
                "book_sha256": row["book_sha256"],
            }
    require(
        all(v[1] for v in receipts["verify"]["mounts"].values()),
        "Verifier should be read-only",
    )
    if case_id:
        print((folder / "question.md").read_text().strip())
        print(json.dumps(examples[case_id], indent=2))
        return
    output = {
        "phase": phase,
        "correct": scores["correct"],
        "fixed_within_tolerance": sum(
            abs(v - truth["cases"][k]["amount"]) <= truth["tolerance"]
            for k, v in fixed.items()
        ),
        "fixed_exact": sum(v == truth["cases"][k]["amount"] for k, v in fixed.items()),
    }
    for arm in ("base", "book"):
        rows = [r for k, r in results.items() if k.split("/")[0] == arm]
        output[arm] = {
            "tool_calls": sum(len(r["actions"]) for r in rows),
            "prompt_tokens": sum(
                a["prompt_tokens"] for r in rows for a in r["actions"]
            ),
            "median_worker_seconds": round(
                median((r["ended_ns"] - r["started_ns"]) / 1e9 for r in rows), 3
            ),
            "failures": sum(r["failure"] is not None for r in rows),
        }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["november", "december"])
    parser.add_argument(
        "--case", dest="case_id", choices=[f"case-{i:02d}" for i in range(1, 11)]
    )
    args = parser.parse_args()
    replay(args.phase, args.case_id)
