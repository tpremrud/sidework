"""Check published controls, redactions, and the isolated counterfactual."""

import hashlib
import json
from pathlib import Path
import sys

from packets import DATES


def load(path):
    return json.loads(path.read_bytes())


def check(root):
    manifest = load(root / "source-manifest.json")
    assert {x["date"] for x in manifest["inputs"]} == set(DATES)
    assert len(list((root / "packets").glob("*/*.json"))) == 26
    hashes = {}
    for date in DATES:
        full = load(root / "source" / (date + ".json"))
        rows = {r["id"]: r for r in full["rows"]}
        assert len(rows) == len(full["rows"]) == 45

        def today(key):
            return rows[key]["cells"]["today"]

        assert today("II_ISS") == today("BI_CASH")
        assert today("II_RED") == today("BR_CASH")
        assert today("II_BUS_EFT") == today("V_BUS_EFT")
        assert today("II_IND_EFT") == today("V_IND_EFT")
        for f in sorted((root / "packets" / date).glob("task-*.json")):
            packet = load(f)
            task = packet["task"]
            ids = {r["id"] for r in packet["rows"]}
            assert all(rows[r["id"]] == r for r in packet["rows"])
            assert (
                packet["case_date"] == date
                and packet["source_pdf_sha256"] == full["source_sha256"]
            )
            assert (
                "II_CHANGE" not in ids and "BI_CASH" not in ids and "BR_CASH" not in ids
            )
            if task == 1:
                assert {
                    "I_OPEN",
                    "I_CLOSE",
                    "II_DEP",
                    "II_WD",
                    "II_ISS",
                    "II_RED",
                } <= ids
            if task == 2:
                assert {
                    "BI_GROSS",
                    "BR_GROSS",
                    "BI_GOV",
                    "BR_GOV",
                    "II_ISS",
                    "II_RED",
                } <= ids
            if task == 3:
                assert {
                    "II_BUS_EFT",
                    "II_IND_EFT",
                    "V_BUS_EFT",
                    "V_IND_EFT",
                    "V_BUS_CHECK",
                    "V_IND_CHECK",
                } <= ids
            if task == 4:
                assert {
                    "C_OUT",
                    "C_OTHER",
                    "C_DISC",
                    "C_FFB",
                    "C_GUAR",
                    "C_SUBJECT",
                    "C_LIMIT",
                } <= ids
            if task == 5:
                assert "II_CUSTOMS" in ids
            hashes[str(f.relative_to(root))] = hashlib.sha256(
                f.read_bytes()
            ).hexdigest()
        if date == "2024-10-08":
            delta = today("I_CLOSE") - today("I_OPEN")
            financing = today("II_ISS") - today("II_RED")
            nondebt = today("II_DEP") - today("II_WD")
            assert (
                delta,
                financing,
                nondebt,
                delta - financing - nondebt,
                delta - financing,
            ) == (9674, 17783, -8108, -1, -8109)
            assert (
                today("BI_GOV"),
                today("BR_GOV"),
                today("V_BUS_CHECK") + today("V_IND_CHECK"),
            ) == (669365, 654057, 1653)
            assert rows["II_CUSTOMS"]["cells"] == {
                "today": 118,
                "mtd": 738,
                "fytd": 738,
            }
        if date == "2025-03-11":
            assert (
                rows["V_BUS_EFT"]["printed_cells"]["today"] == "1/-7"
                and today("V_BUS_EFT") == -7
            )
        if date == "2025-04-16":
            assert (
                rows["C_LIMIT"]["cells"]["close"] == 36103996
                and rows["C_LIMIT"]["cells"]["fy_open"] == "SUSP-1"
            )
    synthetic = root / "packets/MASKED-DAY/task-4.json"
    pkt = load(synthetic)
    raw = synthetic.read_text()
    original = load(root / "packets/2024-06-12/task-4.json")
    assert not any(
        s in raw
        for s in ("2024", "2023", "2025", "SUSP-1", "source_pdf_sha256", "June")
    )
    assert pkt["synthetic"] and pkt["case_date"] == "MASKED-DAY"
    for prior, after in zip(original["rows"], pkt["rows"], strict=True):
        if prior["id"] == "C_LIMIT":
            assert set(after["cells"].values()) == {35000000} and set(
                after["printed_cells"].values()
            ) == {"35,000,000"}
        else:
            assert prior == after
    rows = {r["id"]: r["cells"] for r in pkt["rows"]}
    assert rows["C_LIMIT"]["close"] - rows["C_SUBJECT"]["close"] == 435083
    hashes[str(synthetic.relative_to(root))] = hashlib.sha256(
        synthetic.read_bytes()
    ).hexdigest()
    return hashes


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1])), indent=2, sort_keys=True))
