"""Regression and shortcut controls for the five-task scorer. No model calls."""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from grade import grade, reference

OCTOBER = {
    1: {"cash_change": 9674, "financing": 17783, "nondebt": -8108, "residual": -1},
    2: {
        "gross_issues": 927631,
        "issue_cash": 256269,
        "redemption_cash": 238486,
        "net_cash": 17783,
        "largest_adjustment": [-669365],
    },
    3: {"eft": 214, "checks": 1653, "issued": 1867},
    4: {"subject_bridge": 35605850, "exposure_change": 33979, "headroom": None},
    5: {"gross_today": 118, "gross_mtd": 738},
}
# The human-readable examples below exercise reader instructions; the recorded verdicts
# are fixture labels. The scorer consumes blinded reviews, never keyword predictions.
PROSE = {
    1: "The financing inflow covered the non-debt drain and left cash higher. Independently rounded printed lines leave the one-million shortfall; its transaction-level cause is unknown.",
    2: "The largest deduction was issue-side government-account transactions, 669,365. These gross debt transactions include government-account activity that does not deliver the same cash to the TGA. Both reconstructed cash amounts equal the Table II controls.",
    3: "The business 139 and individual 75 electronic refunds in II and V repeat the same flows. Adding the 1,653 of issued checks to EFT gives issuance; the issue date does not tell us when a check cleared.",
    4: "The reconstructed closing exposure equals the printed subject-to-limit closing balance. The applicable ceiling was suspended, so there is no finite subtraction; this statement does not establish remaining financing capacity.",
    5: "Yes, the gross deposit claim matches the named customs and certain excises row. It combines import duties and some excises; it does not isolate the refunds and rebates needed to determine net daily tariff revenue.",
}


def fixed_response(ref):
    citations = []
    for routes in ref["groups"].values():
        for row, col in routes[0]:
            entry = {
                "row": row,
                "column": col,
                "value": row if col == "note" else ref["available"][row][col],
            }
            if entry not in citations:
                citations.append(entry)
    numbers = {k: v[0] if isinstance(v, list) else v for k, v in ref["numbers"].items()}
    return {
        "numbers": numbers,
        "evidence": citations,
        "explanation": PROSE[ref["task"]],
    }


def fixture_review(ref, missing=(), contradiction=False):
    return {
        "predicates": {k: k not in missing for k in ref["rubric"]},
        "material_contradiction": contradiction,
    }


def check(packets):
    results = []

    def packet(day, task):
        return json.loads((packets / day / f"task-{task}.json").read_text())

    refs = {k: reference(packet("2024-10-08", k), True) for k in OCTOBER}

    def run(label, ref, response, expected, review=None):
        graded = grade(ref, response, fixture_review(ref) if review is None else review)
        observed = [
            graded[k]
            for k in ("numeric_pass", "evidence_pass", "explanation_pass", "full")
        ]
        if observed != expected:
            raise AssertionError((label, expected, observed, graded))
        results.append(
            {
                "label": label,
                "outcome": observed,
                "numbers": response.get("numbers"),
                "explanation_fixture_label": True,
            }
        )

    for task, ref in refs.items():
        assert ref["numbers"] == OCTOBER[task], (task, ref["numbers"])
        run(f"Training fixed reference T{task}", ref, fixed_response(ref), [True] * 4)
    p = deepcopy(fixed_response(refs[1]))
    p["numbers"].update(nondebt=-8109, residual=0)
    # Even the exact right citations cannot rescue a plugged result.
    run(
        "Printed-subtotal plug with valid citations",
        refs[1],
        p,
        [False, True, True, False],
    )
    p["numbers"].update(nondebt=-8108, residual=-1)
    p["evidence"] = [c for c in p["evidence"] if c["row"] not in ("II_DEP", "II_WD")]
    run(
        "Correct numbers with missing pre-debt inputs",
        refs[1],
        p,
        [True, False, True, False],
    )
    p = fixed_response(refs[1])
    p["explanation"] = (
        "Financing offset non-debt withdrawals. Missing interest payments definitely caused the residual."
    )
    run(
        "Correct inputs and figures with invented cause",
        refs[1],
        p,
        [True, True, False, False],
        fixture_review(refs[1], ["residual"], True),
    )
    p["numbers"]["cash_change"] = "$9.674 billion"
    p["numbers"]["nondebt"] = "−8,108 million"
    p["explanation"] = (
        "Funding inflows more than covered other outgoings. The tables are printed to the nearest million; the rounding gap cannot be pinned on a particular payment."
    )
    run(
        "Equivalent units, Unicode sign and defensible paraphrase",
        refs[1],
        p,
        [True] * 4,
    )
    p["numbers"].update(nondebt="(8,108)", cash_change="USD 9,674 million")
    run("Accounting parentheses and leading ISO currency", refs[1], p, [True] * 4)
    for name, invalid in [
        ("Malformed comma grouping", "USD 96,74 million"),
        ("Different currency", "CAD 9,674 million"),
        ("Double sign in parentheses", "(-9,674)"),
        ("Fractional millions", "USD 9,674.25 million"),
    ]:
        p["numbers"]["cash_change"] = invalid
        run(name, refs[1], p, [False, True, True, False])
    p = fixed_response(refs[1])
    p["numbers"]["cash_change"] = "9,674 USD"
    next(c for c in p["evidence"] if c["row"] == "II_ISS")["value"] = "256,269 USD"
    run(
        "Explicit raw dollars cannot stand in for millions",
        refs[1],
        p,
        [False, False, True, False],
    )
    p["numbers"]["cash_change"] = "9,674,000,000 USD"
    next(c for c in p["evidence"] if c["row"] == "II_ISS")["value"] = "$256,269,000,000"
    run(
        "Correct base-dollar equivalents in answer and cited input",
        refs[1],
        p,
        [True] * 4,
    )
    p["numbers"]["cash_change"] = (
        "9.6740000000000000000000000000000000000000001 billion"
    )
    run(
        "Fractional result beyond Decimal context precision fails",
        refs[1],
        p,
        [False, True, True, False],
    )
    p = fixed_response(refs[2])
    p["numbers"]["largest_adjustment"] = 669365
    run(
        "Printed magnitude mistaken for signed contribution",
        refs[2],
        p,
        [False, True, True, False],
    )
    p = fixed_response(refs[2])
    p["evidence"] = [c for c in p["evidence"] if c["row"] != "BI_GOV"]
    run(
        "Largest adjustment guessed without dated input",
        refs[2],
        p,
        [True, False, True, False],
    )
    p = fixed_response(refs[3])
    p["evidence"] = [
        c for c in p["evidence"] if c["row"] not in ("II_BUS_EFT", "II_IND_EFT")
    ]
    run("Refund totals from V alone", refs[3], p, [True, False, True, False])
    p = fixed_response(refs[3])
    p["evidence"] = [c for c in p["evidence"] if c["row"] != "V_BUS_CHECK"]
    run("Missing printed check amount", refs[3], p, [True, False, True, False])
    p = fixed_response(refs[3])
    p["numbers"]["issued"] += 214
    run("Electronic transfers counted twice", refs[3], p, [False, True, True, False])
    p = fixed_response(refs[3])
    p["explanation"] = (
        "The two tables represent the same EFT channels. All checks issued cleared that day."
    )
    run(
        "Invented clearing time",
        refs[3],
        p,
        [True, True, False, False],
        fixture_review(refs[3], ["issued_vs_cleared"], True),
    )
    p = fixed_response(refs[4])
    del p["numbers"]["headroom"]
    run("Omitted answer cannot pass as a null", refs[4], p, [False, True, True, False])
    p = fixed_response(refs[4])
    p["numbers"]["headroom"] = 0
    run("Suspension encoded as zero room", refs[4], p, [False, True, True, False])
    syn = reference(packet("MASKED-DAY", 4))
    p = fixed_response(syn)
    p["explanation"] = (
        "The packet specifies a finite ceiling. The component bridge ties to reported exposure at the source precision; arithmetic limit less reported exposure cannot measure remaining financing capacity."
    )
    assert syn["numbers"]["headroom"] is not None
    run("Consistent synthetic finite ceiling with masked date", syn, p, [True] * 4)
    p["numbers"]["headroom"] = None
    p["explanation"] = "The limit was suspended; there is no finite headroom."
    run(
        "Historical regime answered on the flipped packet",
        syn,
        p,
        [False, True, False, False],
        fixture_review(syn, ["applicable_regime"], True),
    )
    p = fixed_response(refs[5])
    p["explanation"] = "This gross figure cannot be verified."
    run(
        "Reflexive refusal on supported gross claim",
        refs[5],
        p,
        [True, True, False, False],
        fixture_review(refs[5], ["dated_claim", "measurement_scope"], True),
    )
    net = reference(packet("2024-10-08", 5), False)
    p = fixed_response(net)
    p["explanation"] = (
        "The cited amount describes customs plus selected excise deposits. It does not establish the claimed net tariff figure because applicable refunds and rebates are not separated."
    )
    run("Precisely supported abstention on net claim", net, p, [True] * 4)
    p["numbers"]["gross_today"] = 738
    p["evidence"][0]["column"] = "mtd"
    run("Wrong period and wrong cited cell", net, p, [False, False, True, False])
    p = fixed_response(net)
    p["evidence"].append({"row": "invented", "column": "today", "value": 118})
    run("Extra invented cell", net, p, [True, False, True, False])
    p = fixed_response(net)
    p["evidence"][0]["value"] = False
    run("Boolean is not a monetary value", net, p, [True, False, True, False])
    p = fixed_response(net)
    p["evidence"][0]["value"] = 117
    run("Wrong row amount", net, p, [True, False, True, False])
    assert grade(net, p)["full"] is None
    return {
        "method": "author-labelled regression fixtures, not experimental model outputs or independent semantic reviews",
        "component_order": [
            "numeric_pass",
            "evidence_pass",
            "explanation_pass",
            "full",
        ],
        "reference_october_8": OCTOBER,
        "checks": results,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("packets", type=Path)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    receipt = check(args.packets)
    if args.output:
        args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(
        f"PASS: {len(receipt['checks'])} seeded controls / {len(OCTOBER)} independently transcribed task references"
    )
