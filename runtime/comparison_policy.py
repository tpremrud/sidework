"""Apply documented checks to verified comparison views with known input bytes."""

import json
import re

from comparison_store import get, require


# Uncompressed cases, references, grader, first implementation. Challengers may vary.
CI = (
    "0ec2e134b9fcf2226ade781e75add7bd41f9169b4925efef5241160edc5cc534",
    "d23c831c982f9c01786ac77e442276ede630faf25818a5aac20e1dcb51dc00f8",
    "e310747fe43d45cb6f9cf7dcfafc9d03e9c24ccc3e2ce92816e252c23bed25dc",
    "177731c3704e689940305a1c05530cf82b2ae16bd7f94c45641d2c2bf4cccc11",
)


SAMPLE = (
    "a433cfe890744fe64f8509e4c685832e12c8b99c75a5fd22eaab70ea6d56bfd9",
    "aaa54e83a3066b259f0dfdb2d0b2c07fbfbc877ad71cad1c979b04fd93a0db4d",
    "9499ee2cd63dfc00e5dce5af779fb1f99c59ba9df6a8c06113eaf6bfc27c4b47",
    "ea2ad13b4569197e3c6ab5e1895be61e674bdadf2da968f7490f20a4b3596fd6",
)
HISTORICAL = (
    "d6415709d9c98c5e9ad8259f27792b3b5a848281d059fefd1087ca72031de177",
    "f1068fc45cd89aa1e32a9d64307e5b47fef38d513ce1aa7f484c21526c8d5d27",
    *SAMPLE[2:],
)


def decision(kind, tests):
    checks = [{"label": label, "ok": ok} for label, ok, _ in tests]
    failure = next((reason for _, ok, reason in tests if not ok), None)
    return dict(
        kind=kind,
        verdict="Hold" if failure else "Pass",
        reason=failure or "All checks passed",
        checks=checks,
    )


def decorate(view, plan):
    """Call only after show has verified the plan, grades and selected job."""
    view["policy"] = dict(kind="manual", verdict="Review", reason="No release policy", checks=[])
    if view["status"] != "complete":
        return
    cfg = plan["config"]
    hashes = plan["hashes"]
    pins = (
        hashes[cfg["cases"]],
        hashes[cfg["references"]],
        hashes[cfg["grader"]],
        hashes[cfg["candidates"][0]["file"]],
    )
    if pins == CI and view["rule"] in ("standard", "no-leaks"):
        job = next(j for j in view["jobs"] if j["id"] == view["selected"])
        metrics = job["metrics"]
        missing, extra = metrics["Missing"], metrics["Extra"]
        view["policy"] = decision(
            "ci",
            [
                ("Full coverage", view["count"] == len(view["rows"]) == 9, "Incomplete coverage"),
                ("No missing paths", missing == 0, f"{missing} missing, {extra} extra"),
                ("No extra paths", extra == 0, f"{extra} extra paths"),
            ],
        )
    elif pins in (SAMPLE, HISTORICAL):
        job = next(j for j in view["jobs"] if j["id"] == view["selected"])
        titles(view["rows"], pins[0], job["output_sha256"])
        view["policy"]["kind"] = "search"
        if pins == HISTORICAL and view["rule"] == "exact":
            view["policy"] = search_decision(view, job)


def search_decision(view, job):
    baseline = view["jobs"][0]["metrics"]
    scores = job["metrics"]
    critical = job["critical"]  # Release losses with Irrelevant first, never parent losses.
    passed = {row["id"] for row in view["rows"] if row["ok"]}
    return decision(
        "search",
        [
            (
                "No critical losses",
                critical == 0,
                f"{critical} critical loss" + ("" if critical == 1 else "es"),
            ),
            ("Full coverage", view["count"] == len(view["rows"]) == 8956, "Incomplete coverage"),
            ("Lights", "q001" in passed, "Lights missed"),
            ("Sewing machine", "q002" in passed, "Sewing machine missed"),
            ("Crochet case", "q006" in passed, "Crochet case missed"),
            ("Exact count holds", scores["Exact"] >= baseline["Exact"], "Fewer Exact results"),
            ("nDCG@10 holds", scores["nDCG@10"] >= baseline["nDCG@10"], "Lower nDCG@10"),
        ],
    )


# Prefer a named dimension that would disappear from a clipped title.
DIMENSION = re.compile(r"\b\w{1,20}:\s*\d+(?:\.\d+)?\s*(?:mm|cm|in|inch|inches|m)\b", re.I)


def excerpt(title):
    if len(title) <= 64:
        return title
    match = next(reversed(list(DIMENSION.finditer(title, 20))), None)
    if match:
        start = match.start()
        return (
            title[:19].rstrip()
            + " … "
            + title[start : start + 41].rstrip()
            + ("…" if start + 41 < len(title) else "")
        )
    return title[:30].rstrip() + " … " + title[-30:].lstrip()


def titles(rows, cases_hash, output_hash):
    output = json.loads(get(output_hash))
    cases = json.loads(get(cases_hash))["cases"]
    by_id = {row["id"]: row for row in rows}
    require(
        len(rows) == len(cases) == len(by_id) and output.keys() == by_id.keys(),
        "Search coverage changed",
    )
    for case in cases:
        key = case["id"]
        first = output[key][0]
        title = next((p["title"] for p in case["products"] if p["product_id"] == first), None)
        require(title is not None, "Unknown ranked product")
        clean = "".join(c if c.isprintable() else " " for c in title)
        full = " ".join(clean.split())
        row = by_id[key]
        row.update(actual_full=full, snippet=excerpt(full))
        row.pop("reference", None)
        if row["ok"]:
            continue
        # An arbitrary example carrying an Exact label can itself be ambiguous.
        # Show what passed on this query, preserving the original label and grade.
        old = row.get("previous") if row.get("previous_ok") else (
            row.get("before") if row.get("before_ok") else None
        )
        if old:
            prior = old.partition(" · ")[0]
            source = next((p["title"] for p in case["products"] if p["product_id"] == prior), None)
            require(source is not None, "Unknown previous product")
            text = " ".join("".join(c if c.isprintable() else " " for c in source).split())
            row.update(reference=prior + " · " + text)
