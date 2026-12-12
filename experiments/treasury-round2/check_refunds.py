"""Offline seeded cases for format, coverage and reconstruction of the frozen pair."""

import copy
import json
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from refunds import DATES, grade_refund, lines, paired_outcome, requests, score

# Transcriptions are independent of the source-derived grader. These are evaluator fixtures.
ORACLES = {
    "2024-06-12": (224, 1066, 29, 37),
    "2025-04-16": (19, 9089, 5, 163),
}


def golden(date):
    business, individual, business_checks, individual_checks = ORACLES[date]
    eft, checks = business + individual, business_checks + individual_checks
    fields = {
        "II_BUS_EFT": business,
        "II_IND_EFT": individual,
        "V_BUS_EFT": business,
        "V_IND_EFT": individual,
        "V_BUS_CHECK": business_checks,
        "V_IND_CHECK": individual_checks,
    }
    return {
        "numbers": {"eft": eft, "checks": checks, "issued": eft + checks},
        "evidence": [
            {"row": row, "column": "today", "value": n} for row, n in fields.items()
        ],
    }


def test_date(date):
    ids = [r["id"] for r in requests(date)]
    original = golden(date)

    def inspect(records):
        return score(ids, lines(records), lambda _, raw: grade_refund(date, raw))

    def row(i, answer, status="completed"):
        return {"id": ids[i], "status": status, "text": json.dumps(answer)}

    def mutate(change):
        candidate = copy.deepcopy(original)
        change(candidate)
        return grade_refund(date, json.dumps(candidate))

    perfect = [row(i, original) for i in (1, 0)]
    perfect[0]["metadata"] = "with a literal Unicode line separator\u2028in the field"
    assert paired_outcome(inspect(perfect)) == "both pass"
    assert [r["id"] for r in inspect(perfect)["entries"]] == ids
    alias = mutate(lambda a: [c.update(row_id=c.pop("row")) for c in a["evidence"]])
    assert not alias["passed"] and alias["format_diagnostic"]["passed"]
    assert not mutate(lambda a: a["numbers"].update(issued=a["numbers"]["issued"] + 1))[
        "numbers_ok"
    ]
    assert not mutate(lambda a: a["evidence"].append(a["evidence"][0]))["evidence_ok"]
    assert not mutate(lambda a: a["evidence"][0].update(column="mtd"))["evidence_ok"]
    assert not mutate(lambda a: a["evidence"].pop())["evidence_ok"]
    assert not mutate(lambda a: a["evidence"][0].update(value=True))["evidence_ok"]
    assert not mutate(
        lambda a: a["numbers"].update(
            issued=a["numbers"]["issued"] + a["numbers"]["eft"]
        )
    )["passed"]
    assert (
        paired_outcome(inspect([row(0, original, "failed"), perfect[0]]))
        == "incomplete"
    )
    assert (
        inspect([])["graded"] == 0
        and inspect([perfect[0]])["entries"][0]["status"] == "missing"
    )
    malformed = dict(perfect[0], text='{"numbers":{}, "numbers":{}, "evidence":[]}')
    invalid = inspect([perfect[1], malformed])
    assert (
        not invalid["complete"] and invalid["completed"] == 2 and invalid["graded"] == 1
    )
    for token in ("NaN", "Infinity", "-Infinity"):
        raw = json.dumps(original).replace(str(original["numbers"]["issued"]), token, 1)
        case = inspect([perfect[0], dict(perfect[1], text=raw)])
        assert case["graded"] == 1 and paired_outcome(case) == "incomplete"
    # The envelope can contain JSON escaping for an unpaired surrogate.
    lone = json.dumps(dict(perfect[1], text=chr(0xD800))).encode()
    case = score(
        ids, lone + b"\n" + lines([perfect[0]]), lambda _, t: grade_refund(date, t)
    )
    assert case["graded"] == 1 and case["entries"][0]["text_encoding_error"]
    for extra in [perfect[0], dict(perfect[0], id="unknown")]:
        try:
            inspect([*perfect, extra])
        except ValueError:
            pass
        else:
            raise AssertionError("Ambiguous assignment was accepted")
    # Alter only a saved answer and score it from its new bytes, then restore the original.
    with tempfile.TemporaryDirectory() as temp:
        saved = Path(temp) / "responses.jsonl"
        raw = lines(perfect)
        changed = copy.deepcopy(perfect)
        answer = json.loads(changed[0]["text"])
        answer["numbers"]["issued"] += 1
        changed[0]["text"] = json.dumps(answer)
        receipts = []
        for payload in (raw, lines(changed), raw):
            saved.write_bytes(payload)
            receipts.append(
                score(ids, saved.read_bytes(), lambda _, s: grade_refund(date, s))
            )
        assert [paired_outcome(r) for r in receipts] == [
            "both pass",
            "documents only",
            "both pass",
        ]
        assert (
            receipts[0] == receipts[2]
            and receipts[0]["results_sha256"] != receipts[1]["results_sha256"]
        )
    return {
        "day": date,
        "reference": original["numbers"],
        "good_pair": 2,
        "alias_strict": False,
        "alias_only_sensitivity": True,
        "invalid_prevents_comparison": True,
        "saved_edit_and_restore": ["both pass", "documents only", "both pass"],
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "kind": "seeded offline checks",
                "provider_calls": 0,
                "checks": [test_date(d) for d in DATES],
            },
            indent=2,
        )
    )
