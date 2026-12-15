"""Local scoring fixtures. Product ratings here are scripted test inputs."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from build_study_packet import build
from prepare_household_draws import EXCLUSIONS, FAMILIES
from prepare_study import json_line, sha
from score_study import regrade, score
from score_failure import diagnostic


def rating(exact, substitute, complement, irrelevant):
    return dict(exact=exact, substitute=substitute, complement=complement,
                irrelevant=irrelevant, reason="Scripted control.")


def fixture(size=25):
    cases, requests, responses = [], [], []
    for index in range(size):
        case_id = f"pair-{index:03}"
        views = [
            {"id": case_id + "-1", "a": "before", "b": "after"},
            {"id": case_id + "-2", "a": "after", "b": "before"},
        ]
        before = rating(100, 0, 0, 0)
        after = rating(0, 0, 0, 100) if index < 5 else rating(100, 0, 0, 0)
        for view_index, view in enumerate(views):
            products = {"before": before, "after": after}
            if index == 5 and view_index == 0:
                products["after"] = rating(0, 0, 0, 100)
            context = {"query": f"Synthetic shopping case {index}", **{
                slot: {"title": products_id, "brand": "Fixture", "color": ""}
                for slot, products_id in zip(("a", "b"), ("Catalog A", "Catalog B"))
            }}
            requests.append({"id": view["id"], "input": "Scripted request.\n\n" + json_line(context).decode()})
            answer = {slot: products[view[slot]] for slot in ("a", "b")}
            responses.append({"id": view["id"], "status": "completed", "text": json.dumps(answer)})
        labels = {"before": "E", "after": "I" if index < 4 else "C" if index == 4 else "S"}
        if index == 24:
            labels = {"before": "C", "after": "E"}
        cases.append({
            "case": case_id, "query_id": index + 1, "tie": f"{index:03}", "views": views,
            "labels": labels, "products": {"before": f"old-{index}", "after": f"new-{index}"},
        })
    data = b"".join(map(json_line, requests))
    pilot = b"".join(map(json_line, requests[:20]))
    return {
        "study": "offline-scripted-fixture", "requests_sha256": sha(data), "format_check_sha256": sha(pilot),
        "source_sha256": sha(b"synthetic"), "cases": cases,
        "sample_counts": {"priority_losses": 5, "irrelevant_losses": 4, "major_reverse_flags": 1},
        "controls": {},
    }, data, pilot, responses


def order_independent_response_bytes(responses):
    return b"".join(map(json_line, reversed(responses)))


class ScoreTest(unittest.TestCase):
    def test_frozen_top_twenty_and_narrower_regrade(self):
        manifest, requests, _, responses = fixture()
        result = score(manifest, requests, order_independent_response_bytes(responses), False)
        self.assertEqual(result["coverage"]["pairs_complete"], 25)
        self.assertTrue(result["recommend_second_trial"])
        self.assertEqual(result["priority"]["priority_losses_found"], 5)
        self.assertEqual(result["irrelevant_only"]["priority_losses_found"], 4)
        self.assertEqual(result["view_disagreement_pairs"], 1)
        self.assertEqual(result["rows"][5]["risk_floor"], 0)
        result["manifest_sha256"] = sha(json_line(manifest))
        saved = json_line(result)
        again = regrade(saved, sha(saved), result)
        self.assertEqual(again["frozen_queue_ids"], result["frozen_queue_ids"])
        self.assertEqual(again["frozen_queue_sha256"], result["frozen_queue_sha256"])
        changed = saved.replace(b"pair-000", b"pair-999", 1)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            regrade(changed, sha(saved), result)
        with self.assertRaisesRegex(ValueError, "original queue differs"):
            regrade(changed, sha(changed), result)

    def test_study_reader_keeps_the_queue_when_the_verdict_is_hold(self):
        manifest, requests, _, responses = fixture()
        manifest["cases"][4]["labels"]["after"] = "S"
        manifest_bytes = json_line(manifest)
        response_bytes = order_independent_response_bytes(responses)
        result = score(manifest, requests, response_bytes, False)
        result["manifest_sha256"] = sha(manifest_bytes)
        self.assertFalse(result["recommend_second_trial"])
        packet = json_line(build(manifest_bytes, requests, response_bytes, json_line(result)))
        cli = Path(__file__).resolve().parents[3] / "runtime/search_review.py"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "packet.json"
            path.write_bytes(packet)
            for rule, expected in (("priority", 4), ("irrelevant", 4)):
                checked = subprocess.run([
                    sys.executable, "-IB", str(cli), "study-verify", str(path),
                    "--sha256", sha(packet), "--rule", rule, "--pin", result["frozen_queue_ids"][0],
                ], capture_output=True, check=True)
                value = json.loads(checked.stdout)
                self.assertEqual(value["kind"], "fixture")
                self.assertFalse(value["recommend_second_trial"])
                self.assertEqual(value["urgent_losses"], expected)
                self.assertEqual(value["case_ids"], result["frozen_queue_ids"])
                self.assertEqual(value["pin"]["id"], result["frozen_queue_ids"][0])

    def test_verified_failure_remains_withheld_and_preserves_the_manual_slot(self):
        manifest, requests, _, responses = fixture(200)
        invalid = next(row for row in responses if row["id"] == "pair-117-2")
        text = json.loads(invalid["text"])
        text["b"]["irrelevant"] += 2
        invalid["text"] = json.dumps(text)
        packet, strict = diagnostic(json_line(manifest), requests, order_independent_response_bytes(responses), "pair-117")
        self.assertEqual(strict["status"], "withheld")
        self.assertEqual(strict["coverage"]["pairs_complete"], 199)
        self.assertEqual(packet["malformed_slot_sums"], {"a": 100, "b": 102})
        cli = Path(__file__).resolve().parents[3] / "runtime/search_review.py"
        data = json_line(packet)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "failure.json"
            path.write_bytes(data)
            observed = {}
            for rule in ("priority", "irrelevant"):
                out = subprocess.run([
                    sys.executable, "-IB", str(cli), "study-verify", str(path), "--sha256", sha(data),
                    "--rule", rule, "--case", "pair-117",
                ], capture_output=True, check=True)
                value = json.loads(out.stdout)
                self.assertEqual(value["kind"], "fixture")
                self.assertEqual(value["status"], "withheld")
                self.assertFalse(value["recommend_second_trial"])
                self.assertEqual(value["diagnostic_status"], "verified")
                self.assertEqual(value["case_ids"][0], "pair-117")
                self.assertEqual(value["inspection"]["inspection"], "manual")
                self.assertEqual(value["manual_first"]["inspections"], 1)
                self.assertEqual(value["model_assisted"]["inspections"], 19)
                observed[rule] = value["queue_sha256"]
            self.assertEqual(observed["priority"], observed["irrelevant"])
            path.write_bytes(data.replace(b"totaling 102", b"totaling 100"))
            bad = subprocess.run([
                sys.executable, "-IB", str(cli), "study-verify", str(path), "--sha256", sha(data),
                "--rule", "priority",
            ], capture_output=True, check=False)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(set(json.loads(bad.stdout)), {"status", "error"})

    def test_public_failure_fixture_has_only_two_contexts_and_unchanged_queue(self):
        root = Path(__file__).resolve().parent
        fixture_path = root / "fixtures/study-us-v2.json"
        packet = json.loads(fixture_path.read_bytes())
        digest = "8c5b2bb4a42d6e32c9ba1fad019ba143ca834e582352f39450596a8da7c43b36"
        self.assertEqual(sha(fixture_path.read_bytes()), digest)
        self.assertEqual([row["id"] for row in packet["queue"] if "query" in row], ["pair-117", "pair-148"])
        view = root.parents[2] / "runtime/search_review.py"
        for rule, catches in (("priority", 3), ("irrelevant", 2)):
            result = subprocess.run([
                sys.executable, "-IB", str(view), "study-verify", str(fixture_path),
                "--sha256", digest, "--rule", rule, "--pin", "pair-148",
            ], capture_output=True, check=True)
            value = json.loads(result.stdout)
            self.assertEqual(value["status"], "withheld")
            self.assertFalse(value["recommend_second_trial"])
            self.assertEqual(value["urgent_losses"], catches)
            self.assertEqual(value["queue_sha256"], packet["queue_sha256"])
            self.assertTrue(value["pin"]["has_context"])

    def test_pilot_does_not_grade(self):
        manifest, _, pilot, responses = fixture()
        manifest.pop("sample_counts")
        for case in manifest["cases"]:
            case.pop("labels")
        result = score(manifest, pilot, order_independent_response_bytes(responses[:20]), True)
        self.assertEqual(result["status"], "format_verified")
        self.assertEqual(result["coverage"]["pairs_complete"], 10)
        self.assertNotIn("frozen_queue_ids", result)
        self.assertNotIn("priority", result)

    def test_incomplete_duplicate_refused_and_malformed_withhold(self):
        manifest, requests, _, responses = fixture()
        responses = responses[1:]
        responses[0]["status"] = "refused"
        responses[1]["text"] = '{"a":{}, "b":{}}'
        responses.append(responses[2])
        result = score(manifest, requests, order_independent_response_bytes(responses), False)
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(result["coverage"]["failures_by_status"],
                         {"duplicate": 1, "malformed": 1, "missing": 1, "refused": 1})
        self.assertNotIn("frozen_queue_ids", result)

    def test_excessive_json_depth_is_counted_as_malformed(self):
        manifest, requests, _, responses = fixture()
        responses[0]["text"] = "[" * 20000 + "0" + "]" * 20000
        result = score(manifest, requests, order_independent_response_bytes(responses), False)
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(result["coverage"]["failures_by_status"], {"malformed": 1})
        self.assertNotIn("frozen_queue_ids", result)

    def test_exploratory_domain_excludes_ambiguous_japanese_tokens(self):
        self.assertIsNone(FAMILIES["jp"].search("ノートパソコン"))
        self.assertIsNone(FAMILIES["jp"].search("マグネット式"))
        self.assertIsNotNone(FAMILIES["jp"].search("カフェカーテン"))
        self.assertIsNotNone(FAMILIES["es"].search("colchón tempur"))
        self.assertIsNotNone(EXCLUSIONS.search("munición"))
        self.assertIsNotNone(EXCLUSIONS.search("エアガン"))

    def test_changed_request_fails_before_response_use(self):
        manifest, requests, _, _ = fixture()
        with self.assertRaisesRegex(ValueError, "request bytes differ"):
            score(manifest, requests + b" ", b"", False)


if __name__ == "__main__":
    unittest.main()
