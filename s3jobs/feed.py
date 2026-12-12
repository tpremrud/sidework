"""Persistent reading interests. The Mac controller calls tick; use --help for actions."""

import argparse
from contextlib import closing
from datetime import datetime
import hashlib
from ipaddress import IPv4Address, IPv6Address
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import sys
import time
import unicodedata
from urllib.error import URLError
from urllib.parse import parse_qsl, urlsplit, urlunsplit
import uuid

from discover import MAX_RESULTS, clean, collect


TOPICS = {
    "Machine learning": (
        "machine learning",
        "arxiv.org",
        "huggingface",
        "machine-learning",
    ),
    "Search": ("search", "retrieval", "ranking"),
    "Ecommerce": ("ecommerce", "shopify", "commerce", "marketplace"),
    "Payments": ("payment", "stripe", "checkout", "ledger"),
    "Storage systems": ("storage", "archil.com", "filesystem", "object store"),
    "Data infrastructure": (
        "streaming",
        "pipeline",
        "kafka",
        "data infra",
        "warehouse",
    ),
}
CADENCES = {"hourly": 3600, "daily": 86400, "weekly": 604800}
MAX_IMPORT = 40
RECENT_BRIEFS = 30
EARTHRISE = "https://science.nasa.gov/resource/apollo-8s-iconic-earthrise/"


def data_dir():
    return Path(
        os.environ.get("SIDEWORK_DATA_DIR")
        or (
            Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
            / "sidework"
        )
    )


def connect():
    root = data_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(root / "reading.sqlite3", timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS topics (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, cadence TEXT NOT NULL, due INTEGER NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS briefs (
          id TEXT PRIMARY KEY, topic TEXT NOT NULL REFERENCES topics(id), slot INTEGER NOT NULL,
          started INTEGER NOT NULL, finished INTEGER, status TEXT NOT NULL, note TEXT, artifact TEXT,
          count INTEGER DEFAULT 0, UNIQUE(topic, slot));
        CREATE TABLE IF NOT EXISTS brief_updates (
          sequence INTEGER PRIMARY KEY, brief TEXT NOT NULL UNIQUE REFERENCES briefs(id),
          new_urls TEXT);
        CREATE TABLE IF NOT EXISTS articles (
          url TEXT PRIMARY KEY, title TEXT NOT NULL, published TEXT, first_seen INTEGER NOT NULL,
          is_read INTEGER NOT NULL DEFAULT 0, saved INTEGER NOT NULL DEFAULT 0, dismissed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS article_anchors (
          url TEXT PRIMARY KEY REFERENCES articles(url), fragment TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS recovered_links (
          url TEXT PRIMARY KEY REFERENCES articles(url), original TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS mentions (
          brief TEXT REFERENCES briefs(id), url TEXT REFERENCES articles(url), PRIMARY KEY(brief,url));
        CREATE INDEX IF NOT EXISTS mention_url ON mentions(url);
    """)
    return db


def link(value):
    if (
        not isinstance(value, str)
        or len(value) > 8192
        or any(
            c.isspace() or unicodedata.category(c)[0] == "C" or c == "\\" for c in value
        )
    ):
        raise ValueError("Enter a valid web URL")
    u = urlsplit(value)
    if (
        u.scheme not in ("https", "http")
        or not u.hostname
        or u.username is not None
        or u.password is not None
    ):
        raise ValueError("Only web URLs without credentials can be saved")
    host = u.hostname.lower()
    if ":" in host:
        if "%" in host:
            raise ValueError("Unsupported web address")
        IPv6Address(host)
        host = "[" + host + "]"
    else:
        domain = host.encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", domain) or "[" in u.netloc:
            raise ValueError("Invalid web hostname")
        if "xn--" in domain:
            domain.encode("ascii").decode("idna")
        last = domain.rstrip(".").rsplit(".", 1)[-1]
        if last.isdecimal() or re.fullmatch(r"0x[0-9a-f]*", last):
            IPv4Address(domain.rstrip("."))
    if u.port is not None and (u.scheme, u.port) not in (("http", 80), ("https", 443)):
        host += ":" + str(u.port)
    return urlunsplit((u.scheme, host, u.path or "/", u.query, ""))


def follow(db, name, cadence, now):
    name = clean(name, 121)
    if not 1 <= len(name) <= 120:
        raise ValueError("Topic must be 1–120 characters")
    key = name.casefold()
    with db:
        db.execute(
            """INSERT INTO topics(id,name,cadence,due) VALUES(?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name, cadence=excluded.cadence,
            due=CASE WHEN topics.enabled=0 THEN excluded.due WHEN topics.cadence!=excluded.cadence
              THEN ? ELSE topics.due END, enabled=1""",
            (key, name, cadence, now, now + CADENCES[cadence]),
        )
    return {"topic": name, "cadence": cadence}


def record_update(db, ident, new_urls=None):
    # A fresh sequence orders overlapping checks, including two finishes in one second.
    db.execute(
        "INSERT OR REPLACE INTO brief_updates(brief,new_urls) VALUES(?,?)",
        (ident, json.dumps(new_urls) if new_urls is not None else None),
    )


def claim(db, now, requested=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        expired = db.execute(
            """UPDATE briefs SET status='interrupted', finished=?, note='Collection ended before publication'
                   WHERE status='collecting' AND started<? RETURNING id""",
            (now, now - 300),
        ).fetchall()
        for row in expired:
            record_update(db, row["id"])
        topic = db.execute(
            """SELECT * FROM topics t WHERE enabled=1 AND due<=? AND (? IS NULL OR t.id=?)
                           AND NOT EXISTS (SELECT 1 FROM briefs b WHERE b.topic=t.id AND b.status='collecting')
                           ORDER BY due,id LIMIT 1""",
            (now, requested, requested),
        ).fetchone()
        if topic is None:
            return None
        ident = uuid.uuid4().hex
        slot, period = topic["due"], CADENCES[topic["cadence"]]
        next_due = slot + ((now - slot) // period + 1) * period
        db.execute("UPDATE topics SET due=? WHERE id=?", (next_due, topic["id"]))
        inserted = db.execute(
            "INSERT OR IGNORE INTO briefs(id,topic,slot,started,status) VALUES(?,?,?,?,'collecting')",
            (ident, topic["id"], slot, now),
        )
        if not inserted.rowcount:
            return None
        record_update(db, ident)
        return ident, topic["name"]


def archil_brief(topic, ident):
    from archil import Archil, ExecMountSpec

    disk, region = os.environ["SIDEWORK_ARCHIL_DISK_ID"], os.environ["ARCHIL_REGION"]
    key = (
        os.getenv("ARCHIL_API_KEY")
        or (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    )
    path = "/mnt/archil/workspace/sidework-feed/" + ident + ".json"
    source = Path(__file__).with_name("discover.py").read_text()
    with Archil(api_key=key, region=region, timeout=55, max_throttle_wait=0) as client:

        def execute(role, arg):
            mount = (
                ExecMountSpec(disk, read_only=True)
                if role == "read"
                else ExecMountSpec(disk, conditional=True)
            )
            result = client.exec(
                command=shlex.join(["python3", "-B", "-c", source, role, path, arg]),
                disks={"workspace": mount},
                timeout_seconds=35,
            )
            if result.exit_code:
                raise RuntimeError(role + " worker failed")
            return json.loads(result.stdout)

        checksum = execute("write", topic)
        brief = execute("read", checksum)
        if (
            hashlib.sha256(json.dumps(brief, sort_keys=True).encode()).hexdigest()
            != checksum
        ):
            raise ValueError("Fresh reader returned a mismatched brief")
    return brief, "sidework-feed/" + ident + ".json#sha256=" + checksum


def discovery_key(url):
    # Match readingFor() in desktop/article.mjs only for the included, reviewed page.
    page, _, query = url.partition("?")
    if page in (EARTHRISE, EARTHRISE[:-1]) and all(
        name.startswith("utm_") for name, _ in parse_qsl(query, keep_blank_values=True)
    ):
        return EARTHRISE
    return url


def source_links(brief, topic):
    if (
        not isinstance(brief, dict)
        or brief.get("topic") != topic
        or "error" in brief
        or brief.get("isError", False) is not False
        or not isinstance(brief.get("articles"), list)
        or len(brief["articles"]) > MAX_RESULTS
    ):
        raise ValueError("Invalid reading brief")
    by_url = {}
    for item in brief["articles"]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("title"), str)
            or not clean(item["title"])
            or not isinstance(item.get("published"), (str, type(None)))
        ):
            raise ValueError("Invalid source metadata")
        by_url.setdefault(discovery_key(link(item.get("url"))), item)
    return by_url


def legacy_saves(urls):
    # desktop/library.mjs names each save by the hash of the full URL, including its anchor.
    directory = data_dir() / "saved"
    saved = {}
    if not urls or directory.is_symlink():
        return saved
    for path in directory.glob("*.json"):
        try:
            if len(path.stem) != 64 or path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
                continue
            record = json.loads(path.read_text(encoding="utf-8"))
            original = record["url"]
            url = discovery_key(link(original))
            if url not in urls or hashlib.sha256(original.encode()).hexdigest() != path.stem:
                continue
            stamp = record["savedAt"]
            if not isinstance(stamp, str):
                continue
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
            saved[url] = max(saved.get(url, (when, "")), (when, original))
        except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
            continue
    return saved


def existing_earthrise(db, fallback):
    rows = db.execute(
        "SELECT url FROM articles WHERE url GLOB ? ORDER BY saved DESC, first_seen, url",
        (EARTHRISE[:-1] + "*",),
    )
    return next((row["url"] for row in rows if discovery_key(row["url"]) == EARTHRISE), fallback)


def publish_article(db, key, item, saved, finished):
    first_seen, original = saved.get(key, (finished, item["url"]))
    url = link(original) if key in saved else key
    if key == EARTHRISE:
        url = existing_earthrise(db, url)
    published = clean(item.get("published") or "") or None
    inserted = db.execute(
        """INSERT INTO articles(url,title,published,first_seen,saved) VALUES(?,?,?,?,?)
           ON CONFLICT(url) DO NOTHING""",
        (url, clean(item["title"]), published, int(first_seen), key in saved),
    ).rowcount
    recovered = False
    if not inserted:
        if published:
            db.execute("UPDATE articles SET published=? WHERE url=? AND published IS NULL",
                       (published, url))
        if key in saved:
            recovered = db.execute(
                "UPDATE articles SET saved=1 WHERE url=? AND saved=0", (url,)
            ).rowcount
            if recovered:
                db.execute("DELETE FROM article_anchors WHERE url=?", (url,))
                # Keep the existing mark target, but expose the exact inherited
                # address. Equal fragments alone cannot prove which save won.
                if key == EARTHRISE and link(original) != url:
                    db.execute("INSERT INTO recovered_links VALUES(?,?)", (url, original))
    if inserted or recovered:
        fragment = urlsplit(original).fragment
        if fragment:
            db.execute("INSERT INTO article_anchors VALUES(?,?)", (url, fragment))
    return url, inserted and key not in saved and key != EARTHRISE


def tick(db, now, collector=None, requested=None):
    work = claim(db, now, requested.casefold() if requested else None)
    if not work:
        return {"status": "idle"}
    ident, topic = work
    try:
        backend = os.environ.get("SIDEWORK_FEED_BACKEND", "local")
        if collector:
            brief, artifact = collector(topic), None
        elif backend == "archil":
            brief, artifact = archil_brief(topic, ident)
        elif backend == "local":
            brief, artifact = collect(topic), None
        else:
            raise ValueError("Unknown discovery backend")
        by_url = source_links(brief, topic)
        saved = legacy_saves(by_url)
        with db:
            finished = int(time.time())
            cur = db.execute(
                """UPDATE briefs SET finished=?, status='ready', count=?, artifact=?
                            WHERE id=? AND status='collecting'""",
                (finished, len(by_url), artifact, ident),
            )
            if cur.rowcount != 1:
                raise ValueError("Collection claim expired")
            new_urls = []
            for key, item in by_url.items():
                url, added = publish_article(db, key, item, saved, finished)
                if added:
                    new_urls.append(url)
                db.execute("INSERT INTO mentions VALUES(?,?)", (ident, url))
            record_update(db, ident, new_urls)
    except Exception as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, (TimeoutError, ConnectionError)):
            status, note = "interrupted", "Source response unconfirmed"
        else:
            status, note = "failed", "Could not verify this collection"
        with db:
            changed = db.execute(
                "UPDATE briefs SET finished=?,status=?,note=? WHERE id=? AND status='collecting'",
                (int(time.time()), status, note, ident),
            )
            if changed.rowcount:
                record_update(db, ident)

    # A competing tick may already have closed this claim while the source was away.
    result = receipt(db.execute(BRIEF_DETAILS + " WHERE b.id=?", (ident,)).fetchone())
    result["topic"] = topic
    if result["status"] != "ready":
        result["error"] = result["note"]
    return result


def imported(db, value):
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if not 1 <= len(lines) <= MAX_IMPORT:
        raise ValueError(f"Paste 1–{MAX_IMPORT} links")
    now, rows, anchors = int(time.time()), [], []
    for line in lines:
        fields = line.split("\t", 1)
        url = link(fields[0])
        title = clean(fields[1]) if len(fields) == 2 else ""
        rows.append((url, title or url, now))
        fragment = urlsplit(fields[0]).fragment
        if fragment:
            anchors.append((url, fragment))
    with db:
        # A pasted address supersedes a provider anchor, even if the owner omitted it.
        db.executemany(
            """DELETE FROM article_anchors WHERE url=? AND (
               EXISTS (SELECT 1 FROM articles WHERE url=article_anchors.url AND saved=0)
               OR url IN (SELECT url FROM recovered_links))""",
            [(row[0],) for row in rows],
        )
        db.executemany("DELETE FROM recovered_links WHERE url=?", [(row[0],) for row in rows])
        db.executemany(
            """INSERT INTO articles(url,title,first_seen,saved) VALUES(?,?,?,1)
                       ON CONFLICT(url) DO UPDATE SET saved=1,dismissed=0""",
            rows,
        )
        db.executemany(
            """INSERT INTO article_anchors(url,fragment) VALUES(?,?)
               ON CONFLICT(url) DO UPDATE SET fragment=excluded.fragment""",
            anchors,
        )
    return {"url": rows[0][0], "count": len(set(row[0] for row in rows))}


def mark(db, url, action, title=None):
    updates = {
        "read": "is_read=1",
        "save": "saved=1,dismissed=0",
        "dismiss": "dismissed=1",
        "restore": "dismissed=0",
    }
    url = link(url)
    with db:
        if title:
            # An included reading joins the database on its first reader action.
            db.execute(
                "INSERT OR IGNORE INTO articles(url,title,first_seen) VALUES(?,?,?)",
                (url, clean(title), int(time.time())),
            )
        if not db.execute(
            f"UPDATE articles SET {updates[action]} WHERE url=?", (url,)
        ).rowcount:
            raise ValueError("Unknown article")
    return {"action": action}


def show(db):
    # A poll must see each brief and its articles in the same snapshot.
    db.execute("SAVEPOINT reading_list")
    try:
        return reading_list(db)
    finally:
        db.execute("RELEASE reading_list")


BRIEF_DETAILS = """SELECT b.*,t.name,u.sequence,u.new_urls
                   FROM briefs b JOIN topics t ON t.id=b.topic
                   LEFT JOIN brief_updates u ON u.brief=b.id"""


def receipt(row):
    brief = dict(row)
    if brief["new_urls"] is not None:
        brief["new_urls"] = json.loads(brief["new_urls"])
        brief["new_count"] = len(brief["new_urls"])
    else:
        brief["new_count"] = None
    return brief


def recent_briefs(db):
    newest = " ORDER BY u.sequence DESC, b.started DESC, b.rowid DESC"
    briefs = [receipt(row) for row in db.execute(BRIEF_DETAILS + newest + " LIMIT ?", (RECENT_BRIEFS,))]
    if not briefs:
        return briefs
    # A reader may stay open longer than thirty checks. Count published links
    # across the complete snapshot, without sending unbounded history to Ink.
    total = db.execute("SELECT coalesce(sum(json_array_length(new_urls)), 0) FROM brief_updates").fetchone()[0]
    for brief in briefs:
        brief["delivery_total"] = total
        total -= brief["new_count"] or 0
    # A later pending or unsuccessful check still needs the previous Inbox target.
    if total and not any(b["new_count"] for b in briefs):
        last = db.execute(
            BRIEF_DETAILS + " WHERE json_array_length(u.new_urls)>0" + newest + " LIMIT 1"
        ).fetchone()
        briefs[0]["last_added"] = receipt(last)
    # One unresolved outcome per followed topic can outlive the recent window.
    # Consult the indexed schedule slots, without replaying failed attempts.
    unresolved = []
    if len(briefs) == RECENT_BRIEFS:
        recent_topics = {brief["topic"] for brief in briefs}
        rows = db.execute(BRIEF_DETAILS + """
            WHERE b.status IN ('failed', 'interrupted') AND b.id IN (
                SELECT (SELECT id FROM briefs WHERE topic=active.id ORDER BY slot DESC LIMIT 1)
                FROM topics active WHERE active.enabled=1)""" + newest)
        unresolved = [receipt(row) for row in rows if row["topic"] not in recent_topics]
        if unresolved:
            briefs[0]["unresolved"] = unresolved

    seen = set()
    for brief in briefs + unresolved:
        if brief["topic"] in seen:
            continue
        seen.add(brief["topic"])
        if brief["status"] == "ready":
            continue
        prior = next((b for b in briefs if b["topic"] == brief["topic"] and b["status"] == "ready"), None)
        if prior is not None:
            brief["last_good"] = prior
            continue
        last = db.execute(
            BRIEF_DETAILS + " WHERE b.topic=? AND b.status='ready'" + newest + " LIMIT 1",
            (brief["topic"],),
        ).fetchone()
        if last is not None:
            brief["last_good"] = receipt(last)
    return briefs


def reading_list(db):
    articles = [
        dict(row)
        for row in db.execute(
            """SELECT articles.*,article_anchors.fragment FROM articles
               LEFT JOIN article_anchors ON articles.url=article_anchors.url
               ORDER BY first_seen DESC,articles.url"""
        )
    ]
    topics = [
        dict(row)
        for row in db.execute(
            "SELECT name,cadence,due,enabled FROM topics ORDER BY name"
        )
    ]
    briefs = recent_briefs(db)
    mentions = {}
    for row in db.execute(
        "SELECT m.url,b.topic FROM mentions m JOIN briefs b ON b.id=m.brief GROUP BY m.url,b.topic"
    ):
        mentions.setdefault(row["url"], []).append(row["topic"])
    originals = dict(db.execute("SELECT url,original FROM recovered_links"))
    for item in articles:
        if item["url"] in originals:
            item["recovered_original"] = originals[item["url"]]
        item["topics"] = mentions.get(item["url"], [])
    corpus = " ".join(
        a["title"] + " " + a["url"] for a in articles if a["saved"] and not a["dismissed"]
    ).casefold()
    suggested = [
        name for name, words in TOPICS.items() if any(word in corpus for word in words)
    ]
    return {
        "articles": articles,
        "topics": topics,
        "briefs": briefs,
        "suggested": suggested,
        "catalog": list(TOPICS),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    t = commands.add_parser("tick")
    t.add_argument("--topic")
    commands.add_parser("import")
    f = commands.add_parser("follow")
    f.add_argument("topic")
    f.add_argument("--cadence", choices=CADENCES, default="daily")
    f = commands.add_parser("unfollow")
    f.add_argument("topic")
    f = commands.add_parser("mark")
    f.add_argument("url")
    f.add_argument("--title", help="Title when marking an included article for the first time")
    f.add_argument("feedback", choices=["read", "save", "dismiss", "restore"])
    args = p.parse_args()
    with closing(connect()) as db:
        if args.action == "list":
            result = show(db)
        elif args.action == "follow":
            result = follow(db, args.topic, args.cadence, int(time.time()))
        elif args.action == "unfollow":
            with db:
                db.execute(
                    "UPDATE topics SET enabled=0 WHERE id=?", (args.topic.casefold(),)
                )
            result = {"topic": args.topic, "enabled": False}
        elif args.action == "tick":
            result = tick(db, int(time.time()), requested=args.topic)
        elif args.action == "import":
            result = imported(db, sys.stdin.read(400_001))
        elif args.action == "mark":
            result = mark(db, args.url, args.feedback, args.title)
    print(json.dumps(result))
    return int(result.get("status") in ("failed", "interrupted"))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(clean(str(exc)), file=sys.stderr)
        sys.exit(1)
