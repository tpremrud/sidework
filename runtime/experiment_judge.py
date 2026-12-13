"""Offline check of a submitted answer, with no assignment, provider or other answers in the process."""
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    # Isolated Python (-I) excludes even the trusted directory containing this script.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from experiment_grader import evaluate
from experiment_results import controller_reference
from experiment_verifier import check
from worker import digest, encoded


def fingerprint(*files):
    root = Path(__file__).resolve().parent
    return digest(encoded({name: digest((root / name).read_bytes()) for name in files}))


def version():
    return fingerprint("experiment_judge.py", "experiment_results.py", "experiment_grader.py", "experiment_verifier.py")


def display_answer(grader, answer):
    return answer["numbers"] if grader == "refund-citations-v1" else answer


def judge(grader, case, answer):
    if grader != "refund-citations-v1":
        return evaluate(grader, case, answer)
    grade = check(case, encoded(answer))
    reference, evidence = controller_reference(case)
    if grade["reference"] != reference:
        raise ValueError("Source calculations disagree")
    citations = [f"{c['row']} · {c['column']} · {c['value']:,}" for c in answer["evidence"]]
    return {**grade, "evidence": evidence, "citations": citations}


if __name__ == "__main__":
    print(json.dumps(judge(**json.load(sys.stdin))))
