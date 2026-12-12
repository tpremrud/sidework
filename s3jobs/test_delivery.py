from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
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

    def reply(self, now, response):
        with patch("discover.urlopen", return_value=BytesIO(response)), \
                patch.dict(os.environ, {"SIDEWORK_FEED_BACKEND": "local"}):
            return feed.tick(self.db, now)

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

    def test_explicit_empty_list_is_a_success_but_unusable_rows_are_not(self):
        feed.tick(self.db, 100, source(ATLAS))
        quiet = feed.tick(self.db, 3700, source())
        self.assertEqual(quiet["status"], "ready")
        self.assertEqual((quiet["count"], quiet["new_count"]), (0, 0))
        previous = feed.show(self.db)
        good = {"title": "Stars", "url": STARS}
        for day, response in enumerate([
            {}, {"articles": None}, {"articles": {}}, {"articles": ""},
            {"articles": [], "error": "unavailable"},
            {"articles": [], "topic": "Wrong topic"},
            {"articles": [good, {"url": ATLAS, "title": "   "}]},
            {"articles": [{**good, "title": None}]},
            {"articles": [{**good, "title": {"value": "Bad"}}]},
            {"articles": [{**good, "published": []}]},
            {"articles": [{**good, "url": "file:///unsafe"}]},
        ], start=2):
            with self.subTest(response=response):
                result = feed.tick(self.db, 100 + day * 3600,
                                   lambda topic: {"topic": topic, **response})
                self.assertEqual(result["status"], "failed")
        with closing(feed.connect()) as reopened:
            state = feed.show(reopened)
        self.assertEqual(state["articles"], previous["articles"])
        self.assertEqual(state["briefs"][-2:], previous["briefs"])

    def test_source_protocol_distinguishes_no_results_from_invalid_content(self):
        page = {"type": "text", "text": "Title: Sky\nURL: " + STARS}
        cases = [
            ({"content": []}, "ready"),
            ({"content": [], "structuredContent": {"results": [page]}}, "failed"),
            ({"content": [], "isError": True}, "failed"),
            ({"content": ""}, "failed"),
            ({"content": [{}]}, "failed"),
            ({"content": [{"text": "Bad response"}]}, "failed"),
            ({"content": [{**page, "type": "image"}]}, "failed"),
            ({"content": [page, {"text": "Title: No URL"}]}, "failed"),
            ({"content": [page, {"text": "Title: Bad\nURL: http://"}]}, "failed"),
            ({"content": [page]}, "ready"),
        ]
        for index, (reply, status) in enumerate(cases):
            response = json.dumps({"id": 3, "result": reply}).encode()
            with self.subTest(reply=reply):
                result = self.reply(100 + index * 3600, response)
                self.assertEqual(result["status"], status)
        state = feed.show(self.db)
        self.assertEqual(state["briefs"][-1]["new_count"], 0)
        self.assertEqual(state["briefs"][0]["new_count"], 1)
        self.assertEqual(len(state["articles"]), 1)

    def test_last_completion_wins_even_when_claimed_first_in_the_same_second(self):
        feed.follow(self.db, "Maps", "hourly", 101)
        feed.imported(self.db, ATLAS)

        def slow(topic):
            with closing(feed.connect()) as other:
                known = feed.tick(other, 101, source(ATLAS), "Maps")
                self.assertEqual(known["new_count"], 0)
            return source(STARS)(topic)

        with patch("feed.time.time", return_value=102):
            latest = feed.tick(self.db, 100, slow, "Astronomy")
        with closing(feed.connect()) as reader:
            state = feed.show(reader)
        self.assertEqual(latest["status"], "ready")
        self.assertEqual([b["topic"] for b in state["briefs"]], ["astronomy", "maps"])
        self.assertEqual(state["briefs"][0]["new_urls"], [STARS])

    def test_late_failure_is_visible_without_overwriting_another_topic(self):
        feed.follow(self.db, "Maps", "hourly", 101)

        def unavailable(topic):
            with closing(feed.connect()) as other:
                feed.tick(other, 101, source(ATLAS), "Maps")
            raise RuntimeError("Provider unavailable")

        feed.tick(self.db, 100, unavailable, "Astronomy")
        state = feed.show(self.db)
        self.assertEqual([b["status"] for b in state["briefs"]], ["failed", "ready"])
        self.assertEqual(state["articles"][0]["topics"], ["maps"])

    def test_reader_cannot_observe_a_receipt_without_its_article(self):
        self.db.execute("PRAGMA journal_mode=WAL")
        with closing(feed.connect()) as writer:
            reads = []

            def publish_between_reads(statement):
                if statement.lstrip().upper().startswith("SELECT"):
                    reads.append(statement)
                    if len(reads) == 2:
                        feed.tick(writer, 100, source(ATLAS))

            self.db.set_trace_callback(publish_between_reads)
            try:
                during = feed.show(self.db)
            finally:
                self.db.set_trace_callback(None)
            self.assertEqual(len(during["articles"]), len(during["briefs"]))
            after = feed.show(self.db)
            self.assertEqual(after["briefs"][0]["new_urls"], [ATLAS])
            self.assertEqual(after["articles"][0]["url"], ATLAS)

    def test_last_good_is_still_identifiable_beyond_the_recent_history(self):
        feed.tick(self.db, 100, source(ATLAS))
        first = feed.show(self.db)["briefs"][0]
        feed.follow(self.db, "Maps", "daily", 101)
        feed.tick(self.db, 101, source(STARS), "Maps")
        for n in range(1, 33):
            feed.tick(self.db, 100 + n * 3600, lambda topic: {}, "Astronomy")
        with closing(feed.connect()) as reader:
            state = feed.show(reader)
        latest = state["briefs"][0]
        self.assertEqual(latest["status"], "failed")
        self.assertIsNone(latest["new_count"])
        self.assertEqual(latest["last_good"]["id"], first["id"])
        self.assertEqual(latest["last_good"]["finished"], first["finished"])
        self.assertEqual(latest["last_good"]["new_urls"], [ATLAS])
        self.assertLessEqual(len(state["briefs"]), 30)

    def test_expired_worker_observes_interruption_and_cannot_replace_the_prior_brief(self):
        first = feed.tick(self.db, 100, source(ATLAS))
        dispatches = []

        def delayed(topic):
            dispatches.append(topic)
            with closing(feed.connect()) as other:
                self.assertEqual(feed.tick(other, 4001, delayed)["status"], "idle")
            return source(STARS)(topic)

        late = feed.tick(self.db, 3700, delayed)
        self.assertEqual(late["status"], "interrupted")
        with closing(feed.connect()) as reader:
            self.assertEqual(feed.tick(reader, 4002, delayed)["status"], "idle")
            state = feed.show(reader)
        self.assertEqual(dispatches, ["Astronomy"])
        self.assertEqual([b["status"] for b in state["briefs"]], ["interrupted", "ready"])
        self.assertEqual(state["briefs"][0]["last_good"]["id"], first["id"])
        self.assertEqual([a["url"] for a in state["articles"]], [ATLAS])

    def test_response_lost_after_dispatch_is_never_retried_for_the_same_slot(self):
        attempts = []

        def uncertain(topic):
            attempts.append(topic)
            raise TimeoutError("A private source timed out")

        result = feed.tick(self.db, 100, uncertain)
        self.assertEqual(result["status"], "interrupted")
        with closing(feed.connect()) as reopened:
            self.assertEqual(feed.tick(reopened, 100, uncertain)["status"], "idle")
            self.assertEqual(feed.tick(reopened, 3699, uncertain)["status"], "idle")
            latest = feed.show(reopened)["briefs"][0]
        self.assertEqual(latest["status"], "interrupted")
        self.assertNotIn("private", latest["note"])
        self.assertEqual(attempts, ["Astronomy"])

    def test_missed_slots_coalesce_and_racing_ticks_dispatch_only_once(self):
        start = Barrier(2)
        calls = []
        now = 100 + 365 * 86400 + 19

        def collect(topic):
            calls.append(topic)
            return source(ATLAS)(topic)

        def tick(requested):
            with closing(feed.connect()) as db:
                start.wait(timeout=5)
                return feed.tick(db, now, collect, requested)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(tick, [None, "Astronomy"]))
        self.assertCountEqual([result["status"] for result in results], ["idle", "ready"])
        self.assertEqual(feed.tick(self.db, now, collect)["status"], "idle")
        self.assertEqual(calls, ["Astronomy"])
        state = feed.show(self.db)
        self.assertEqual([b["slot"] for b in state["briefs"]], [100])
        self.assertEqual(state["topics"][0]["due"], now - 19 + 3600)

    def test_overlapping_topics_cannot_both_introduce_the_same_link(self):
        feed.follow(self.db, "Maps", "hourly", 100)
        simultaneous = Barrier(2)

        def collect(topic):
            simultaneous.wait(timeout=5)
            return source(ATLAS + "#" + topic)(topic)

        def tick(topic):
            with closing(feed.connect()) as db:
                return feed.tick(db, 100, collect, topic)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(tick, ["Astronomy", "Maps"]))
        self.assertCountEqual([r["new_count"] for r in results], [0, 1])
        self.assertEqual([r["count"] for r in results], [1, 1])
        articles = feed.show(self.db)["articles"]
        self.assertEqual(len(articles), 1)
        self.assertCountEqual(articles[0]["topics"], ["astronomy", "maps"])

    def test_process_exit_during_publication_is_atomic_and_does_not_repeat_the_request(self):
        feed.tick(self.db, 100, source(ATLAS))
        feed.mark(self.db, ATLAS, "save")
        feed.mark(self.db, ATLAS, "read")
        before = feed.show(self.db)
        crash = """
import os
import feed
db = feed.connect()
db.create_function("stop_now", 0, lambda: os._exit(83))
db.execute("CREATE TEMP TRIGGER power_loss AFTER INSERT ON mentions BEGIN SELECT stop_now(); END")
feed.tick(db, 3700, lambda topic: {"topic": topic, "articles": [
    {"title": "Stars", "url": "https://example.org/stars"}
]})
"""
        process = subprocess.run([sys.executable, "-B", "-c", crash],
                                 cwd=Path(__file__).parent, timeout=10)
        self.assertEqual(process.returncode, 83)
        with closing(feed.connect()) as reopened:
            self.assertEqual(feed.show(reopened)["briefs"][0]["status"], "collecting")
            for now in (3700, 4001, 4002):
                self.assertEqual(feed.tick(reopened, now, source(STARS))["status"], "idle")
            after = feed.show(reopened)
        self.assertEqual(after["articles"], before["articles"])
        self.assertEqual(after["briefs"][0]["status"], "interrupted")
        self.assertEqual(after["briefs"][0]["last_good"], before["briefs"][0])
        self.assertEqual(len(after["briefs"]), 2)

    def test_discovery_preserves_a_legacy_save_without_importing_unrelated_files(self):
        saved = feed.data_dir() / "saved"
        saved.mkdir()
        url = ATLAS + "?lang=en#favorite"
        for link in (url, STARS, "sidework:field-notes/star-trails"):
            name = hashlib.sha256(link.encode()).hexdigest() + ".json"
            (saved / name).write_text(json.dumps({
                "url": link, "savedAt": "2026-12-01T00:00:00.000Z",
            }))
        (saved / ("0" * 64 + ".json")).write_text("bad data")
        other = ATLAS + "?lang=th"
        (saved / ("1" * 64 + ".json")).write_text(json.dumps({
            "url": other, "savedAt": "2026-12-01T00:00:00.000Z",
        }))
        before = {p.name: p.read_bytes() for p in saved.iterdir()}
        result = feed.tick(self.db, 100, source(ATLAS + "?lang=en#new", other))
        self.assertEqual(result["new_urls"], [other])
        with closing(feed.connect()) as reader:
            rows = {a["url"]: a for a in feed.show(reader)["articles"]}
        self.assertEqual(set(rows), {ATLAS + "?lang=en", other})
        prior = rows[ATLAS + "?lang=en"]
        self.assertEqual((prior["saved"], prior["fragment"]), (1, "favorite"))
        self.assertEqual(prior["first_seen"], 1796083200)
        self.assertFalse(rows[other]["saved"])
        self.assertEqual({p.name: p.read_bytes() for p in saved.iterdir()}, before)

    def test_an_import_can_gain_a_publisher_date_without_losing_its_own_timestamp(self):
        feed.imported(self.db, ATLAS + "#owner\tMy atlas")
        original = feed.show(self.db)["articles"][0]

        def dated(date):
            return lambda topic: {"topic": topic, "articles": [
                {"title": "New headline", "url": ATLAS, "published": date},
            ]}

        feed.tick(self.db, 100, dated("2026-12-01"))
        feed.tick(self.db, 3700, dated("2026-12-11"))
        item = feed.show(self.db)["articles"][0]
        self.assertEqual(item, {**original, "published": "2026-12-01", "topics": ["astronomy"]})

    def test_earthrise_tracking_links_reuse_the_exact_saved_url_and_anchor(self):
        url = self.earthrise()
        saved = url[:-1] + "?utm_source=reader"
        feed.imported(self.db, saved + "#caption\tMy saved photo")
        feed.mark(self.db, saved, "read")
        before = feed.show(self.db)["articles"][0]
        result = feed.tick(self.db, 100, source(url, url + "?utm_medium=feed#different"))
        self.assertEqual((result["count"], result["new_urls"]), (1, []))
        with closing(feed.connect()) as reader:
            self.assertEqual(feed.show(reader)["articles"], [{**before, "topics": ["astronomy"]}])

    def test_tracking_variations_do_not_create_a_second_included_photo(self):
        url = self.earthrise()
        first = feed.tick(self.db, 100, source(url + "?utm_campaign=sun#photo"))
        second = feed.tick(self.db, 3700, source(url))
        self.assertEqual([first["new_urls"], second["new_urls"]], [[], []])
        row, = feed.show(self.db)["articles"]
        self.assertEqual((row["url"], row["fragment"]), (url, "photo"))

    def test_other_pages_and_meaningful_query_parameters_stay_distinct(self):
        url = self.earthrise()
        feed.imported(self.db, url + "#photo\n" + ATLAS)
        extra = [url + "?utm_source=sky&lang=es", ATLAS + "?utm_source=sky", url + "?lang=es"]
        result = feed.tick(self.db, 100, source(*extra))
        self.assertEqual(result["new_urls"], extra)
        self.assertEqual(len(feed.show(self.db)["articles"]), 5)

    def test_a_saved_earthrise_variant_survives_discovery_by_its_reviewed_url(self):
        saved = feed.data_dir() / "saved"
        saved.mkdir()
        original = self.earthrise() + "?utm_source=mail#last"
        name = hashlib.sha256(original.encode()).hexdigest() + ".json"
        (saved / name).write_text(json.dumps({
            "url": original, "savedAt": "2026-12-01T00:00:00.000Z",
        }))
        result = feed.tick(self.db, 100, source(self.earthrise() + "#new"))
        self.assertEqual(result["new_urls"], [])
        row, = feed.show(self.db)["articles"]
        self.assertEqual((row["url"], row["fragment"], row["saved"]),
                         (feed.link(original), "last", 1))

    @staticmethod
    def earthrise():
        record = Path(__file__).resolve().parents[1] / "desktop/articles/earthrise.json"
        return json.loads(record.read_text())["url"]

    def test_invalid_hosts_and_ambiguous_metadata_cannot_replace_a_verified_brief(self):
        verified = feed.tick(self.db, 100, source(ATLAS))
        before = feed.show(self.db)["articles"]
        bad = [
            "Title: Moon\nURL: https://exa%mple.org/moon",
            "Title: Moon\nURL: https://xn--a.example/moon",
            "Title: Moon\nURL: https://999.1.1.1/moon",
            "Title: Moon\nURL: https://example.org:70000/moon",
            "Title: Moon\nURL: https://example.org/moon\nText: Excerpt\nURL: https://example.org/advertisement",
            "Title: Moon\nURL: https://example.org/moon\nPublished Date: 2020\nPublished Date: 2025",
            "URL: https://example.org/missing-title\nTitle: Moon\nURL: " + STARS,
        ]
        for index, text in enumerate(bad, 1):
            raw = json.dumps({"id": 3, "result": {"content": [{"text": text}]}}).encode()
            with self.subTest(text=text):
                self.assertEqual(self.reply(100 + index * 3600, raw)["status"], "failed")
                after = feed.show(self.db)
                self.assertEqual(after["articles"], before)
                self.assertEqual(after["briefs"][0]["last_good"]["id"], verified["id"])

    def test_markdown_labels_cannot_truncate_a_literal_query_asterisk(self):
        text = ("Title: Star\nURL: " + ATLAS + "?q=*\n"
                "**Title:** All\n**URL:** <" + ATLAS + "?q=>\n"
                "- **Title**: **Moon**\n- **URL**: https://[2001:db8::1]/moon")
        raw = json.dumps({"id": 3, "result": {"content": [{"text": text}]}}).encode()
        result = self.reply(100, raw)
        self.assertEqual(result["new_urls"], [
            ATLAS + "?q=*", ATLAS + "?q=", "https://[2001:db8::1]/moon",
        ])

    def test_prior_saves_beat_rediscovery_but_never_override_explicit_sql_choices(self):
        saved = feed.data_dir() / "saved"
        saved.mkdir()
        earth = self.earthrise()
        for original, millis in [
            (earth + "?utm_medium=mail#owner", "000"),
            (ATLAS + "#z", "001"), (ATLAS + "#a", "999"),
            (STARS + "#legacy", "000"),
        ]:
            name = hashlib.sha256(original.encode()).hexdigest() + ".json"
            (saved / name).write_text(json.dumps({
                "url": original, "savedAt": f"2026-12-01T00:00:00.{millis}Z",
            }))
        feed.mark(self.db, earth, "read", title="Owner title")
        feed.mark(self.db, ATLAS, "dismiss", title="Archived")
        feed.imported(self.db, STARS + "#preferred\tStar chart")
        before = {a["url"]: a for a in feed.show(self.db)["articles"]}
        result = feed.tick(self.db, 100, source(earth + "#publisher", ATLAS, STARS))
        self.assertEqual(result["new_urls"], [])
        with closing(feed.connect()) as reader:
            rows = {a["url"]: a for a in feed.show(reader)["articles"]}
        self.assertEqual(set(rows), set(before))
        self.assertEqual(rows[earth].pop("recovered_original"), earth + "?utm_medium=mail#owner")
        for url, anchor in [(earth, "owner"), (ATLAS, "a"), (STARS, "preferred")]:
            self.assertEqual(rows[url], {
                **before[url], "fragment": anchor, "saved": 1, "topics": ["astronomy"],
            })

    def test_owner_import_without_a_fragment_overrides_an_unsaved_provider_anchor(self):
        feed.tick(self.db, 100, source(ATLAS + "#provider"))
        feed.imported(self.db, ATLAS)
        feed.tick(self.db, 3700, source(ATLAS + "#other"))
        row, = feed.show(self.db)["articles"]
        self.assertTrue(row["saved"])
        self.assertIsNone(row["fragment"])

    def test_other_topic_cannot_bury_the_last_good_receipt_on_timeout(self):
        prior = feed.tick(self.db, 100, source(ATLAS))
        for index in range(1, 32):
            feed.tick(self.db, 100 + index * 3600, lambda topic: {})
        now = 100 + 32 * 3600
        feed.follow(self.db, "Sea", "daily", now)

        def slow(topic):
            with closing(feed.connect()) as writer:
                feed.tick(writer, now, unavailable, "Astronomy")
            return source()(topic)

        def unavailable(topic):
            raise TimeoutError()

        feed.tick(self.db, now, slow, "Sea")
        with closing(feed.connect()) as reader:
            latest, interrupted, *_ = feed.show(reader)["briefs"]
        self.assertEqual((latest["topic"], latest["count"]), ("sea", 0))
        self.assertEqual(interrupted["status"], "interrupted")
        self.assertEqual(interrupted["last_good"]["id"], prior["id"])

    def test_transport_wrapped_timeout_is_uncertain_without_a_second_dispatch(self):
        from urllib.error import URLError

        previous = feed.tick(self.db, 100, source(ATLAS))
        with patch("discover.urlopen", side_effect=URLError(TimeoutError())) as request, \
                patch.dict(os.environ, {"SIDEWORK_FEED_BACKEND": "local"}):
            result = feed.tick(self.db, 3700)
            self.assertEqual(feed.tick(self.db, 3701)["status"], "idle")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(feed.show(self.db)["briefs"][0]["last_good"]["id"], previous["id"])

    def test_an_international_hostname_can_be_opened_in_its_ascii_form(self):
        url = "https://xn--e1afmkfd.example/path?value=*#chapter"
        result = feed.tick(self.db, 100, source(url))
        self.assertEqual(result["new_urls"], [url.split("#")[0]])
        self.assertEqual(feed.show(self.db)["articles"][0]["fragment"], "chapter")

    def test_new_article_total_survives_a_burst_beyond_the_history_window(self):
        feed.tick(self.db, 100, source(ATLAS))
        before = feed.show(self.db)["briefs"][0]
        feed.tick(self.db, 3700, source(STARS))
        for n in range(2, 35):
            feed.tick(self.db, 100 + n * 3600, source(ATLAS, STARS))
        with closing(feed.connect()) as reader:
            recent = feed.show(reader)["briefs"]
        self.assertEqual(len(recent), 30)
        self.assertTrue(all(b["new_count"] == 0 for b in recent))
        self.assertEqual(recent[0]["delivery_total"] - before["delivery_total"], 1)
        self.assertEqual(recent[0]["last_added"]["new_urls"], [STARS])

    def test_conflicting_error_flags_and_a_url_inside_an_excerpt_are_not_sources(self):
        prior = feed.tick(self.db, 100, source(ATLAS))
        excerpt = "Title: Moon\nText: Read more\nURL: https://example.org/advertisement"
        replies = [
            b'{"id":3,"result":{"isError":true,"isError":false,"content":[]}}',
            json.dumps({"id": 3, "result": {"content": [{"text": excerpt}]}}).encode(),
        ]
        for index, reply in enumerate(replies, 1):
            with self.subTest(reply=reply):
                self.assertEqual(self.reply(100 + index * 3600, reply)["status"], "failed")
        with closing(feed.connect()) as reader:
            after = feed.show(reader)
        self.assertEqual(after["briefs"][0]["last_good"]["id"], prior["id"])
        self.assertEqual([a["url"] for a in after["articles"]], [ATLAS])

    def test_normal_excerpt_after_complete_attribution_is_allowed(self):
        text = "Title: Star\nURL: " + ATLAS + "\nText: Details about this image."
        raw = json.dumps({"id": 3, "result": {"content": [{"text": text}]}}).encode()
        self.assertEqual(self.reply(100, raw)["new_urls"], [ATLAS])

    def test_current_problems_survive_other_topics_rotating_through_thirty_checks(self):
        prior = feed.tick(self.db, 100, source(ATLAS))
        feed.follow(self.db, "Weather", "daily", 3700)
        feed.follow(self.db, "Tides", "hourly", 3700)

        def uncertain(topic):
            raise TimeoutError()

        unknown = feed.tick(self.db, 3700, uncertain, "Astronomy")
        failed = feed.tick(self.db, 3700, lambda topic: {}, "Weather")
        for index in range(32):
            now = 3700 + index * 3600
            feed.tick(self.db, now, source(), "Tides")
        with closing(feed.connect()) as reader:
            recent = feed.show(reader)["briefs"]
        self.assertEqual(len(recent), 30)
        self.assertEqual({b["topic"] for b in recent}, {"tides"})
        issues = recent[0].get("unresolved", [])
        self.assertEqual([b["id"] for b in issues], [failed["id"], unknown["id"]])
        self.assertEqual(issues[1]["last_good"]["id"], prior["id"])
        self.assertEqual(issues[1]["last_good"]["new_urls"], [ATLAS])

        feed.tick(self.db, now, source(), "Astronomy")
        self.assertEqual([b["id"] for b in feed.show(self.db)["briefs"][0]["unresolved"]], [failed["id"]])
        with self.db:
            self.db.execute("UPDATE topics SET enabled=0 WHERE id='weather'")
        self.assertNotIn("unresolved", feed.show(self.db)["briefs"][0])

    def saved_link(self, url):
        saved = feed.data_dir() / "saved"
        saved.mkdir(exist_ok=True)
        name = hashlib.sha256(url.encode()).hexdigest() + ".json"
        (saved / name).write_text(json.dumps({
            "url": url, "savedAt": "2026-12-01T00:00:00.000Z",
        }))

    def test_only_an_inherited_reviewed_alias_has_a_recovered_original(self):
        earth = self.earthrise()
        for anchor in ("#owner", ""):
            with self.subTest(anchor=anchor), TemporaryDirectory() as folder, \
                    patch.dict(os.environ, SIDEWORK_DATA_DIR=folder), closing(feed.connect()) as db:
                original = earth[:-1] + "?utm_medium=mail" + anchor
                self.saved_link(original)
                feed.mark(db, earth, "read", title="Owner title")
                feed.follow(db, "Sky", "hourly", 100)
                check = source(earth + "?utm_source=feed#provider")
                self.assertEqual(feed.tick(db, 100, check)["new_urls"], [])
                feed.tick(db, 3700, check)
                feed.imported(db, ATLAS)
                with closing(feed.connect()) as fresh:
                    row, = [r for r in feed.show(fresh)["articles"] if r["url"] == earth]
                self.assertEqual(row.get("recovered_original"), original)
                self.assertEqual(row["fragment"], anchor[1:] or None)
                self.assertEqual((row["saved"], row["is_read"], row["title"]), (1, 1, "Owner title"))
                # A later direct paste supersedes even a matching or absent fragment.
                feed.imported(db, earth)
                feed.tick(db, 7300, check)
                with closing(feed.connect()) as fresh:
                    row, = [r for r in feed.show(fresh)["articles"] if r["url"] == earth]
                self.assertIsNone(row.get("recovered_original"))
                self.assertIsNone(row["fragment"])

    def test_explicit_sql_url_wins_when_the_old_saved_anchor_matches(self):
        earth = self.earthrise()
        chosen = earth + "?utm_source=reader"
        for anchor in ("#owner", ""):
            with self.subTest(anchor=anchor), TemporaryDirectory() as folder, \
                    patch.dict(os.environ, SIDEWORK_DATA_DIR=folder), closing(feed.connect()) as db:
                self.saved_link(earth + "?utm_medium=mail" + anchor)
                feed.imported(db, chosen + anchor)
                feed.follow(db, "Sky", "hourly", 100)
                self.assertEqual(feed.tick(db, 100, source(earth))["new_urls"], [])
                with closing(feed.connect()) as fresh:
                    row, = feed.show(fresh)["articles"]
                self.assertEqual((row["url"], row["fragment"]), (chosen, anchor[1:] or None))
                self.assertNotIn("recovered_original", row)

    def test_aged_arrival_keeps_its_route_during_a_pending_failed_or_interrupted_check(self):
        earlier = feed.tick(self.db, 100, source(ATLAS))
        feed.follow(self.db, "Tides", "hourly", 100)
        for n in range(31):
            feed.tick(self.db, 100 + n * 3600, source(), "Tides")
        now = 100 + 31 * 3600

        def check(status):
            with self.subTest(status=status), closing(feed.connect()) as reader:
                latest = feed.show(reader)["briefs"][0]
                self.assertEqual(latest["status"], status)
                self.assertEqual(latest.get("last_added", {}).get("id"), earlier["id"])
                self.assertEqual(latest["last_added"]["new_urls"], [ATLAS])
                self.assertEqual(latest["delivery_total"], 1)

        check("ready")
        feed.claim(self.db, now, "astronomy")
        check("collecting")
        self.assertEqual(feed.tick(self.db, now + 301, source(), "Astronomy")["status"], "idle")
        check("interrupted")
        feed.tick(self.db, now + 3600, lambda topic: {}, "Astronomy")
        check("failed")
        feed.tick(self.db, now + 7200, source(STARS), "Astronomy")
        current = feed.show(self.db)["briefs"][0]
        self.assertEqual(current["new_urls"], [STARS])
        self.assertNotIn("last_added", current)

    def test_excerpt_cannot_set_a_publisher_date_or_poison_later_verified_coverage(self):
        prior = feed.tick(self.db, 100, source(ATLAS))
        unrelated = "Title: Another\nURL: " + STARS + "\nText: Another page."
        headline = "Title: Original\nURL: " + ATLAS

        def payload(*blocks):
            return json.dumps({"id": 3, "result": {
                "content": [{"type": "text", "text": block} for block in blocks],
            }}).encode()

        for day, label in enumerate(["Published Date:", "**Published Date:**"], 1):
            excerpt = headline + "\nText: A quotation\n" + label + " 1970-01-01"
            result = self.reply(100 + 3600 * day, payload(unrelated, excerpt))
            self.assertEqual(result["status"], "failed")
            state = feed.show(self.db)
            self.assertEqual(state["briefs"][0]["last_good"]["id"], prior["id"])
            self.assertEqual([row["published"] for row in state["articles"]], [None])

        dated = headline + "\nPublished Date: 2026-12-07\nText: An excerpt."
        for day, blocks in enumerate([(unrelated + "\n" + dated,), (unrelated, dated)], 3):
            result = self.reply(100 + 3600 * day, payload(*blocks))
            self.assertEqual((result["status"], result["count"]), ("ready", 2))
            self.assertEqual(result["new_urls"], [STARS] if day == 3 else [])
        with closing(feed.connect()) as reader:
            dates = {row["url"]: row["published"] for row in feed.show(reader)["articles"]}
        self.assertEqual(dates, {ATLAS: "2026-12-07", STARS: None})

    def test_error_envelopes_and_extra_results_cannot_displace_the_previous_brief(self):
        prior = feed.tick(self.db, 100, source(ATLAS))
        pages = [{"text": f"Title: Star {i}\nURL: {STARS}?id={i}"} for i in range(4)]
        invalid = {"text": "Title: Bad port\nURL: https://example.org:99999/extra"}
        cases = [
            {"isError": True, "result": {"content": []}},
            {"isError": True, "result": {"content": pages[:1], "isError": False}},
            {"result": {"content": pages[:3] + [invalid]}},
            {"result": {"content": [{"text": "\n".join(p["text"] for p in pages)}]}},
        ]
        for slot, payload in enumerate(cases, 1):
            with self.subTest(slot=slot):
                raw = json.dumps({"id": 3, **payload}).encode()
                attempt = self.reply(100 + slot * 3600, raw)
                self.assertEqual(attempt["status"], "failed")
                with closing(feed.connect()) as reader:
                    state = feed.show(reader)
                self.assertEqual(state["briefs"][0]["last_good"]["id"], prior["id"])
                self.assertEqual([a["url"] for a in state["articles"]], [ATLAS])

        for slot, count in [(5, 3), (6, 0)]:
            raw = json.dumps({"id": 3, "isError": False, "result": {"content": pages[:count]}}).encode()
            attempt = self.reply(100 + slot * 3600, b"data: " + raw)
            self.assertEqual((attempt["status"], attempt["new_count"]), ("ready", count))
