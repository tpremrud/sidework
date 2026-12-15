"""Pure reference calculations. The scorer never trusts a submitted total."""
import json
import sys

TASKS = {
    "daily-refunds-v1": {
        "grader": "refund-numbers-v1", "summary": "issued", "fields": "table_II table_V",
        "labels": {"eft": "EFT", "checks": "Checks", "issued": "Issued"},
        "question": "How much was issued by EFT and check today?",
        "scope": "Numbers only. EFT appears twice and counts once.",
    },
    "customs-deposits-v1": {
        "grader": "customs-periods-v1", "summary": "gross_today", "fields": "deposits",
        "labels": {"gross_today": "Today", "gross_mtd": "Month to date"},
        "question": "What gross customs and excise deposits did Treasury report?",
        "scope": "Gross deposits only. No conclusion about net revenue.",
    },
    "word-count-v1": {
        "grader": "whitespace-count-v1", "summary": "words", "fields": "text",
        "labels": {"words": "Count"},
        "question": "How many words are in this sentence?",
        "scope": "Local control. Whitespace separates words.",
    },
}


def refunds(case):
    a, b = case["table_II"], case["table_V"]
    eft = a["individual_eft"] + a["business_eft"]
    checks = b["individual_checks"] + b["business_checks"]
    evidence = [
        f"II EFT    {a['business_eft']:,} + {a['individual_eft']:,} = {eft:,}",
        f"V EFT     {b['business_eft']:,} + {b['individual_eft']:,} (same)",
        f"V checks  {b['business_checks']:,} + {b['individual_checks']:,} = {checks:,}",
        f"Issued    {eft:,} + {checks:,} = {eft + checks:,}",
    ]
    return {"eft": eft, "checks": checks, "issued": eft + checks}, evidence


def customs(case):
    row = case["deposits"]
    return {"gross_today": row["today"], "gross_mtd": row["mtd"]}, [
        "Table II · deposits", "Customs and certain excise taxes",
        f"Today {row['today']:,}", f"Month to date {row['mtd']:,}", f"Fiscal year {row['fytd']:,}",
    ]


def words(case):
    return {"words": len(case["text"].split())}, [case["text"]]


def evaluate(grader, case, answer):
    reference, evidence = {
        "refund-numbers-v1": refunds, "customs-periods-v1": customs, "whitespace-count-v1": words,
    }[grader](case)
    passed = (type(answer) is dict and answer.keys() == reference.keys()
              and all(type(answer[k]) is int and answer[k] == v for k, v in reference.items()))
    return {"reference": reference, "passed": passed, "evidence": evidence}


if __name__ == "__main__":
    print(json.dumps(evaluate(**json.load(sys.stdin))))
