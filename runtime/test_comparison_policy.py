"""Check public fixtures and synthetic historical decisions in an isolated store."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comparison_policy as policy
import comparison_runner as runner
import comparison_store as store


HERE = Path(__file__).resolve().parent


class PolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, SIDEWORK_DATA_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def fixture(self, kind, candidate, rule):
        root = HERE.parent / "examples" / "compare" / kind
        plan = runner.load_recipe(root / "comparison.json")
        files = plan["files"]
        cases = files["cases.json"]
        store.put(cases)
        output = runner.execute((root / (candidate + ".py")).read_bytes(), cases)
        result = runner.grade(files["grade.py"], cases, files["labels.json"], output, rule)
        job = dict(id=candidate, metrics=result["metrics"], output_sha256=store.put(output))
        view = dict(
            status="complete",
            selected=candidate,
            jobs=[dict(id="base"), job],
            rows=result["rows"],
            rule=rule,
            count=len(result["rows"]),
        )
        return view, plan

    def test_ci_counts_both_directions_and_binds_content(self):
        for candidate, rule, verdict in (
            ("swapped", "standard", "Hold"),
            ("revised", "standard", "Pass"),
            ("revised", "no-leaks", "Hold"),
        ):
            view, plan = self.fixture("ci", candidate, rule)
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["verdict"], verdict)
            self.assertEqual(view["policy"]["kind"], "ci")
            plan["hashes"]["labels.json"] = "0" * 64
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["verdict"], "Review")
            self.assertEqual(view["policy"]["kind"], "manual")

    def test_sample_has_titles_but_no_release_policy(self):
        view, plan = self.fixture("search", "a", "exact")
        policy.decorate(view, plan)
        self.assertEqual(view["policy"]["kind"], "search")
        self.assertEqual(view["policy"]["verdict"], "Review")
        first = view["rows"][0]
        self.assertIn("Pink LED string lights", first["actual_full"])
        self.assertIn("Pink LED string lights", first["snippet"])
        # Only the ID from the verified prior score identifies the old product.
        first.update(ok=False, before_ok=True, before="p11 · stale preview")
        policy.decorate(view, plan)
        self.assertIn("Pink LED string lights", first["reference"])
        self.assertNotIn("stale preview", first["reference"])
        view["jobs"][1]["output_sha256"] = "f" * 64
        with self.assertRaises(ValueError):
            policy.decorate(view, plan)
        for file in ("cases.json", "labels.json", "grade.py", "current.py"):
            with patch.dict(plan["hashes"], {file: "0" * 64}):
                policy.decorate(view, plan)
                self.assertEqual(view["policy"]["kind"], "manual")

    def test_synthetic_population_selected_job_and_rule(self):
        view, plan = self.fixture("search", "a", "exact")
        title = "Glass " * 20 + "Hole: 5mm, " + "craft " * 15
        ids = [f"q{i:03d}" for i in range(1, 8957)]
        cases = [dict(id=k, products=[dict(product_id="p", title=title)]) for k in ids]
        cases_hash = store.put(store.encode(dict(cases=cases)))
        plan["hashes"]["cases.json"] = cases_hash
        job = view["jobs"][1]
        job.update(
            output_sha256=store.put(store.encode({k: ["p"] for k in ids})),
            critical=36,
            metrics={"Exact": 5738, "nDCG@10": 0.702837},
        )
        view["jobs"][0]["metrics"] = {"Exact": 5681, "nDCG@10": 0.698633}
        view.update(count=len(ids), rows=[dict(id=k, ok=True) for k in ids])
        with patch.object(policy, "HISTORICAL", (cases_hash, *policy.SAMPLE[1:])):
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["reason"], "36 critical losses")
            self.assertEqual(view["policy"]["verdict"], "Hold")
            self.assertIn("Hole: 5mm", view["rows"][0]["snippet"])
            self.assertIn("…", view["rows"][0]["snippet"])
            job["critical"] = 0
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["verdict"], "Pass")
            for metric in ("Exact", "nDCG@10"):
                with patch.dict(job["metrics"], {metric: 0}):
                    policy.decorate(view, plan)
                    self.assertEqual(view["policy"]["verdict"], "Hold")
            view["rows"][5]["ok"] = False
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["verdict"], "Hold")
            view["rule"] = "acceptable"
            policy.decorate(view, plan)
            self.assertEqual(view["policy"]["verdict"], "Review")


if __name__ == "__main__":
    unittest.main()
