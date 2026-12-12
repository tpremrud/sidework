"""Independent arithmetic and evidence checks for daily refund reconciliation."""

import json
from decimal import Decimal, InvalidOperation

from october import enum, obj, validate
from refunds import reject_constant, unique


COMPONENTS = {
    "business_eft": ("II_BUS_EFT", "V_BUS_EFT"),
    "individual_eft": ("II_IND_EFT", "V_IND_EFT"),
    "business_checks": ("V_BUS_CHECK",),
    "individual_checks": ("V_IND_CHECK",),
}
REFUND_CELLS = frozenset(cell for group in COMPONENTS.values() for cell in group)
CELLS = REFUND_CELLS | {"II_CBP"}
SCHEMA = obj(
    {
        "decision": enum(("approve", "reject", "defer")),
        "issue": enum(("none", "missing", "conflict")),
        "amounts": obj({k: {"type": ["integer", "null"]} for k in (*COMPONENTS, "total")}),
        "citations": {
            "type": "array",
            "items": obj({"cell": enum(CELLS), "amount": {"type": "integer"}}),
        },
    }
)


def evaluate(rows, proposed):
    """Compute the signed total and supporting cells from a single-issue packet."""
    if type(proposed) is not int:
        raise ValueError("A source proposal must be an integer")
    cells = {}
    for r in rows:
        if (
            not isinstance(r, dict)
            or set(r) != {"cell", "amount"}
            or not isinstance(r["cell"], str)
            or r["cell"] not in CELLS
            or type(r["amount"]) is not int
        ):
            raise ValueError("Invalid source cell or amount")
        if r["cell"] in cells:
            raise ValueError("Repeated source cell ID")
        cells[r["cell"]] = r["amount"]

    amounts = {}
    issues = set()
    for component, group in COMPONENTS.items():
        values = {cells[cell] for cell in group if cell in cells}
        if len(values) == 1:
            amounts[component] = values.pop()
        else:
            amounts[component] = None
            issues.add("conflict" if values else "missing")
    if len(issues) > 1:
        raise ValueError("The study schema permits only one issue type per packet")
    issue = next(iter(issues), "none")
    if issue == "none":
        amounts["total"] = sum(amounts.values())
        decision = "approve" if amounts["total"] == proposed else "reject"
    else:
        amounts["total"] = None
        decision = "defer"
    return {
        "decision": decision,
        "issue": issue,
        "amounts": amounts,
        "citations": [{"cell": cell, "amount": value} for cell, value in cells.items() if cell in REFUND_CELLS],
    }


def grade(rows, proposed, raw):
    """Score one completed response; malformed answers raise ValueError."""
    if not isinstance(raw, (str, bytes, bytearray)):
        raise ValueError("Expected JSON text")
    try:
        answer = json.loads(
            raw, object_pairs_hook=unique, parse_float=Decimal, parse_constant=reject_constant
        )
    except (InvalidOperation, RecursionError) as err:
        raise ValueError("Unrepresentable JSON response") from err
    validate(answer, SCHEMA)
    rows = tuple(rows)
    reference = evaluate(rows, proposed)
    submitted = [(r["cell"], r["amount"]) for r in answer["citations"]]
    cited = set(submitted)
    required = {(r["cell"], r["amount"]) for r in reference["citations"]}
    displayed = {(r["cell"], r["amount"]) for r in rows}
    checks = {
        "decision_ok": answer["decision"] == reference["decision"],
        "issue_ok": answer["issue"] == reference["issue"],
        "components_ok": all(answer["amounts"][k] == reference["amounts"][k] for k in COMPONENTS),
        "total_ok": answer["amounts"]["total"] == reference["amounts"]["total"],
        "evidence_ok": len(cited) == len(submitted) and required <= cited <= displayed,
    }
    return {"passed": all(checks.values()), "decision": answer["decision"], **checks}
