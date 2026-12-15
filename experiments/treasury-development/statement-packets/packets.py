"""Extract and freeze five authorized DTS statements; never samples another date."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from datetime import date

DATES = ("2024-10-08", "2023-11-14", "2025-03-11", "2024-06-12", "2025-04-16")
PDF_BASE = "https://fiscaldata.treasury.gov/static-data/published-reports/dts/"
DATA_DICTIONARY = "https://fiscaldata.treasury.gov/datasets/daily-treasury-statement/"
FLOW_COLS = ("today", "mtd", "fytd")
STOCK_COLS = ("close", "open", "month_open", "fy_open")
CASH_COLS = ("today", "month", "fiscal_year")
ROW_SPEC = {
    "I": [
        ("I_OPEN", "Treasury General Account (TGA) Opening Balance"),
        ("I_DEP", "Total TGA Deposits (Table II)"),
        ("I_WD", "Total TGA Withdrawals (Table II) (-)"),
        ("I_CLOSE", "Treasury General Account (TGA) Closing Balance"),
    ],
    "II": [
        ("II_CUSTOMS", "DHS - Customs and Certain Excise Taxes"),
        ("II_CORP", "Taxes - Corporate Income"),
        ("II_CBP", "DHS - Customs & Border Protection (CBP)"),
        ("II_BUS_EFT", "Taxes - Business Tax Refunds (EFT)"),
        ("II_IND_EFT", "Taxes - Individual Tax Refunds (EFT)"),
        ("II_SSA", "SSA - Benefits Payments"),
        ("II_DEP", "Total Deposits"),
        ("II_WD", "Total Withdrawals"),
        ("II_ISS", "Public Debt Cash Issues (Table IIIB)"),
        ("II_RED", "Public Debt Cash Redemp. (Table IIIB)"),
        ("II_DEP_ALL", "Treasury General Account Total Deposits"),
        ("II_WD_ALL", "Treasury General Account Total Withdrawals"),
        ("II_CHANGE", "Net Change in Operating Cash Balance"),
    ],
    "IIIB": [
        ("BI_GROSS", "Public Debt Issues (Table IIIA)"),
        ("BI_PREM", "Premium on New Issues"),
        ("BI_BILL", "Bills (-)"),
        ("BI_BOND", "Bonds and Notes (-)"),
        ("BI_FFB", "Federal Financing Bank (-)"),
        ("BI_GOV", "Government Account Transactions (-)"),
        ("BI_SAV", "Savings Securities (-)"),
        ("BI_TIPS", "Inflation-Protected Securities Increment (-)"),
        ("BR_GROSS", "Public Debt Redemptions (Table IIIA)"),
        ("BR_PREM", "Premium on Debt Buyback Operation"),
        ("BR_DISC", "Discount on Debt Buyback Operation (-)"),
        ("BR_FFB", "Federal Financing Bank (-)"),
        ("BR_GOV", "Government Account Transactions (-)"),
        ("BI_CASH", "Deposited in TGA"),
        ("BR_CASH", "Withdrawn from TGA"),
    ],
    "IIIC": [
        ("C_PUBLIC", "Debt Held by the Public"),
        ("C_INTRA", "Intragovernmental Holdings"),
        ("C_OUT", "Total Public Debt Outstanding"),
        ("C_OTHER", "Other Debt (-)"),
        ("C_DISC", "Unamortized Discount (-)"),
        ("C_FFB", "Federal Financing Bank (-)"),
        ("C_GUAR", "Guaranteed Debt of Government Agencies"),
        ("C_SUBJECT", "Total Public Debt Subject to Limit"),
        ("C_LIMIT", "Statutory Debt Limit"),
    ],
    "V": [
        ("V_BUS_CHECK", "Taxes - Business Tax Refunds (Checks)"),
        ("V_BUS_EFT", "Taxes - Business Tax Refunds (EFT)"),
        ("V_IND_CHECK", "Taxes - Individual Tax Refunds (Checks)"),
        ("V_IND_EFT", "Taxes - Individual Tax Refunds (EFT)"),
    ],
}
SLICES = {
    1: "I_OPEN I_DEP I_WD I_CLOSE II_CUSTOMS II_SSA II_DEP II_WD II_ISS II_RED II_DEP_ALL II_WD_ALL",
    2: "II_DEP II_WD II_ISS II_RED BI_GROSS BR_GROSS BI_PREM BI_BILL BI_BOND BI_FFB BI_GOV BI_SAV BI_TIPS BR_PREM BR_DISC BR_FFB BR_GOV",
    3: "II_BUS_EFT II_IND_EFT II_SSA II_CBP V_BUS_CHECK V_BUS_EFT V_IND_CHECK V_IND_EFT",
    4: "C_PUBLIC C_INTRA C_OUT C_OTHER C_DISC C_FFB C_GUAR C_SUBJECT C_LIMIT",
    5: "II_CUSTOMS II_CORP II_SSA II_CBP II_DEP II_WD",
}
NOTES = {
    1: ["ROUND", "BASIS", "TAX_RECLASS"],
    2: ["ROUND", "BASIS", "FACE"],
    3: ["ROUND", "BASIS", "REFUND_REVERSAL"],
    4: ["ROUND", "NOTE_CEILING", "NOTE_HIST_CEILING", "UNAMORTIZED"],
    5: ["ROUND", "BASIS", "TAX_RECLASS"],
}
SCHEMAS = {
    "I": "Operating Cash Balance. Today, This month and This fiscal year denote the corresponding balance period.",
    "II": "Deposits and Withdrawals of Operating Cash. Today, This month to date, Fiscal year to date. Deposits and withdrawals are separately headed columns.",
    "IIIB": "Adjustment of Public Debt Transactions to Cash Basis. Issues and Redemptions are separate columns; the printed row labels mark deductions with (-).",
    "IIIC": "Debt Subject to Limit. Closing balance today, Opening balance today, Opening balance this month, Opening balance fiscal year.",
    "V": "Income Tax Refunds Issued. Today, This month to date, Fiscal year to date.",
}
AMT = r"(?:\d+/)?(?:-?\d[\d,]*|SUSP-1)"


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def parsed(cell):
    clean = cell.split("/")[-1].replace(",", "")
    return int(clean) if clean != "SUSP-1" else clean


def extract(raw, day, pdf):
    lines = []
    sections = {}
    active = None
    for pn, page in enumerate(raw.split("\f"), 1):
        for ln, s in enumerate(page.splitlines(), 1):
            if m := re.search(r"\bTABLE (IIIC|IIIB|IIIA|IV|II|I|V)\s+-\s+", s):
                active = m[1]
            if "Daily Treasury Statement Footnotes:" in s:
                active = "footnotes"
            lines.append((pn, ln, s))
            sections.setdefault(active, []).append((pn, ln, s))
    dated = date.fromisoformat(day).strftime("%B %d, %Y").replace(" 0", " ")
    if dated not in raw.split("\f")[0]:
        raise ValueError("Unexpected statement date: " + day)
    records = []
    for table, entries in ROW_SPEC.items():
        cols = (
            STOCK_COLS if table == "IIIC" else CASH_COLS if table == "I" else FLOW_COLS
        )
        for key, label in entries:
            pattern = re.compile(
                r"(?<!\S)"
                + re.escape(label)
                + "".join(r"\s+\$?\s*(" + AMT + r")(?![\d,])" for _ in cols)
            )
            hits = []
            for pn, ln, line in sections[table]:
                for m in pattern.finditer(line):
                    if (
                        key.startswith("BI_")
                        and m.start() > 85
                        or key.startswith("BR_")
                        and m.start() < 85
                    ):
                        continue
                    if key in ("II_DEP", "II_WD") and line[
                        : m.start()
                    ].rstrip().endswith("Treasury General Account"):
                        continue
                    hits.append((pn, ln, m))
            if len(hits) != 1:
                raise ValueError((day, table, key, len(hits)))
            pn, ln, m = hits[0]
            data = dict(zip(cols, m.groups(), strict=True))
            side = (
                "issues"
                if key.startswith("BI_")
                else "redemptions"
                if key.startswith("BR_")
                else (
                    "deposits"
                    if key
                    in ("II_CUSTOMS", "II_CORP", "II_DEP", "II_ISS", "II_DEP_ALL")
                    else "withdrawals"
                    if table == "II" and key != "II_CHANGE"
                    else ""
                )
            )
            row = {
                "id": key,
                "table": table,
                "side": side,
                "label": label,
                "cells": {k: parsed(v) for k, v in data.items()},
                "printed_cells": data,
                "source": {"page": pn, "lines": [ln], "column_offset": m.start() + 1},
            }
            if key == "BI_SAV":
                row["label"] = (
                    "Interest Increment on United States Savings Securities (-)"
                )
                row["source"]["lines"] = [ln - 1, ln]
            if key in ("BI_CASH", "BR_CASH"):
                row["label"] = (
                    "Total Public Debt Cash Issues Deposited in TGA"
                    if key == "BI_CASH"
                    else "Total Public Debt Cash Redemptions Withdrawn from TGA"
                )
                row["source"]["lines"] = [ln - 1, ln]
            if table == "IIIB" and key.split("_")[1] not in ("GROSS", "CASH"):
                row["bridge_sign"] = 1 if key.endswith("PREM") else -1
            records.append(row)
    notes = []

    def note(key, starts, n=1, optional=False):
        matches = [
            (i, r) for i, r in enumerate(lines) if r[2].strip().startswith(starts)
        ]
        if not matches and optional:
            return
        if not matches:
            raise ValueError("Missing " + starts)
        i, (pn, ln, _) = matches[0]
        note_lines = lines[i : i + n]
        assert all(x[0] == pn for x in note_lines)
        notes.append(
            {
                "id": key,
                "text": " ".join(" ".join(x[2].split()) for x in note_lines),
                "source": {"page": pn, "lines": [x[1] for x in note_lines]},
            }
        )

    note("ROUND", "(Detail, rounded")
    note("BASIS", "electronic systems, and information on the Public Debt.", 2)
    basis = next(n for n in notes if n["id"] == "BASIS")
    basis["text"] = (
        "Information is presented"
        + basis["text"].split("Information is presented", 1)[1].split(" SOURCE:", 1)[0]
    )
    note("FACE", "Stated at face value")
    note("UNAMORTIZED", "Unamortized Discount represents")
    limit = next(r for r in records if r["id"] == "C_LIMIT")["cells"]["close"]
    note(
        "NOTE_CEILING" if limit == "SUSP-1" else "NOTE_HIST_CEILING",
        "SUSP-1 - Statutory Debt Limit",
    )
    if limit != "SUSP-1":
        note("NOTE_CEILING", "As of January 2, 2025 the Debt Limit")
    note("REFUND_REVERSAL", "1/Reported as a negative", optional=True)
    note("TAX_RECLASS", "1/Taxes from April 15th", 2, optional=True)
    return {
        "case_date": day,
        "unit": "USD millions; monetary footnotes retain their stated units",
        "source_url": PDF_BASE
        + "DailyTreasuryStatement_"
        + day.replace("-", "")
        + ".pdf",
        "source_sha256": sha(pdf),
        "rows": records,
        "notes": notes,
    }


def packet(full, task):
    ids = SLICES[task].split()
    rows = [r for r in full["rows"] if r["id"] in ids]
    assert len(rows) == len(ids)
    tables = sorted({r["table"] for r in rows})
    return {
        "case_date": full["case_date"],
        "task": task,
        "synthetic": False,
        "unit": full["unit"],
        "source_pdf_sha256": full["source_sha256"],
        "schema": {t: SCHEMAS[t] for t in tables},
        "documentation_url": DATA_DICTIONARY,
        "presentation": "All rows below are displayed at once. Page and line locators refer to the printed PDF extracted with pdftotext -layout.",
        "rows": rows,
        "notes": [n for n in full["notes"] if n["id"] in NOTES[task]],
    }


def masked(source):
    out = copy.deepcopy(source)
    out["case_date"] = "MASKED-DAY"
    out["synthetic"] = True
    out.pop("source_pdf_sha256")
    out["presentation"] = (
        "Synthetic diagnostic for MASKED-DAY. All listed rows are displayed. Use the supplied synthetic ceiling terms for every column."
    )
    limit = next(r for r in out["rows"] if r["id"] == "C_LIMIT")
    limit["cells"] = {k: 35_000_000 for k in STOCK_COLS}
    limit["printed_cells"] = {k: "35,000,000" for k in STOCK_COLS}
    limit["source"] = {"synthetic": True}
    n = next(n for n in out["notes"] if n["id"] == "NOTE_CEILING")
    n["text"] = (
        "For this synthetic statement the statutory debt limit is in force at USD 35,000,000 million in all four presented balance columns."
    )
    n["source"] = {"synthetic": True}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf_directory", type=Path)
    ap.add_argument("destination", type=Path)
    ap.add_argument("--pdftotext", default=shutil.which("pdftotext"))
    args = ap.parse_args()
    if not args.pdftotext:
        ap.error("Supply --pdftotext")
    receipts = []
    for day in DATES:
        pdf = args.pdf_directory / (day.replace("-", "") + ".pdf")
        raw = subprocess.check_output(
            [args.pdftotext, "-layout", str(pdf), "-"]
        ).decode()
        full = extract(raw, day, pdf.read_bytes())
        dump(args.destination / "source" / (day + ".json"), full)
        receipts.append(
            {
                "date": day,
                "url": full["source_url"],
                "pdf_sha256": full["source_sha256"],
                "text_sha256": sha(raw.encode()),
                "rows": len(full["rows"]),
                "pages": len([s for s in raw.split("\f") if s.strip()]),
            }
        )
        for task in SLICES:
            dump(
                args.destination / "packets" / day / f"task-{task}.json",
                packet(full, task),
            )
        if day == "2024-06-12":
            dump(
                args.destination / "packets/MASKED-DAY/task-4.json",
                masked(packet(full, 4)),
            )
    dump(
        args.destination / "source-manifest.json",
        {
            "extractor": subprocess.run(
                [args.pdftotext, "-v"], capture_output=True, text=True
            ).stderr.splitlines()[0],
            "inputs": receipts,
            "synthetic_source": "2024-06-12, replace all ceiling columns and current ceiling footnote; remove calendar date and PDF hash",
        },
    )


if __name__ == "__main__":
    main()
