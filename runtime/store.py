"""Durable submissions and their attempt-fenced acceptance on one Mac."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
from uuid import uuid4

from backend import Backend
from worker import atomic, digest, encoded, safe_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(name TEXT PRIMARY KEY, config TEXT NOT NULL,
    accepted_source TEXT, accepted_snapshot TEXT, accepted_seq INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS bundles(hash TEXT PRIMARY KEY, files TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS latest_sync(project TEXT PRIMARY KEY, run TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, reqkey TEXT UNIQUE NOT NULL,
    definition TEXT NOT NULL, project TEXT NOT NULL, config TEXT NOT NULL, snapshot TEXT NOT NULL, kind TEXT NOT NULL,
    status TEXT NOT NULL, submitted_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
    attempt INTEGER NOT NULL DEFAULT 0, source TEXT, artifact TEXT, receipt TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS events(run TEXT, attempt INTEGER, at TEXT, phase TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS run_events ON events(run);
CREATE INDEX IF NOT EXISTS run_status ON runs(status, seq);
CREATE INDEX IF NOT EXISTS project_runs ON runs(project, seq);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def read_selection(config):
    root = Path(config["root"])
    files = {}
    total = 0
    for name in config["files"]:
        parts = Path(safe_name(name)).parts
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            data_fd = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
            with os.fdopen(data_fd, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("Select ordinary files only")
                data = stream.read(49153 - total)
                total += len(data)
                if total > 49152:
                    raise ValueError("Selected inputs exceed the 48 KiB prototype limit")
            files[name] = base64.b64encode(data).decode()
        finally:
            os.close(fd)
    manifest = {name: digest(base64.b64decode(data)) for name, data in files.items()}
    return digest(encoded(manifest)), files


def connect(home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(home / "controller.sqlite", timeout=15, isolation_level="IMMEDIATE")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def register(db, name, config):
    snapshot, files = read_selection(config)
    with db:
        save_project(db, name, config)
    return {"project": name, "snapshot": snapshot, "files": list(files), "auto": config["auto"]}


def save_project(db, name, config):
    db.execute("INSERT INTO projects(name,config) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET config=excluded.config",
               (name, json.dumps(config)))


def submission_definition(name, config, snapshot, explicit=False):
    kind = "check" if explicit or config["auto"] else "sync"
    return kind, digest(encoded([name, config, snapshot, kind]))


def config_digest(name, config):
    return digest(encoded([name, config]))


def projects(db):
    result = []
    for row in db.execute("SELECT * FROM projects ORDER BY name"):
        config = json.loads(row["config"])
        result.append({**dict(row), "config": config, "config_digest": config_digest(row["name"], config)})
    return result


def registered_config(db, name, expected_config):
    row = db.execute("SELECT config FROM projects WHERE name=?", (name,)).fetchone()
    if row is None:
        raise ValueError("Unknown project")
    config = json.loads(row[0])
    if expected_config is not None and config_digest(name, config) != expected_config:
        raise ValueError("Project settings changed. Choose the project again.")
    return config


def submit(db, name, key, explicit, *, config=None, confirmation=None, expected_config=None):
    if confirmation is None:
        config = registered_config(db, name, expected_config)
    try:
        snapshot, files = read_selection(config)
    except (ValueError, OSError) as error:
        if confirmation is None:
            raise
        raise ValueError(f"Cannot read the selected files. Run preview again before confirming. {error}") from error
    kind, definition = submission_definition(name, config, snapshot, explicit)
    receipt = {"snapshot": snapshot}
    if confirmation is not None:
        if definition != confirmation:
            raise ValueError("Selected files or project settings changed. Run preview again before confirming.")
        receipt.update(files=list(files), task=config["task"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        # A second client can change the project while this client reads the selected files.
        if expected_config is not None:
            registered_config(db, name, expected_config)
        if key is not None:
            previous = db.execute("SELECT id,definition FROM runs WHERE reqkey=?", (key,)).fetchone()
            if previous:
                if previous["definition"] != definition:
                    raise ValueError("Request key already identifies different inputs")
                return {"id": previous["id"], "duplicate": True, **receipt}
        if confirmation is not None:
            save_project(db, name, config)
        if key is None and not explicit:
            # Older databases identified automatic syncs by their request key.
            latest = db.execute("""SELECT r.id,r.seq,r.definition,r.snapshot,r.config
                                   FROM runs r LEFT JOIN latest_sync s ON s.project=r.project
                                   WHERE r.project=? AND (r.id=s.run OR r.reqkey='sync-' || r.definition)
                                   ORDER BY r.seq DESC LIMIT 1""", (name,)).fetchone()
            if latest and latest["definition"] == definition:
                # A manual recheck of those same inputs leaves the sync receipt current.
                changed = db.execute("""SELECT 1 FROM runs WHERE project=? AND seq>?
                                        AND (snapshot<>? OR config<>?) LIMIT 1""",
                                     (name, latest["seq"], latest["snapshot"], latest["config"])).fetchone()
                if not changed:
                    return {"id": latest["id"], "duplicate": True, **receipt}
        run = uuid4().hex
        db.execute("INSERT OR IGNORE INTO bundles VALUES(?,?)", (snapshot, json.dumps(files)))
        db.execute("""INSERT INTO runs(id,reqkey,definition,project,config,snapshot,kind,status,submitted_at)
                      VALUES(?,?,?,?,?,?,?,'queued',?)""",
                   (run, key if key is not None else str(uuid4()), definition, name, json.dumps(config), snapshot, kind, now()))
        if not explicit:
            db.execute("INSERT OR REPLACE INTO latest_sync VALUES(?,?)", (name, run))
    return {"id": run, "duplicate": False, **receipt}


def view(home, row, include_text=True):
    config = json.loads(row["config"])
    result = {k: row[k] for k in ("id", "project", "snapshot", "status", "attempt", "source", "artifact",
                                    "error", "submitted_at", "started_at", "finished_at", "kind")}
    result.update(sequence=row["seq"], task=config["task"], files=config["files"], root=config.get("root"), backend=config["backend"], result=None)
    if include_text and row["status"] == "ready" and row["kind"] == "check":
        try:
            data = (home / "results" / row["id"] / str(row["attempt"])).read_bytes()
            checksum = json.loads(row["receipt"])["sha256"]
            if config["backend"] == "local" and digest(Path(row["artifact"]).read_bytes()) != checksum:
                raise ValueError("Published result changed")
            if digest(data) != checksum:
                raise ValueError("Accepted result changed")
            result["result"] = data.decode()
        except (OSError, ValueError) as error:
            result.update(status="invalid", error=f"Cannot verify accepted result: {error}")
    return result


def fence(db, run, attempt, status, error=None, artifact=None, receipt=None):
    with db:
        count = db.execute("""UPDATE runs SET status=?,error=?,artifact=?,receipt=?,finished_at=?
                       WHERE id=? AND attempt=? AND status='running'""",
                       (status, error, artifact, json.dumps(receipt), now(), run, attempt)).rowcount
        if count:
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (run, attempt, now(), status, error))
    return count == 1


def work_one(db, home):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM runs WHERE status='queued' ORDER BY seq LIMIT 1").fetchone()
        if not row:
            return None
        run, attempt = row["id"], row["attempt"] + 1
        db.execute("UPDATE runs SET status='running',attempt=?,started_at=?,finished_at=NULL,error=NULL WHERE id=?",
                   (attempt, now(), run))
        db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (run, attempt, now(), "running", None))
    config = json.loads(row["config"])
    backend = Backend(config, home)
    location = f"{run}/{attempt}"
    source = backend.source(location)
    expected = {"snapshot": row["snapshot"]}
    phase = "stage"
    try:
        files = json.loads(db.execute("SELECT files FROM bundles WHERE hash=?", (row["snapshot"],)).fetchone()[0])
        if backend.call("stage", location, {"files": files}) != expected:
            raise ValueError("Published snapshot differs from submission")
        verified = backend.call("verify", location, expected)
        if verified != {**expected, "files": sorted(config["files"])}:
            raise ValueError("Fresh worker could not verify snapshot")
        with db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("UPDATE runs SET source=? WHERE id=? AND attempt=? AND status='running'",
                                 (source, run, attempt)).rowcount
            if not changed:
                return run
            # The attempt fence above owns this run's revision. A retry can refresh
            # its source, but an older revision cannot replace a newer one.
            db.execute("""UPDATE projects SET accepted_source=?,accepted_snapshot=?,accepted_seq=?
                          WHERE name=? AND accepted_seq<=?""",
                       (source, row["snapshot"], row["seq"], row["project"], row["seq"]))
        if row["kind"] == "sync":
            fence(db, run, attempt, "ready")
            return run
        phase = "check"
        with db:
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (run, attempt, now(), "worker-start", source))
        receipt = backend.call("check", location, {**expected, "config": {
            k: config[k] for k in ("check", "args", "output")}})
        if "failure" in receipt:
            fence(db, run, attempt, "failed", receipt["failure"])
            return run
        phase = "verify result"
        reopened = backend.call("read", location, {**expected, "receipt": receipt})
        data = reopened["text"].encode()
        if not data.strip() or receipt != {**expected, "sha256": digest(data), "size": len(data)}:
            raise ValueError("Reopened result did not pass its declared validator")
        atomic(home / "results" / run / str(attempt), data)
        fence(db, run, attempt, "ready", artifact=source + "/result.txt", receipt=receipt)
    except Exception as error:
        # Once a command has been sent, an absent acknowledgement permits external effects.
        status = "unknown" if phase in {"check", "verify result"} else "failed"
        message = str(error) if isinstance(error, (ValueError, OSError, ImportError)) else type(error).__name__
        fence(db, run, attempt, status, f"{phase}: {message}"[:1500])
    return run


def reconcile(db, run, *, confirmed):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT status FROM runs WHERE id=?", (run,)).fetchone()
        if not row or row[0] not in {"failed", "unknown"}:
            raise ValueError("Only a failed or unknown run can be retried")
        if row[0] == "unknown" and not confirmed:
            raise ValueError("Review external effects before retrying; pass --reconciled after review")
        db.execute("""UPDATE runs SET status='queued',source=NULL,artifact=NULL,receipt=NULL,error=NULL,finished_at=NULL
                      WHERE id=? AND status=?""", (run, row[0]))
    return {"id": run, "status": "queued"}
