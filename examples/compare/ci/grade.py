"""Count both directions of the set difference on the requested cases."""
import json
from pathlib import Path
import sys

cases, references, output, rule = sys.argv[1:]
rows = json.loads(Path(cases).read_bytes())["cases"]
labels = json.loads(Path(references).read_bytes())
decisions = json.loads(Path(output).read_bytes())
accepted = {"standard": {"regular", "probe"}, "no-leaks": {"regular"}}[rule]
ids = [row["id"] for row in rows]
if len(set(ids)) != len(ids) or decisions.keys() != set(ids):
    raise ValueError("Expected one decision per input path")
if any(type(value) is not bool for value in decisions.values()):
    raise ValueError("Selections must be JSON booleans")
if any(labels[key] not in ("regular", "probe", "skip") for key in ids):
    raise ValueError("Unknown path category")

required = {key for key in ids if labels[key] in accepted}
selected = {key for key in ids if decisions[key]}
metrics = {
    "Selected": len(selected),
    "Required": len(required),
    "Missing": len(required - selected),
    "Extra": len(selected - required),
}
grades = []
for key in ids:
    want, got = key in required, key in selected
    detail = "Correct" if want == got else ("Missing path" if want else "Extra path")
    grades.append({
        "id": key,
        "ok": want == got,
        "expected": "Include" if want else "Skip",
        "actual": "Include" if got else "Skip",
        "detail": detail,
    })
print(json.dumps({"metrics": metrics, "rows": grades}))
