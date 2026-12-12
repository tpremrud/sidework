"""Prove the product's one-shot controller against an intercepted transport only."""
import json
from pathlib import Path

from test_experiment_live import Offline
from worker import digest, encoded


class Profile(Offline):
    def setUp(self):
        super().setUp()
        self.path = self.folder / "refunds-luna.yaml"
        self.home = self.root / "data/runtime"

    def test_exact_requests_are_inspectable_before_any_confirmation(self):
        plan = self.cli("preview", self.path)
        packets = self.cli("requests", self.path, "--digest", plan["digest"])
        self.assertEqual(len(packets), 2)
        self.assertEqual(plan["model_calls"], 0)
        self.assertFalse(plan["inference"]["enabled"])
        self.assertEqual(plan["inference"]["estimated_cents"], 2)
        self.assertEqual(plan["inference"]["max_openai_usd"], "0.10")
        self.assertFalse(self.home.exists())
        self.assertFalse((self.folder / "results").exists())
        for i, row in enumerate(packets):
            body = row["json"]
            self.assertEqual(row["id"], f"job-{i+1}")
            self.assertEqual(row["url"], "https://api.openai.com/v1/responses")
            self.assertEqual(row["body_sha256"], digest(encoded(body)))
            self.assertEqual(body["model"], "gpt-6-luna")
            self.assertEqual(body["reasoning"], {"effort": "high"})
            self.assertEqual(body["service_tier"], "default")
            self.assertEqual(body["store"], False)
            self.assertEqual(body["tools"], [])
            self.assertEqual(body["max_output_tokens"], 8192)
            schema = body["text"]["format"]
            self.assertEqual((schema["type"], schema["strict"]), ("json_schema", True))
            fields = schema["schema"]
            self.assertEqual(set(fields["required"]), {"numbers", "evidence"})
            numbers, cells = fields["properties"]["numbers"], fields["properties"]["evidence"]["items"]
            self.assertEqual(set(cells["required"]), {"row", "column", "value"})
            self.assertEqual(set(numbers["required"]), {"eft", "checks", "issued"})
            self.assertTrue(all(t["additionalProperties"] is False for t in (fields, cells, numbers)))
            self.assertEqual("Earlier analyst note" in body["input"], bool(i))
            self.assertNotIn("answer key", body["input"])
            self.assertNotIn("2025-04-16", body["input"])
        self.path.write_text(self.path.read_text() + "\n")
        self.cli("requests", self.path, "--digest", plan["digest"], error="Inputs changed")
