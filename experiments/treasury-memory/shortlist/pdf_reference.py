"""Reopen published DTS PDFs and extract the pre-debt Table II subtotal controls."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

BASE = "https://fiscaldata.treasury.gov/static-data/published-reports/dts"
NATIVE = (
    Path.home()
    / ".cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/poppler/bin/pdftotext"
)
AMOUNT = r"-?(?:\d{1,3}(?:,\d{3})+|\d+)"
THREE = rf"\s+\$?\s*({AMOUNT})\s+\$?\s*({AMOUNT})\s+\$?\s*({AMOUNT})"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def select_row(lines, left, right):
    paired = re.compile(
        r"^\s*" + re.escape(left) + THREE + r"\s+" + re.escape(right) + THREE + r"\s*$"
    )
    matches = [
        (i, line, m) for i, line in enumerate(lines, 1) if (m := paired.fullmatch(line))
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one three-column {left} / {right} row pair, found {len(matches)}"
        )
    i, line, match = matches[0]
    return {
        "line_on_page": i,
        "text": line,
        "left_today": int(match[1].replace(",", "")),
        "right_today": int(match[4].replace(",", "")),
    }


def parse(day, pdf, extractor):
    buf = pdf.read_bytes()
    if not buf.startswith(b"%PDF-"):
        raise ValueError("Expected PDF bytes")
    raw = subprocess.check_output(
        [extractor, "-layout", "-enc", "UTF-8", str(pdf), "-"]
    )
    pages = raw.decode().split("\f")
    header = day.strftime("%A, %B ") + str(day.day) + day.strftime(", %Y")
    relevant = [
        (n, page)
        for n, page in enumerate(pages, 1)
        if re.search(r"^\s*Total Deposits\s+", page, re.M)
    ]
    if len(relevant) != 1:
        raise ValueError(f"Expected one Table II subtotal page, found {len(relevant)}")
    page_no, section = relevant[0]
    if header not in section or not re.search(
        r"TABLE II\s*[-–].*Deposits and Withdrawals of Operating Cash", section
    ):
        raise ValueError("Date or Table II heading mismatch")
    if "(Detail, rounded in millions, may not add to totals)" not in pages[0]:
        raise ValueError("Unrecognized unit or precision")
    lines = section.splitlines()
    subtotals = select_row(lines, "Total Deposits", "Total Withdrawals")
    debt = select_row(
        lines,
        "Public Debt Cash Issues (Table IIIB)",
        "Public Debt Cash Redemp. (Table IIIB)",
    )
    totals = select_row(
        lines,
        "Treasury General Account Total Deposits",
        "Treasury General Account Total Withdrawals",
    )
    if not subtotals["line_on_page"] < debt["line_on_page"] < totals["line_on_page"]:
        raise ValueError("Unexpected subtotal/financing/total order")
    for side in ("left_today", "right_today"):
        if abs(subtotals[side] + debt[side] - totals[side]) > 1:
            raise ValueError(f"Unexpected reconciliation residual for {side}")
    return {
        "record_date": day.isoformat(),
        "url": f"{BASE}/DailyTreasuryStatement_{day:%Y%m%d}.pdf",
        "sha256": sha(buf),
        "bytes": len(buf),
        "text_sha256": sha(raw),
        "page": page_no,
        "units": "USD millions",
        "deposits": subtotals["left_today"],
        "withdrawals": subtotals["right_today"],
        "signed_non_debt_flow": subtotals["left_today"] - subtotals["right_today"],
        "rows": {"before_debt": subtotals, "debt_cash": debt, "after_debt": totals},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("dates", nargs="+", type=date.fromisoformat)
    p.add_argument("--pdftotext", default=shutil.which("pdftotext") or str(NATIVE))
    p.add_argument("--pdf-dir", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cache = args.pdf_dir or (args.output / "pdf")
    cache.mkdir(parents=True, exist_ok=True)
    version = subprocess.run(
        [args.pdftotext, "-v"], capture_output=True, text=True, check=True
    ).stderr.splitlines()[0]
    for day in args.dates:
        pdf = cache / f"{day}.pdf"
        if not pdf.is_file():
            with TemporaryDirectory(dir=cache) as stage:
                temp = Path(stage) / "source.pdf"
                subprocess.run(
                    [
                        "curl",
                        "--fail",
                        "--silent",
                        "--show-error",
                        "--location",
                        "--retry",
                        "2",
                        "--max-time",
                        "20",
                        f"{BASE}/DailyTreasuryStatement_{day:%Y%m%d}.pdf",
                        "-o",
                        str(temp),
                    ],
                    check=True,
                )
                receipt = parse(day, temp, args.pdftotext)
                temp.replace(pdf)
        else:
            receipt = parse(day, pdf, args.pdftotext)
        receipt["extractor"] = version
        out = args.output / f"{day}.json"
        out.write_text(json.dumps(receipt, indent=2) + "\n")
        print(day, receipt["signed_non_debt_flow"])


if __name__ == "__main__":
    main()
