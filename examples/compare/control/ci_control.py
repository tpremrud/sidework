"""Independent, offline reference for the reviewed CI recipe. Python 3.11+."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def execute(code, cases):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "candidate.py").write_bytes(code)
        (root / "cases.json").write_bytes(encode(cases))
        result = subprocess.run([sys.executable, "-IB", "candidate.py", "cases.json"],
                                cwd=root, env={"HOME": str(root)}, check=True,
                                timeout=30, stdout=subprocess.PIPE)
    answers = parse(result.stdout)
    if (not isinstance(answers, dict) or answers.keys() != {r["id"] for r in cases["cases"]}
            or not all(type(v) is bool for v in answers.values())):
        raise ValueError("Need one Boolean per input path")
    return answers


def grade(answers, labels, rule):
    wanted = {k for k in answers if labels[k] == "regular"
              or (rule == "standard" and labels[k] == "probe")}
    chosen = {k for k, value in answers.items() if value}
    return dict(required=len(wanted), selected=len(chosen),
                missing=sorted(wanted - chosen), extra=sorted(chosen - wanted),
                decision="Hold" if wanted != chosen else "Pass")


def run(project, folder, candidate="swapped", rule="standard", loss="probe1", pin="root",
        revision=None):
    cfg = parse((project / "comparison.json").read_bytes())
    names = [c["id"] for c in cfg["candidates"]]
    if (names != ["legacy", "swapped", "direct"] or candidate not in names[1:]
            or cfg["rules"] != ["standard", "no-leaks"] or rule not in cfg["rules"]
            or any(c["file"] != c["id"] + ".py" for c in cfg["candidates"])
            or (cfg["cases"], cfg["references"]) != ("cases.json", "labels.json")):
        raise ValueError("Expected the CI recipe")
    files = {f: (project / f).read_bytes() for f in
             ["comparison.json", "cases.json", "labels.json", *(n + ".py" for n in names)]}
    inputs = parse(files["cases.json"])
    labels = parse(files["labels.json"])
    titles = {r["id"]: r["title"] for r in inputs["cases"]}
    if (len(titles) != len(inputs["cases"]) or titles.keys() != labels.keys()
            or not set(labels.values()) <= {"regular", "probe", "skip"}):
        raise ValueError("Case and reference mismatch")
    fingerprint = {k: sha(v) for k, v in files.items()}
    source = candidate + ".py"
    saved = folder / "decision.json"
    request = folder / "handoff.json"
    if revision is None:
        folder.mkdir(mode=0o700)
        outputs = {n: execute(files[n + ".py"], inputs) for n in names}
    else:
        if sha(saved.read_bytes()) != (folder / "decision.sha256").read_text().strip():
            raise ValueError("Saved decision changed")
        parent = parse(saved.read_bytes())
        if parent["inputs"] != fingerprint or parent["project"] != str(project.resolve()):
            raise ValueError("Project changed")
        outputs = parent["outputs"]

    def scores(values):
        return {r: {n: grade(v, labels, r) for n, v in values.items()} for r in cfg["rules"]}

    grades = scores(outputs)
    def example(k):
        actual = outputs[candidate][k]
        expected = labels[k] == "regular" or (rule == "standard" and labels[k] == "probe")
        return dict(id=k, path=titles[k], expected=expected, actual=actual)

    failure, protected = example(loss), example(pin)
    if failure["expected"] == failure["actual"] or protected["expected"] != protected["actual"]:
        raise ValueError("Choose a failure and a passing case under the same policy")
    decision = dict(project=str(project.resolve()), inputs=fingerprint, outputs=outputs,
                    grades=grades, candidate=candidate, rule=rule, loss=loss, pin=pin)
    handoff = dict(decision_sha256=sha(encode(decision)), file=source, source_sha256=fingerprint[source],
                   rule=rule, candidate=candidate, failure=failure, protect=protected,
                   instruction="Fix the general selector. Preserve the passing case. Return one Python file.")
    if revision is None:
        saved.write_bytes(encode(decision))
        (folder / "decision.sha256").write_text(handoff["decision_sha256"] + "\n")
        request.write_bytes(encode(handoff))
        return dict(grades=grades, handoff=handoff)

    if parent != decision or request.read_bytes() != encode(handoff):
        raise ValueError("Decision, selection or handoff changed")
    code = revision.read_bytes()
    if code == files[source]:
        raise ValueError("No source change")
    target = folder / ("revision-" + sha(code) + ".json")
    if target.exists():
        raise ValueError("Already checked. Open " + target.name)
    changes = difflib.unified_diff(files[source].decode().splitlines(), code.decode().splitlines(),
                                   source, revision.name, lineterm="")
    pair = dict(inputs, cases=[row for row in inputs["cases"] if row["id"] in (loss, pin)])
    answers = execute(code, pair)
    check = grade(answers, labels, rule)
    report = dict(parent=handoff["decision_sha256"], candidate=candidate, changed_sha256=sha(code),
                  diff=list(changes), pair_rule=rule, pair_outputs=answers, pair_grade=check,
                  decision="Hold", full=None)
    if check["decision"] == "Pass":
        fresh = execute(code, inputs)
        full = scores({candidate: fresh})
        report.update(full=full, outputs=fresh, decision=full[rule][candidate]["decision"],
                      changed_ids=[k for k in titles if fresh[k] != outputs[candidate][k]])
    with target.open("xb") as stream:
        stream.write(encode(report))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--revision", type=Path)
    cli.add_argument("--candidate", default="swapped")
    cli.add_argument("--rule", default="standard")
    cli.add_argument("--loss", default="probe1")
    cli.add_argument("--pin", default="root")
    try:
        print(encode(run(**vars(cli.parse_args()))).decode(), end="")
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        cli.exit(1, str(exc) + "\n")
