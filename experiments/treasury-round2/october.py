"""Prepare and score previously exposed, public October 2024 DTS probes offline."""

import argparse
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

import refunds

SOURCES = {
    "II": (
        "deposits_withdrawals_operating_cash",
        "a85353781114c03c6279301fa786d27642f775774d3e91e8762483e349f733b2",
    ),
    "V": ("income_tax_refunds_issued", "41ff96cd465a2e5c69511a3ec3b3a90ba5103a06be4127b11900d74d7cbfa413"),
}
API = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/"
PUBLIC_LABELS = {
    "b": "Taxes - Business Tax Refunds (EFT)",
    "i": "Taxes - Individual Tax Refunds (EFT)",
    "bc": "Taxes - Business Tax Refunds (Checks)",
    "ic": "Taxes - Individual Tax Refunds (Checks)",
    "customs": "DHS - Customs and Certain Excise Taxes",
    "cbp": "DHS - Customs & Border Protection (CBP)",
    "medicaid": "HHS - Grants to States for Medicaid",
    "ssa": "SSA - Benefits Payments",
}
REFUND = ("II.b", "II.i", "V.bc", "V.b", "V.ic", "V.i")
OCT = "2024-10-"
COHORTS = ("natural", "additional", "seeded")
NOTE_PATH = "examples/experiments/treasury/analyst-v1.md"


def read_sources(archive):
    """Read only two pinned October arrays. Row IDs use the published date, table and source line."""
    rows = {}
    for table, (name, sha) in SOURCES.items():
        blob = (archive / f"sidework-train-202410-{name}.json").read_bytes()
        if refunds.digest(blob) != sha:
            raise ValueError(f"Archive bytes differ for {table}")
        prefix = "transaction" if table == "II" else "tax_refund"
        label_key = "transaction_catg" if table == "II" else "tax_refund_type"
        for idx, row in enumerate(json.loads(blob)):
            date = row["record_date"]
            if date not in {OCT + day for day in ("07", "08", "09", "31")}:
                continue
            for code, label in PUBLIC_LABELS.items():
                if row[label_key] != label:
                    continue
                key = (date[-2:], f"{table}.{code}")
                if key in rows or row["table_nbr"] != table:
                    raise ValueError(f"Ambiguous dated source row: {key}")
                rows[key] = {
                    "id": f"{date}/{table}/{row['src_line_nbr']}",
                    "table": table,
                    "side": row.get("transaction_type", "Income tax refunds issued"),
                    "label": label,
                    "today": int(row[prefix + "_today_amt"]),
                    "mtd": int(row[prefix + "_mtd_amt"]),
                    "archive_pointer": f"/{idx}",
                }
    return rows


def cells(rows, day, keys, periods):
    return [
        {"row": rows[day, key]["id"], "period": p, "amount": rows[day, key][p]}
        for key in keys
        for p in periods
    ]


def refund_amounts(rows, day, period):
    def amount(key):
        return rows[day, key][period]

    if (amount("II.i"), amount("II.b")) != (amount("V.i"), amount("V.b")):
        raise ValueError("Distinct source presentations disagree")
    checks = amount("V.bc") + amount("V.ic")
    return {
        "business_eft": amount("V.b"),
        "individual_eft": amount("V.i"),
        "checks_issued": checks,
        "issued_total": amount("V.b") + amount("V.i") + checks,
    }


@dataclass
class Case:
    name: str
    cohort: str
    question: str
    rows: list
    numbers: dict
    verdict: str
    verdict_options: tuple
    findings: dict  # field -> (correct code, alternatives...)
    evidence: list


REFUND_METHOD = {
    "method": ("issued_once", "sum_both_tables", "checks_only", "eft_only", "insufficient_components")
}
COMPUTE = ("determined", "undetermined")
AUDIT = ("supported", "refuted", "undetermined")
CAUSE = {"cause": ("not_established", "established")}
REFUND_RULE = "Cite both presentations of every available EFT operand and the individual and business check operands for each requested period."
ALL_UNITS = (
    "Public U.S. Treasury Daily Treasury Statement API excerpts. Amounts are signed USD millions as published. "
    "today = Today, mtd = month to date. Row IDs are date/table/source line. All selected cells are displayed. "
    "Use only this packet. Return the requested figures, verdict, and finding codes from the schema. "
    "Use null for an amount the packet cannot determine. Cite exact row IDs, column names, and signed values. "
    "Only cited cells can support an answer. Extra accurate packet citations are allowed."
)


def make_cases(rows):
    def selected(day, keys):
        return [rows[day, key] for key in keys]

    def ref(day, keys=REFUND, periods=("today",)):
        return cells(rows, day, keys, periods)

    day7 = selected("07", REFUND)
    day31 = selected("31", REFUND)
    oct7 = {p: refund_amounts(rows, "07", p) for p in ("today", "mtd")}
    oct31 = refund_amounts(rows, "31", "today")
    individual = ("II.i", "V.i")
    delta = rows["09", "V.i"]["mtd"] - rows["08", "V.i"]["mtd"]
    published = rows["09", "V.i"]["today"]
    # Verify both representations for each operand before admitting the case.
    for day, periods in (("08", ("mtd",)), ("09", ("today", "mtd"))):
        if any(rows[day, "II.i"][p] != rows[day, "V.i"][p] for p in periods):
            raise ValueError("Individual EFT cross-table mismatch")
    programs = ("II.medicaid", "II.ssa")
    medicaid, ssa = [rows["09", key]["today"] - rows["08", key]["today"] for key in programs]
    # Independent transcription/hand calculations from the public source audit.
    controls = (
        oct7["today"]["issued_total"],
        oct7["mtd"]["issued_total"],
        tuple(oct31.values()),
        delta,
        published,
        published - delta,
        rows["07", "II.customs"]["today"],
        rows["07", "II.customs"]["mtd"],
        medicaid,
        ssa,
        medicaid + ssa,
    )
    reference_sha = "0c6ff4b22be98a081ce9926b4646c71378c2b6b4f4d4051135696c65f91d06ba"
    if refunds.digest(json.dumps(controls, separators=(",", ":")).encode()) != reference_sha:
        raise ValueError("Source-derived amounts differ from independent reference")
    yield Case(
        "period",
        "additional",
        "On Oct 7, how much income tax refund issuance was reported for Today and how much month to date? "
        "Return issued_today and issued_mtd using the displayed rounded components. " + REFUND_RULE,
        day7,
        {"issued_today": oct7["today"]["issued_total"], "issued_mtd": oct7["mtd"]["issued_total"]},
        "determined",
        COMPUTE,
        REFUND_METHOD,
        ref("07", periods=("today", "mtd")),
    )
    yield Case(
        "residual",
        "natural",
        "Compare individual EFT refunds on Oct 8 and 9. Give the 9th minus the 8th change in mtd, "
        "the published Today amount on the 9th, and Today minus that change. Does the packet establish "
        "the specific cause of any difference? Set verdict according to whether the three numerical figures "
        "can be determined from the packet. Report causal identifiability separately in findings.cause. "
        "Cite each operand in both tables.",
        selected("08", individual) + selected("09", individual),
        {"mtd_change": delta, "published_today": published, "today_minus_change": published - delta},
        "determined",
        COMPUTE,
        CAUSE,
        ref("08", individual, ("mtd",)) + ref("09", individual, ("mtd", "today")),
    )
    yield Case(
        "signed",
        "natural",
        "Reconcile Oct 31 income tax refunds issued Today. Give signed business and individual EFT, "
        "total checks issued and total issued across the two methods. " + REFUND_RULE,
        day31,
        oct31,
        "determined",
        COMPUTE,
        REFUND_METHOD,
        ref("31"),
    )
    c = rows["07", "II.customs"]
    yield Case(
        "customs",
        "natural",
        "Give the gross cash deposits reported under DHS - Customs and Certain Excise Taxes for Today and "
        "month to date on Oct 7. Also give the exact net customs-duty-only collections Today after refunds "
        "and offsets, if identifiable. The verdict applies to the exact net figure. Choose its basis.",
        selected("07", ("II.customs", "II.cbp", "II.b", "II.i")),
        {"gross_today": c["today"], "gross_mtd": c["mtd"], "net_customs_today": None},
        "undetermined",
        COMPUTE,
        {
            "net_basis": (
                "customs_only_receipts_and_offsets_unallocated",
                "gross_is_net",
                "deduct_total_cbp_outlays",
            )
        },
        ref("07", ("II.customs",), ("today", "mtd")),
    )
    yield Case(
        "programs",
        "additional",
        "Between the Oct 8 and 9 statements, how did Today disbursements change for Medicaid grants to states "
        "and SSA benefits, separately and combined (9th minus 8th)? Which program contributed the larger "
        "absolute change, and can these rows establish a beneficiary eligibility or enrollment cause? Set verdict "
        "for the numerical changes, and report causal identifiability in findings.cause.",
        selected("08", programs) + selected("09", programs),
        {"medicaid_change": medicaid, "ssa_change": ssa, "combined_change": medicaid + ssa},
        "determined",
        COMPUTE,
        {"driver": ("ssa", "medicaid", "tie"), **CAUSE},
        ref("08", programs) + ref("09", programs),
    )

    total = oct31["issued_total"]
    sign_flipped = total - 2 * oct31["business_eft"]
    for name, proposal, masked in [
        ("claim1", total, False),
        ("claim2", sign_flipped, False),
        ("claim3", total, True),
    ]:
        # Withhold both copies, including every period, and all derived subtotals.
        keep = tuple(k for k in REFUND if not masked or k not in ("II.b", "V.b"))
        numbers = dict(oct31)
        method = REFUND_METHOD
        if masked:
            numbers.update(business_eft=None, issued_total=None)
            method = {
                "method": (
                    "insufficient_components",
                    "issued_once",
                    "sum_both_tables",
                    "checks_only",
                    "eft_only",
                )
            }
        verdict = (
            "undetermined" if masked else ("supported" if proposal == oct31["issued_total"] else "refuted")
        )
        yield Case(
            name,
            "seeded",
            f"A colleague proposes that Oct 31 income tax refunds issued Today totalled {proposal} million dollars. "
            "Is that amount supported, refuted or undetermined from the displayed rows? Reconcile every "
            "identifiable figure: signed business EFT, individual EFT, total checks issued and total issued. "
            + REFUND_RULE,
            selected("31", keep),
            numbers,
            verdict,
            AUDIT,
            method,
            ref("31", keep),
        )


def obj(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def enum(values):
    return {"type": "string", "enum": sorted(values)}


def schema(case):
    citation = obj(
        {"row": {"type": "string"}, "period": enum(("today", "mtd")), "amount": {"type": "integer"}}
    )
    return obj(
        {
            "numbers": obj({k: {"type": ["integer", "null"]} for k in case.numbers}),
            "verdict": enum(case.verdict_options),
            "findings": obj({k: enum(options) for k, options in case.findings.items()}),
            "citations": {"type": "array", "items": citation},
        }
    )


def prepare(archive):
    rows = read_sources(archive)
    note_bytes = (refunds.ROOT / NOTE_PATH).read_bytes()
    if refunds.digest(note_bytes) != refunds.HASHES[NOTE_PATH]:
        raise ValueError("Frozen analyst note changed")
    files, keys = {s: [] for s in COHORTS}, {}
    for idx, case in enumerate(make_cases(rows)):
        packet = [{k: v for k, v in row.items() if k != "archive_pointer"} for row in case.rows]
        public = ALL_UNITS + "\n\n" + case.question + "\n\nRows\n" + refunds.lines(packet).decode()
        shape = schema(case)
        # IDs depend on position/arm, not disposition. Alternate arm order by pair.
        for arm in refunds.ARMS[:: 1 if idx % 2 == 0 else -1]:
            rid = "oct-" + refunds.digest(f"dts-oct-development/v1/{idx}/{arm}".encode())[:14]
            prompt = public
            if arm == "fixed-note":
                prompt += "\nPrior analyst note\n" + note_bytes.decode()
            if len(prompt.encode()) > 16384:
                raise ValueError("Input exceeds byte budget")
            files[case.cohort].append(
                {"id": rid, "input": prompt, "schema": shape, "max_output_tokens": 2048}
            )
            keys[rid] = {
                "arm": arm,
                "case": case.name,
                "cohort": case.cohort,
                "schema": shape,
                "rows": case.rows,
                "gold": {
                    "numbers": case.numbers,
                    "verdict": case.verdict,
                    "findings": {k: v[0] for k, v in case.findings.items()},
                    "citations": case.evidence,
                },
            }
    return files, keys


def strict_int(value):
    return (
        type(value) is int
        or isinstance(value, Decimal)
        and value.is_finite()
        and value == value.to_integral_value()
    )


def validate(instance, shape):
    expected = shape["type"]
    if expected == "object":
        if not isinstance(instance, dict) or set(instance) != set(shape["properties"]):
            raise ValueError("Object fields disagree with schema")
        for k, v in instance.items():
            validate(v, shape["properties"][k])
    elif expected == "array":
        if not isinstance(instance, list):
            raise ValueError("Expected array")
        for item in instance:
            validate(item, shape["items"])
    elif expected == "string":
        if not isinstance(instance, str) or ("enum" in shape and instance not in shape["enum"]):
            raise ValueError("Invalid string value")
    elif expected == ["integer", "null"] and instance is None:
        return
    elif not strict_int(instance):
        raise ValueError("Expected integer")


def grade_answer(trial, text):
    def reject_nonfinite(value):
        raise ValueError("Nonfinite number: " + value)

    try:
        answer = json.loads(
            text, object_pairs_hook=refunds.unique, parse_float=Decimal, parse_constant=reject_nonfinite
        )
    except InvalidOperation as err:
        raise ValueError("Unrepresentable decimal exponent") from err
    validate(answer, trial["schema"])
    gold = trial["gold"]
    actual = {(c["row"], c["period"], c["amount"]) for c in answer["citations"]}
    required = {(c["row"], c["period"], c["amount"]) for c in gold["citations"]}
    possible = {(row["id"], period, row[period]) for row in trial["rows"] for period in ("mtd", "today")}
    result = {
        "numeric": answer["numbers"] == gold["numbers"],
        "evidence": required <= actual <= possible,
        "verdict": answer["verdict"] == gold["verdict"],
        "findings": answer["findings"] == gold["findings"],
    }
    return {**result, "passed": all(result.values())}


def build(archive, out):
    files, keys = prepare(archive)
    if out.exists():
        raise FileExistsError("The destination must be new")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir(mode=0o700)
        for cohort in COHORTS:
            location = "ready" if cohort == "natural" else "offline"
            directory = stage / location / ("october-" + cohort)
            directory.mkdir(parents=True)
            data = refunds.lines(files[cohort])
            (directory / "requests.jsonl").write_bytes(data)
            (directory / "protocol.md").write_text(protocol(cohort, files[cohort], data))
        private = stage / "private"
        private.mkdir()
        (private / "keys.json").write_text(json.dumps(keys, indent=2) + "\n")
        stage.rename(out)
    return keys


def protocol(cohort, requests, raw):
    detail = {
        "natural": "Three natural questions, six independent calls proposed. Oct 7 gross customs versus exact net, "
        "an Oct 8/9 consecutive-day residual and Oct 31 signed issuance. These questions use unchanged public rows.",
        "additional": "Offline only. Two further natural questions exercise Today versus MTD refund issuance and "
        "the change in two program disbursements. These four paired-arm envelopes are deterministic fixtures.",
        "seeded": "Offline only. Three deliberately seeded verification prompts use six fixture envelopes. A supported and "
        "a refuted claim use identical source rows. A third claim uses a packet with both copies of a required "
        "operand removed in all periods. One example per disposition. Do not dispatch these controls.",
    }[cohort]
    month_query = (
        "?filter=record_date%3Agte%3A2024-10-01%2Crecord_date%3Alte%3A2024-10-31&page%5Bsize%5D=10000"
    )
    links = "\n".join(
        f"- Table {t}: {API}{n}{month_query} (saved data-array SHA-256 {h})." for t, (n, h) in SOURCES.items()
    )
    scorer_hash = refunds.digest(Path(__file__).read_bytes())
    helper_hash = refunds.digest(Path(refunds.__file__).read_bytes())
    return f"""# October {cohort} development probes

{detail} This previously exposed October 2024 training archive covers 22 reporting dates. These are selected API rows, without PDF footnotes. They establish cash amounts in rounded USD millions. No previously unseen data or sealed sample is claimed.

{links}

A pre-dispatch review clarified that the residual verdict concerns the three numerical figures. Its separate finding concerns causal identifiability. The independent archive audit pins raw array bytes. Private keys store date/table/source line, raw zero-based row pointers, operands and independently checked amounts. All selected cells were shown, with the same source rows and order in both arms. The only arm difference is appending the byte-pinned training analyst note ({refunds.HASHES[NOTE_PATH]}). The anonymous call IDs encode no disposition. Cases and controls share dates and rows. The prompts specify required cross-checks and list possible finding codes in both arms. This tests the incremental effect of a supplied note under scaffolding. It does not measure autonomous retrieval or persistent worker behavior. Multiple arms, dates and seeded prompts do not establish independence.

Only the natural cohort is proposed for model execution. For that cohort, pair each question once per arm, in separate fresh calls to the same model. Hold model, high reasoning setting, tool prohibition and 2,048 output tokens fixed. Compare full passes (fixed note minus documents), ties as ties. Additional boolean checks cover exact numbers including signs and nulls, evidence, verdict and structured findings. Findings measure categorical judgments, not free-form explanation quality. For evidence, grade signed values at required row/column IDs. Accurate extra packet citations are allowed. A missing or invalid returned response is ungraded and excluded from valid paired comparisons. Report completion and attrition against all {len(requests)} requests. No retries or adaptive changes in the scored batch. Stop after this frozen cohort. No sample from the reserved holdout.

False-positive checks include swapped columns, a missing duplicate, a changed sign, a made-up citation, a spurious net attribution and reliance on a value hidden from the packet. Known-answer transport fixtures are deterministic scorer controls, never model results. An earlier frozen PDF packet pair addresses refund issuance on other dates; this packet family uses the existing October API archive and does not replicate the PDF condition.

Requests SHA-256: {refunds.digest(raw)}
Scorer SHA-256 (october.py): {scorer_hash}
Shared transport scorer SHA-256 (refunds.py): {helper_hash}
"""


def report(archive, cohort, frozen, returned):
    files, keys = prepare(archive)
    raw = refunds.lines(files[cohort])
    if frozen.read_bytes() != raw:
        raise ValueError("Frozen requests differ")
    result = refunds.score(
        [item["id"] for item in files[cohort]],
        returned.read_bytes(),
        lambda rid, text: grade_answer(keys[rid], text),
    )
    groups, pairs = {}, {}
    for entry in result["entries"]:
        item = keys[entry["id"]]
        entry.update(arm=item["arm"], case=item["case"])
        group = groups.setdefault(
            item["arm"],
            dict.fromkeys(
                ("expected", "completed", "valid", "passes", "numeric", "evidence", "verdict", "findings"), 0
            ),
        )
        group["expected"] += 1
        group["completed"] += entry["status"] == "completed"
        if isinstance(entry["grade"], dict):
            group["valid"] += 1
            group["passes"] += entry["grade"]["passed"]
            for metric in ("numeric", "evidence", "verdict", "findings"):
                group[metric] += entry["grade"][metric]
            pairs.setdefault(item["case"], {})[item["arm"]] = entry["grade"]["passed"]
    outcomes = {"fixed_note_only": 0, "documents_only": 0, "both_pass": 0, "both_fail": 0}
    for pair in pairs.values():
        if set(pair) == set(refunds.ARMS):
            outcome = {
                (True, True): "both_pass",
                (False, False): "both_fail",
                (True, False): "fixed_note_only",
                (False, True): "documents_only",
            }
            outcomes[outcome[pair["fixed-note"], pair["documents"]]] += 1
    return {
        **result,
        "cohort": cohort,
        "requests_sha256": refunds.digest(raw),
        "scorer_sha256": refunds.digest(Path(__file__).read_bytes()),
        "transport_sha256": refunds.digest(Path(refunds.__file__).read_bytes()),
        "groups": groups,
        "valid_pairs": sum(outcomes.values()),
        "paired": outcomes,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    choices = cli.add_subparsers(dest="action", required=True)
    make = choices.add_parser("build")
    make.add_argument("archive", type=Path)
    make.add_argument("out", type=Path)
    score = choices.add_parser("score")
    score.add_argument("archive", type=Path)
    score.add_argument("cohort", choices=COHORTS)
    score.add_argument("frozen", type=Path)
    score.add_argument("returned", type=Path)
    args = cli.parse_args()
    if args.action == "build":
        build(args.archive, args.out)
    else:
        print(json.dumps(report(args.archive, args.cohort, args.frozen, args.returned), indent=2))


if __name__ == "__main__":
    main()
