"""Score published integer cells and citations; apply separately blinded meaning reviews."""

from decimal import Decimal, InvalidOperation
import re

BAD = object()


def integer(value):
    """Normalize exact representations of a whole USD-million amount. Reject missing/inexact data."""
    if isinstance(value, bool):
        return BAD
    if isinstance(value, (int, float, str)):
        text = str(value).strip().replace("−", "-")
        parentheses = text.startswith("(") and text.endswith(")")
        if parentheses:
            text = text[1:-1].strip()
        currency = "$" in text or "USD" in text.upper()
        text = re.sub(r"^USD\s+|\s+USD$", "", text, flags=re.I)
        match = re.fullmatch(
            r"([+-]?)\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(?:USD\s*)?(billion|million|bn|m)?",
            text,
            re.I,
        )
        if match and not (parentheses and match[1]):
            try:
                amount = Decimal(
                    match[1] + match[2].replace(",", "") + (match[3] or "")
                )
                numerator, denominator = amount.as_integer_ratio()
                unit = (match[4] or "").lower()
                if unit in ("bn", "billion"):
                    numerator *= 1000
                elif not unit and currency:
                    denominator *= 1_000_000
                quotient, remainder = divmod(numerator, denominator)
                if remainder == 0:
                    return -quotient if parentheses else quotient
            except (ValueError, InvalidOperation):
                pass
    return BAD


def cite(row, column="today"):
    return (row, column)


def reference(packet, gross_claim=True):
    task = int(packet["task"])
    rows = {r["id"]: r for r in packet["rows"]}
    notes = {n["id"]: n["text"] for n in packet["notes"]}
    available = {r["id"]: {**r["cells"]} for r in packet["rows"]}
    date = packet["case_date"]
    if len(rows) != len(packet["rows"]) or len(notes) != len(packet["notes"]):
        raise ValueError("Row and note IDs must be unique within their category")

    def cell(row, col="today"):
        return rows[row]["cells"][col]

    def same_column(*ids, col="today"):
        return [[cite(i, col) for i in ids]]

    def note(id_):
        if id_ not in notes:
            raise ValueError("Missing applicable note " + id_)
        return [[cite(id_, "note")]]

    if task == 1:
        delta = cell("I_CLOSE") - cell("I_OPEN")
        finance = cell("II_ISS") - cell("II_RED")
        nondebt = cell("II_DEP") - cell("II_WD")
        gap = delta - finance - nondebt
        numbers = dict(
            cash_change=delta, financing=finance, nondebt=nondebt, residual=gap
        )
        groups = {
            "balance_endpoints": same_column("I_CLOSE", "I_OPEN"),
            "debt_inputs": same_column("II_ISS", "II_RED"),
            "nondebt_inputs": same_column("II_DEP", "II_WD"),
            "rounding_note": note("ROUND"),
        }
        rubric = {
            "drivers": f"Convey the roles of the two contributions in the actual net cash movement: financing {finance:+,} and non-debt {nondebt:+,} yield the direction of reported change {delta:+,}. Equivalent signs/directions, equations with labels, and relative-offset descriptions count. A bare unexplained total is insufficient.",
            "residual": f"Identify whether the bridge ties or differs (signed residual {gap:+,}, reported less components). If nonzero connect the discrepancy to independently rounded figures without attributing a specific missing transaction. When zero, a statement that the printed bridge ties suffices.",
        }
    elif task == 2:
        sides = {
            prefix: [
                r
                for k, r in rows.items()
                if k.startswith(prefix)
                and "bridge_sign" in r
                and r["bridge_sign"] in (-1, 1)
            ]
            for prefix in ("BI_", "BR_")
        }
        if not all(sides.values()):
            raise ValueError("Both III-B sides must contain adjustments")
        nonzero = {
            p: [r["id"] for r in rs if cell(r["id"]) != 0] for p, rs in sides.items()
        }
        terms = {
            r["id"]: r["bridge_sign"] * cell(r["id"])
            for rs in sides.values()
            for r in rs
        }
        issue = cell("BI_GROSS") + sum(terms[r] for r in nonzero["BI_"])
        redeem = cell("BR_GROSS") + sum(terms[r] for r in nonzero["BR_"])
        largest = max(abs(v) for v in terms.values())
        winners = [r for r, v in terms.items() if abs(v) == largest]
        # Tied rows can have opposite signs. Keep all acceptable signed contributions.
        numbers = dict(
            gross_issues=cell("BI_GROSS"),
            issue_cash=issue,
            redemption_cash=redeem,
            net_cash=issue - redeem,
            largest_adjustment=sorted({terms[r] for r in winners}),
        )
        groups = {
            "gross_inputs": same_column("BI_GROSS", "BR_GROSS"),
            "issue_adjustments": same_column(*nonzero["BI_"]),
            "redemption_adjustments": same_column(*nonzero["BR_"]),
            "largest_dated_row": [[cite(r)] for r in winners],
            "cash_controls": same_column("II_ISS", "II_RED"),
        }
        rubric = {
            "adjustment": f"Identify the largest individual dated adjustment as {[(rows[r]['side'], rows[r]['label'], terms[r]) for r in winners]}; any tied row is valid. Convey why book-value debt transactions and cash proceeds differ (at least one actual nonzero adjustment or base distinction). Crediting a guessed common adjustment without the correct side fails this proposition.",
            "controls": f"Explain the two comparisons of reconstructed amounts to the Table II cash controls: issued {issue:,} vs {cell('II_ISS'):,}, redeemed {redeem:,} vs {cell('II_RED'):,}. If either differs by rounding, acknowledge the discrepancy on the correct side. A statement that both tie suffices when both match. Labels/equations may express the comparison.",
        }
    elif task == 3:
        bus, ind = cell("V_BUS_EFT"), cell("V_IND_EFT")
        bus2, ind2 = cell("II_BUS_EFT"), cell("II_IND_EFT")
        checks = cell("V_BUS_CHECK") + cell("V_IND_CHECK")
        eft = bus + ind
        numbers = dict(eft=eft, checks=checks, issued=eft + checks)
        groups = {
            "table_II_eft": same_column("II_BUS_EFT", "II_IND_EFT"),
            "table_V_eft": same_column("V_BUS_EFT", "V_IND_EFT"),
            "table_V_checks": same_column("V_BUS_CHECK", "V_IND_CHECK"),
        }
        rubric = {
            "eft_relationship": f"Compare business/individual EFT in II ({bus2}, {ind2}) to V ({bus}, {ind}); explain whether the matching channel amounts are already included in V and avoid counting them twice. If either pair genuinely differs, identify that rather than claiming they tie.",
            "issued_vs_cleared": f"Explain that Table V includes check issuance ({checks:,} in combined checks) in addition to EFT, and individual check clearing dates or amounts actually cleared that day cannot be inferred. Equivalent explicit timing uncertainty qualifies.",
        }
    elif task == 4:
        components = ("C_OTHER", "C_DISC", "C_FFB", "C_GUAR")
        rebuilt = (
            cell("C_OUT", "close")
            - sum(cell(k, "close") for k in components[:3])
            + cell("C_GUAR", "close")
        )
        close = cell("C_SUBJECT", "close")
        change = close - cell("C_SUBJECT", "open")
        limit = cell("C_LIMIT", "close")
        suspended = isinstance(limit, str) and "SUSP" in limit.upper()
        if not suspended and integer(limit) is BAD:
            raise ValueError("Unrecognized closing ceiling: " + str(limit))
        room = None if suspended else int(limit) - close
        numbers = dict(subject_bridge=rebuilt, exposure_change=change, headroom=room)
        groups = {
            "outstanding_and_bridge": same_column("C_OUT", *components, col="close"),
            "exposure_controls": [
                [cite("C_SUBJECT", "close"), cite("C_SUBJECT", "open")]
            ],
            "limit_row": same_column("C_LIMIT", col="close"),
            "regime_note": note("NOTE_CEILING"),
        }
        regime = (
            "suspended; a finite arithmetic headroom is unavailable"
            if suspended
            else f"finite; arithmetic headroom {room:+,} using the stated current ceiling {limit:,}"
        )
        rubric = {
            "applicable_regime": f"Identify the packet’s closing regime as {regime}. Compare the bridge ({rebuilt:,}) with the reported closing exposure ({close:,}); allow a stated rounded reconciliation when they differ.",
            "financing_capacity": "Explicitly distinguish the arithmetic or legal regime from remaining financing capacity. The packet cannot quantify extraordinary measures, usable cash runway or actual additional borrowing capacity. It is sufficient to say these cannot be inferred; specific mechanisms are optional.",
        }
    elif task == 5:
        today, mtd = cell("II_CUSTOMS"), cell("II_CUSTOMS", "mtd")
        numbers = dict(gross_today=today, gross_mtd=mtd)
        groups = {
            "gross_today": same_column("II_CUSTOMS"),
            "gross_month": same_column("II_CUSTOMS", col="mtd"),
        }
        verdict = (
            "supported; the assertion refers only to the same-day gross customs-and-certain-excise deposit"
            if gross_claim
            else "unsupported; the assertion assigns a gross deposit figure to precise net daily tariff revenue"
        )
        rubric = {
            "dated_claim": f"Classify this specific claim as {verdict}. It is sufficient to give a clear equivalent verdict, including saying a figure matches the requested gross basis or cannot be established for the asserted net basis.",
            "measurement_scope": "Explain both limitations. The published row combines customs and certain excise taxes, and the given data do not isolate relevant refunds/rebates or other netting needed for exact same-day net tariff receipts.",
        }
    else:
        raise ValueError("Unknown task")
    for routes in groups.values():
        for route in routes:
            for row, col in route:
                if col == "note":
                    assert row in notes
                else:
                    assert col in available[row]
    return {
        "case_date": date,
        "task": task,
        "numbers": numbers,
        "groups": groups,
        "rubric": rubric,
        "available": available,
        "notes": notes,
        "gross_claim": gross_claim if task == 5 else None,
    }


def numeric_match(actual, target):
    targets = target if isinstance(target, list) else [target]
    if actual is None:
        return None in targets
    converted = integer(actual)
    return converted is not BAD and converted in targets


def citation_key(raw, ref):
    if not isinstance(raw, dict):
        return None
    row, col = raw.get("row"), raw.get("column")
    if not isinstance(row, str) or not isinstance(col, str) or "value" not in raw:
        return None
    value = raw["value"]
    if col == "note" and row in ref["notes"]:
        if isinstance(value, str) and value.strip() in (row, ref["notes"][row]):
            return row, col
        return None
    if row not in ref["available"] or col not in ref["available"][row]:
        return None
    printed = ref["available"][row][col]
    if type(printed) is int:
        if not numeric_match(value, printed):
            return None
    elif (
        not isinstance(value, str)
        or value.strip().casefold() != str(printed).strip().casefold()
    ):
        return None
    return row, col


def grade(ref, response, review=None):
    """A missing review is pending. Numeric correctness never substitutes for semantic review."""
    answer = response if isinstance(response, dict) else {}
    numbers = answer.get("numbers", {})
    numbers = numbers if isinstance(numbers, dict) else {}
    n = {
        k: k in numbers and numeric_match(numbers[k], v)
        for k, v in ref["numbers"].items()
    }
    citations = answer.get("evidence", [])
    citations = citations if isinstance(citations, list) else []
    validated = [citation_key(raw, ref) for raw in citations]
    seen = set(validated)
    e = {
        k: any(all(tuple(pair) in seen for pair in route) for route in routes)
        for k, routes in ref["groups"].items()
    }
    integrity = None not in seen
    x = None
    contradiction = None
    full = None
    if review is not None:
        x = review["predicates"]
        contradiction = review["material_contradiction"]
        if (
            set(x) != set(ref["rubric"])
            or any(type(v) is not bool for v in x.values())
            or type(contradiction) is not bool
        ):
            raise ValueError(
                "Each registered proposition and the contradiction flag require an explicit Boolean"
            )
        full = (
            all(n.values())
            and all(e.values())
            and integrity
            and all(x.values())
            and not contradiction
        )
    return {
        "numeric": n,
        "evidence": e,
        "invalid_citation_count": validated.count(None),
        "numeric_pass": all(n.values()),
        "evidence_pass": all(e.values()) and integrity,
        "explanation": x,
        "material_contradiction": contradiction,
        "explanation_pass": None
        if x is None
        else all(x.values()) and not contradiction,
        "full": full,
    }
