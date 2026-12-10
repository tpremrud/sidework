"""Check the October training rows. No future trial values are scored by this script."""

import csv
import sys
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(sys.argv[1])


def read(name):
    with (ROOT / name).open() as handle:
        return json.load(handle)["data"]


def oct_rows(names):
    return [
        row
        for name in names
        for row in read(name)
        if row["record_date"][:7] == "2024-10"
    ]


cash = oct_rows(["treasury-cash.json"])
flow = oct_rows(["treasury-flow.json", "treasury-flow2.json"])
debt = oct_rows(["treasury-debt.json"])
assert len({(r["record_date"], r["src_line_nbr"]) for r in flow}) == len(flow)
assert len({(r["record_date"], r["account_type"]) for r in cash}) == len(cash)
assert len({(r["record_date"], r["src_line_nbr"]) for r in debt}) == len(debt)
result = []
for d in sorted({r["record_date"] for r in cash}):
    statement = {
        r["account_type"]: int(r["open_today_bal"])
        for r in cash
        if r["record_date"] == d
    }
    daily = [r for r in flow if r["record_date"] == d]
    totals = {
        r["transaction_type"]: int(r["transaction_today_amt"])
        for r in daily
        if r["account_type"]
        in (
            "Treasury General Account Total Deposits",
            "Treasury General Account Total Withdrawals",
        )
    }
    assert totals["Deposits"] == statement["Total TGA Deposits (Table II)"]
    assert totals["Withdrawals"] == statement["Total TGA Withdrawals (Table II) (-)"]
    opening = statement["Treasury General Account (TGA) Opening Balance"]
    closing = statement["Treasury General Account (TGA) Closing Balance"]
    estimate = opening + totals["Deposits"] - totals["Withdrawals"]
    debt_cash = {
        r["transaction_type"]: int(r["transaction_today_amt"])
        for r in daily
        if r["transaction_catg"]
        in (
            "Public Debt Cash Issues (Table IIIB)",
            "Public Debt Cash Redemp. (Table IIIB)",
        )
    }
    bridge = Counter()
    for r in debt:
        if r["record_date"] == d:
            sign = -1 if "(-)" in r["adj_type"] else 1
            bridge[r["transaction_type"]] += sign * int(r["adj_today_amt"])
    adjusted = (
        totals["Deposits"]
        - totals["Withdrawals"]
        - debt_cash["Deposits"]
        + debt_cash["Withdrawals"]
    )
    bridge_adjusted = (
        totals["Deposits"]
        - totals["Withdrawals"]
        - bridge["Issues"]
        + bridge["Redemptions"]
    )
    result.append(
        dict(
            date=d,
            opening=opening,
            reported_close=closing,
            reconstructed_close=estimate,
            closing_error=estimate - closing,
            issued=debt_cash["Deposits"],
            redeemed=debt_cash["Withdrawals"],
            issue_error=bridge["Issues"] - debt_cash["Deposits"],
            redemption_error=bridge["Redemptions"] - debt_cash["Withdrawals"],
            ex_debt=adjusted,
            bridge_ex_debt=bridge_adjusted,
            ex_debt_error=bridge_adjusted - adjusted,
        )
    )
print(
    "Treasury training",
    len(result),
    "days;",
    len(flow),
    "flow rows;",
    len(debt),
    "debt rows",
)
for k in ["closing_error", "issue_error", "redemption_error", "ex_debt_error"]:
    print(k, sorted(Counter(x[k] for x in result).items()))
print("October opening example", result[0])
print(
    "First October net gain despite ex-debt outflow",
    next(
        (x for x in result if x["reported_close"] > x["opening"] and x["ex_debt"] < 0),
        None,
    ),
)


def cents(value):
    return int(Decimal(value) * 100)


with ZipFile(ROOT / "olist.zip") as raw:

    def dicts(name):
        with raw.open("olist_" + name + "_dataset.csv") as fp:
            yield from csv.DictReader(io.TextIOWrapper(fp, encoding="utf-8"))

    # The sample assignment uses only order IDs and a historic year before either amount table is read.
    training = sorted(
        row["order_id"]
        for row in dicts("orders")
        if row["order_purchase_timestamp"].startswith("2017-")
        and row["order_status"] == "delivered"
    )[:100]
    ids = set(training)
    item_rows = defaultdict(list)
    pay_rows = defaultdict(list)
    key_item, key_pay = set(), set()
    for r in dicts("order_items"):
        if r["order_id"] in ids:
            key = (r["order_id"], r["order_item_id"])
            assert key not in key_item
            key_item.add(key)
            item_rows[r["order_id"]].append(
                cents(r["price"]) + cents(r["freight_value"])
            )
    for r in dicts("order_payments"):
        if r["order_id"] in ids:
            key = (r["order_id"], r["payment_sequential"])
            assert key not in key_pay
            key_pay.add(key)
            pay_rows[r["order_id"]].append(cents(r["payment_value"]))
    assert set(item_rows) == set(pay_rows) == ids
    diffs = Counter(sum(item_rows[i]) - sum(pay_rows[i]) for i in ids)
    print(
        "Olist training orders, item rows, payment rows, exact/other cents",
        len(ids),
        len(key_item),
        len(key_pay),
        sorted(diffs.items()),
    )
    for criterion in [
        lambda i: len(pay_rows[i]) > 1,
        lambda i: sum(item_rows[i]) != sum(pay_rows[i]),
    ]:
        example = next(i for i in training if criterion(i))
        print("Olist example", example, item_rows[example], pay_rows[example])
