"""An anonymized two-output fixture checks the adjudication and hash boundaries."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from blind_review import apply, export, load
from grade import reference
from validate_grader import fixed_response


def run(packet):
    ref = reference(packet, True)
    answer = fixed_response(ref)
    records = [
        {
            "id": "case-A",
            "packet": packet,
            "answer": answer,
            "gross_claim": True,
            "technical_failure": False,
        },
        {
            "id": "case-B",
            "packet": packet,
            "answer": None,
            "gross_claim": True,
            "technical_failure": True,
        },
    ]
    with TemporaryDirectory() as scratch:
        folder = Path(scratch) / "blind"
        export(records, folder)
        visible = load(folder / "reader-packet.json")
        private = load(folder / "blind-map.json")
        assert all(
            k not in json.dumps(visible)
            for k in ["case-A", "case-B", "technical_failure"]
        )
        k1, k2 = sorted(private["mapping"], key=lambda k: private["mapping"][k])
        ids = ref["rubric"].keys()
        yes = {
            "predicates": {k: True for k in ids},
            "material_contradiction": False,
            "reason": "Supports each relation.",
        }
        no = {
            "predicates": {k: False for k in ids},
            "material_contradiction": False,
            "reason": "No explanation.",
        }
        first = {k1: yes, k2: no}
        second = {k1: no, k2: no}
        pending = apply(records, folder, first, second)
        assert not pending["resolved"] and pending["scores"][0]["full"] is None
        final = apply(records, folder, first, second, {k1: yes})
        assert (
            final["resolved"]
            and final["scores"][0]["full"] is True
            and final["scores"][1]["full"] is False
        )
        assert (
            final["scores"][1]["technical_failure"]
            and final["scores"][1]["answer_missing"]
        )
        assert final["reader_agreement"] == {
            "whole_output_agreements": 1,
            "whole_output_total": 2,
            "component_decisions": 6,
            "component_agreements": 4,
        }
        errors = []
        for label, fn in [
            ("incomplete ratings", lambda: apply(records, folder, {}, second)),
            (
                "unwarranted adjudication",
                lambda: apply(records, folder, first, second, {k1: yes, k2: yes}),
            ),
            ("changed records", lambda: apply(records[:1], folder, first, second)),
        ]:
            try:
                fn()
            except ValueError:
                errors.append(label)
        assert len(errors) == 3
        return {
            "fixture_outputs": 2,
            "whole_output_agreement": "1/2",
            "component_agreement": "4/6",
            "resolved_full": [True, False],
            "rejections": errors,
            "identity_leaks_in_fixture": False,
        }


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("packet", type=Path)
    args = ap.parse_args()
    print(json.dumps(run(load(args.packet)), indent=2))
