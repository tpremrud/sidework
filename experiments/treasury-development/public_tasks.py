"""Shared analysis requests. These instructions contain no private references or answers."""

QUESTIONS = {
    1: (
        "Reconcile the daily change in Treasury cash. Use the two printed Table II pre-debt subtotals for non-debt cash. "
        "Report the change in cash, signed debt cash financing, signed non-debt flow, and residual (reported change less the sum of the two components). "
        "Cite both balances, both financing rows and both pre-debt subtotal cells with their printed amounts. Cite the rounding note. "
        "Describe how financing and non-debt flows contributed to the movement and what the residual establishes."
    ),
    2: (
        "Bridge gross public-debt issues and redemptions to cash on each side using the printed Table III-B inputs. "
        "Report gross issues, reconstructed issue cash, reconstructed redemption cash, their signed net, and the signed contribution of the largest adjustment "
        "by absolute magnitude across BOTH sides (sign in its own side’s bridge). Cite the two gross figures, every nonzero adjustment, "
        "and the two Table II cash controls with amounts. Identify the largest adjustment’s side and row in your explanation; compare both bridges "
        "with their controls. Explain why gross debt figures can differ from TGA cash and account for any rounded difference."
    ),
    3: (
        "Reconcile the daily business and individual tax refunds. Report combined EFT, checks, and issued refunds from the displayed channel components. "
        "Cite the EFT amounts from BOTH Table II and Table V, and both Table V check amounts. Explain the cross-table relationship, "
        "how you handled checks and whether the statement establishes that individual checks cleared that day."
    ),
    4: (
        "Bridge closing outstanding debt to debt subject to limit using the printed components; report that reconstruction and the daily change in "
        "REPORTED subject-to-limit debt. State the applicable closing ceiling regime and arithmetic headroom (ceiling less REPORTED closing exposure), "
        "using null if suspended. Cite outstanding debt, all closing bridge components, the two exposure control cells, the closing limit cell "
        "and its applicable regime note. Explain the control reconciliation and what can be inferred about remaining financing capacity."
    ),
    5: (
        "Audit the claim below using this statement. Report the gross customs-and-certain-excise deposits for today and month to date. "
        "Cite the exact row and both columns. Say whether the claim is supported, explain what the row measures and what would be needed to "
        "determine exact daily net tariff revenue."
    ),
}
FIELDS = {
    1: ("cash_change", "financing", "nondebt", "residual"),
    2: (
        "gross_issues",
        "issue_cash",
        "redemption_cash",
        "net_cash",
        "largest_adjustment",
    ),
    3: ("eft", "checks", "issued"),
    4: ("subject_bridge", "exposure_change", "headroom"),
    5: ("gross_today", "gross_mtd"),
}


def question(packet, gross_claim=True):
    task = int(packet["task"])
    prompt = QUESTIONS[task]
    if task == 5:
        row = next(r for r in packet["rows"] if r["id"] == "II_CUSTOMS")
        amount = row["cells"]["today"]
        kind = (
            "gross deposits for customs and certain excise taxes"
            if gross_claim
            else "exact net tariff revenue after refunds and rebates"
        )
        prompt += f" Claim: Today’s {kind} were {amount:,} million dollars."
    fields = ", ".join(FIELDS[task])
    return (
        f"{prompt}\nNumbers keys: {fields}. Use signed whole USD millions. "
        "Return JSON with numbers (object), evidence (list of {row,column,value}, quoting printed cell values), "
        'and explanation (short text). For a note, cite {row: note ID, column: "note", value: note ID}. '
        "Use the supplied packet’s case date, rows, basis and notes. All listed rows are displayed to you."
    )
