from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import feed
from discover import parse


def example(topic):
    return {
        "topic": topic,
        "articles": [
            {"title": "Storage study", "url": "https://example.org/paper#one"},
            {"title": "Storage study", "url": "https://EXAMPLE.ORG:443/paper#two"},
        ],
    }


class ReadingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {"SIDEWORK_DATA_DIR": temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.db = feed.connect()
        self.addCleanup(self.db.close)

    def test_follow_first_cadence_and_duplicate_state_across_restart(self):
        feed.follow(self.db, "Storage systems", "daily", 1000)
        a = feed.tick(self.db, 1000, example)
        self.assertEqual(a["count"], 1)
        feed.mark(self.db, "https://example.org/paper", "read")
        feed.mark(self.db, "https://example.org/paper", "save")
        self.assertEqual(feed.tick(self.db, 1001, example)["status"], "idle")
        feed.follow(self.db, "Storage systems", "daily", 1002)
        self.assertEqual(feed.tick(self.db, 1002, example)["status"], "idle")
        feed.tick(self.db, 87400, example)
        with closing(feed.connect()) as reopened:
            state = feed.show(reopened)
        self.assertEqual(len(state["articles"]), 1)
        self.assertEqual(len(state["briefs"]), 2)
        self.assertEqual(
            (state["articles"][0]["is_read"], state["articles"][0]["saved"]), (1, 1)
        )
        self.assertEqual(state["topics"][0]["due"], 173800)
        feed.mark(self.db, "https://example.org/paper", "dismiss")
        self.assertEqual(feed.show(self.db)["articles"][0]["dismissed"], 1)

    def test_dismiss_pauses_suggestions_without_forgetting_reader_choices(self):
        url = "https://example.org/paper"

        def check(saved, read, hidden):
            with closing(feed.connect()) as reopened:
                state = feed.show(reopened)
            self.assertEqual(len(state["articles"]), 1)
            article = state["articles"][0]
            self.assertEqual(article["is_read"], read)
            self.assertEqual(article["dismissed"], hidden)
            self.assertEqual("Storage systems" in state["suggested"], saved and not hidden)
            self.assertEqual(article["saved"], saved)

        for saved in (False, True):
            for read in (False, True):
                with (
                    self.subTest(saved=saved, read=read),
                    TemporaryDirectory() as data,
                    patch.dict(os.environ, SIDEWORK_DATA_DIR=data),
                    closing(feed.connect()) as db,
                ):
                    feed.follow(db, "Papers", "daily", 1000)
                    feed.tick(db, 1000, example)
                    if saved:
                        feed.mark(db, url, "save")
                    if read:
                        feed.mark(db, url, "read")
                    for day in (1, 2):
                        feed.mark(db, url, "dismiss")
                        check(saved, read, True)
                        self.assertEqual(feed.tick(db, 1000 + day * 86400, example)["status"], "ready")
                        check(saved, read, True)
                        feed.mark(db, url, "restore")
                        check(saved, read, False)
                    feed.mark(db, url, "dismiss")
                    feed.imported(db, url + "#again\tStorage study")
                    check(True, read, False)

    def test_scheduler_and_follow_cannot_both_charge_for_a_slot(self):
        feed.follow(self.db, "Search", "hourly", 100)

        def tick(_):
            with closing(feed.connect()) as db:
                return feed.tick(db, 100, example)["status"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(tick, range(2)), ["ready", "idle"])

    def test_failed_run_preserves_last_good_and_other_topic_can_finish(self):
        feed.follow(self.db, "Search", "hourly", 100)
        feed.tick(self.db, 100, example, "Search")
        feed.follow(self.db, "ML", "daily", 101)
        feed.tick(
            self.db,
            3700,
            lambda _: (_ for _ in ()).throw(ValueError("Unavailable")),
            "Search",
        )
        self.assertEqual(feed.tick(self.db, 3700, example, "ML")["status"], "ready")
        state = feed.show(self.db)
        self.assertEqual({x["status"] for x in state["briefs"]}, {"ready", "failed"})
        self.assertEqual(len(state["articles"]), 1)

    def test_link_import_and_suggestions_do_not_subscribe(self):
        feed.imported(
            self.db,
            "https://shopify.example/a\tEcommerce operations\nhttps://stripe.example/payments",
        )
        state = feed.show(self.db)
        self.assertIn("Payments", state["suggested"])
        self.assertIn("Ecommerce", state["suggested"])
        self.assertEqual(state["topics"], [])
        self.assertEqual(len(state["articles"]), 2)
        with self.assertRaises(ValueError):
            feed.imported(self.db, "https://example.org/x\nfile:///private")
        self.assertEqual(len(feed.show(self.db)["articles"]), 2)
        with self.assertRaises(ValueError):
            feed.link("https://user:pw@example.com/test")

    def test_only_public_source_links_with_attribution_are_collected(self):
        import json

        text = (
            "Title: Example\nURL: https://example.org/one\nPublished Date: 2026-12-07"
        )
        response = json.dumps({"id": 3, "result": {"content": [{"text": text}]}})
        self.assertEqual(
            parse("data: " + response)[0],
            {
                "url": "https://example.org/one",
                "published": "2026-12-07",
                "title": "Example",
            },
        )


if __name__ == "__main__":
    unittest.main()
