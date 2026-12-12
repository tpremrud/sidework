from contextlib import closing
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import feed


ATLAS = "https://example.org/atlas"
STARS = "https://example.org/stars"


def source(*urls):
    def collect(topic):
        return {"topic": topic, "articles": [
            {"title": "Night sky", "url": url} for url in urls
        ]}

    return collect


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        data = TemporaryDirectory()
        self.addCleanup(data.cleanup)
        env = patch.dict(os.environ, {"SIDEWORK_DATA_DIR": data.name})
        env.start()
        self.addCleanup(env.stop)
        self.db = feed.connect()
        self.addCleanup(self.db.close)
        feed.follow(self.db, "Astronomy", "hourly", 100)

    def test_receipt_counts_new_links_only_once_and_survives_reopen(self):
        feed.imported(self.db, ATLAS + "#old\tSaved atlas")
        feed.mark(self.db, ATLAS, "read")
        initial = feed.show(self.db)["articles"][0]
        mixed = source(ATLAS + "#new", STARS + "#map", "https://EXAMPLE.org:443/stars")
        first = feed.tick(self.db, 100, mixed)
        self.assertEqual((first["count"], first["new_count"], first["new_urls"]),
                         (2, 1, [STARS]))
        second = feed.tick(self.db, 3700, mixed)
        self.assertEqual((second["count"], second["new_count"]), (2, 0))
        with closing(feed.connect()) as reader:
            state = feed.show(reader)
        self.assertEqual([b["new_urls"] for b in state["briefs"]], [[], [STARS]])
        articles = {a["url"]: a for a in state["articles"]}
        self.assertEqual(articles[ATLAS], {**initial, "topics": ["astronomy"]})
        self.assertEqual(articles[STARS]["fragment"], "map")
