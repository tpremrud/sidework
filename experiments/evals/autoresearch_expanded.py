"""Bounded classic Autoresearch in a private local repository of policy receipts."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys

from expanded import METRIC
from expanded_policies import PRIOR
from prepare import digest, json_bytes


HERE = Path(__file__).resolve().parent
TRIALS = {
    "wdc": [
        ({"threshold": 0.33}, "Raise the overlap cutoff"),
        ({"threshold": 0.18}, "Lower the overlap cutoff"),
        ({"containment": True}, "Reward shorter titles contained in longer offers"),
        ({"trigrams": True}, "Blend token overlap with character trigrams"),
        ({"model_guard": True}, "Reject pairs with conflicting model-like codes"),
    ],
    "squad": [
        ({"threshold": 2}, "Require a larger span to null margin"),
        ({"threshold": -2}, "Permit a smaller span to null margin"),
        ({"overflow": True}, "Let any overlapping window supply the best span"),
        ({"quantity_gate": True}, "Require numeric evidence for quantity questions"),
    ],
    "bfcl": [
        ({"numeric": True}, "Parse sentence-final signed and decimal operands"),
        ({"name_weight": True}, "Weight tool names separately from descriptions"),
        ({"typed_values": True}, "Recognize explicitly written boolean and date values"),
    ],
}


def git(lab, *args):
    return subprocess.run(
        ["git", "-C", str(lab), "-c", "user.name=SideWork Local Experiment",
         "-c", "user.email=sidework-local@example.invalid", "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tune(root, evidence, lab):
    evidence.mkdir(parents=True)
    lab.mkdir()
    lab, evidence, root = (path.resolve() for path in (lab, evidence, root))
    git(lab, "init", "-q", "-b", "lab")
    for filename in ("prepare.py", "evaluate.py", "expanded.py", "expanded_policies.py", "test_numeric_calls.py"):
        shutil.copy2(HERE / filename, lab / filename)
    rules = lab / "policy.json"
    winners = {suite: dict(policy) for suite, policy in PRIOR.items()}
    rules.write_bytes(json_bytes(winners))
    git(lab, "add", ".")
    git(lab, "commit", "-qm", "experiment: pin development baselines and available policies")
    initial = git(lab, "rev-parse", "HEAD")
    args = [sys.executable, "-B", str(lab / "expanded.py"), "measure",
            str(root / "development"), str(root / "dev-inference.json")]
    guard = [sys.executable, "-B", str(lab / "test_numeric_calls.py")]
    (evidence / "guard.txt").write_text(subprocess.run(guard, check=True, capture_output=True, text=True).stderr)
    predictions = evidence / "development"
    predictions.mkdir()
    trial_artifact = evidence / "policies"
    trial_artifact.mkdir()
    ledger = evidence / "results.tsv"
    ledger.write_text(
        "# metric_direction: higher_is_better\n"
        "suite\titeration\ttimestamp\tcommit\tmetric\tdelta\tguard\tstatus\tdescription\n"
    )

    def verify(suite, iteration, variant, policy):
        state = trial_artifact / f"{suite}-{iteration}.json"
        state.write_bytes(json_bytes(policy))
        details = predictions / f"{suite}-{iteration}.jsonl.gz"
        raw = subprocess.run([*args, suite, variant, str(state), "--details", str(details)],
                             check=True, text=True, capture_output=True).stdout
        metric = float(raw.strip())
        if not 0 <= metric <= 1:
            raise ValueError(f"Invalid {suite} metric: {metric}")
        return metric

    def record(suite, iteration, commit, metric, delta, guard_status, status, text):
        with ledger.open("a") as handle:
            fields = [suite, iteration, now(), commit, metric, delta, guard_status, status, text]
            handle.write("\t".join(map(str, fields)) + "\n")

    for suite, trials in TRIALS.items():
        baseline = verify(suite, "control", "baseline", PRIOR[suite])
        record(suite, "control", initial, baseline, 0, "pass", "control", "Original simple baseline")
        best = verify(suite, 0, "prior", winners[suite])
        record(suite, 0, initial, best, 0, "pass", "baseline", "December 8 incumbent")
        for iteration, (change, description) in enumerate(trials, start=1):
            git(lab, "log", "--oneline", "-20")
            proposal = winners[suite] | change
            rules.write_bytes(json_bytes(winners | {suite: proposal}))
            git(lab, "add", "policy.json")
            git(lab, "commit", "-qm", f"experiment: {suite} {description}")
            commit = git(lab, "rev-parse", "HEAD")
            try:
                metric = verify(suite, iteration, "winner", proposal)
                guard_ok = subprocess.run(guard, capture_output=True).returncode == 0
            except (subprocess.CalledProcessError, ValueError) as exc:
                git(lab, "revert", "--no-edit", "HEAD")
                (evidence / f"{suite}-{iteration}-error.txt").write_text(str(exc))
                record(suite, iteration, commit, "-", "-", "failed", "crash", description)
                continue
            improvement = metric - best
            mandatory_fix = suite == "bfcl" and iteration == 1
            if guard_ok and (improvement > 0 or mandatory_fix):
                winners[suite], best = proposal, metric
                status = "keep" if improvement > 0 else "keep-required-fix"
            else:
                git(lab, "revert", "--no-edit", "HEAD")
                status = "discard"
            record(suite, iteration, commit, metric, improvement, "pass" if guard_ok else "failed",
                   status, description)
    if not winners["bfcl"].get("numeric"):
        raise ValueError("Required numeric parser fix did not pass the guard")
    split = json.loads((root / "partitions.json").read_bytes())
    freeze = {
        "created_utc": now(), "winners": winners, "metrics": METRIC,
        "development_cases_sha256": split["digests"]["development"],
        "holdout_cases_sha256": split["digests"]["holdout"],
        "development_inference_sha256": digest((root / "dev-inference.json").read_bytes()),
        "policies_sha256": digest((lab / "expanded_policies.py").read_bytes()),
        "selection_commit": git(lab, "rev-parse", "HEAD"),
        "selection_rule": "strict improvement on development only, except required BFCL fix",
    }
    (evidence / "freeze.json").write_bytes(json_bytes(freeze))
    shutil.copy2(root / "partitions.json", evidence / "partitions.json")
    git(lab, "bundle", "create", str(evidence / "trial-history.bundle"), "--all")
    (evidence / "handoff.json").write_bytes(json_bytes({
        "version": "2.1.0", "source": "loop", "status": "BOUNDED", "timestamp": now(),
        "results_tsv": "results.tsv", "findings": [f"{suite}: {policy}" for suite, policy in winners.items()],
        "config": {"goal": "Improve each incumbent on development before frozen confirmation",
                   "scope": "experiments/evals/expanded_policies.py and private policy receipts",
                   "metric": METRIC, "direction": "higher_is_better", "iterations": sum(map(len, TRIALS.values())),
                   "verify": "python3 -B expanded.py measure DEVELOPMENT SAVED_INFERENCE SUITE VARIANT POLICY",
                   "guard": "python3 -B test_numeric_calls.py", "forks": 0},
    }))
    print(json_bytes(freeze).decode(), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("private_git", type=Path)
    options = parser.parse_args()
    print("[autoresearch] mode: classic", file=sys.stderr)
    tune(options.root, options.evidence, options.private_git)
