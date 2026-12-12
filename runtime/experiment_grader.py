"""Pure reference calculations. The scorer never trusts a submitted total."""
import json
import sys


def refunds(case):
    eft = case["table_II"]["individual_eft"] + case["table_II"]["business_eft"]
    checks = case["table_V"]["individual_checks"] + case["table_V"]["business_checks"]
    return {"eft": eft, "checks": checks, "issued": eft + checks}


def evaluate(grader, case, answer):
    reference = {"refund-numbers-v1": refunds}[grader](case)
    passed = (type(answer) is dict and answer.keys() == reference.keys()
              and all(type(answer[k]) is int and answer[k] == v for k, v in reference.items()))
    return {"reference": reference, "passed": passed}


if __name__ == "__main__":
    print(json.dumps(evaluate(**json.load(sys.stdin))))
