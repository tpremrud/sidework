"""A single-machine comparison library. Only publish complete, checked files."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def directory():
    default = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "sidework"
    return Path(os.environ.get("SIDEWORK_DATA_DIR", default)).expanduser().resolve() / "comparisons"


def mkdir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.is_dir() and path.resolve() == path, "Check the comparison folder")


def read(path, limit=256 << 20):
    try:
        require(path.parent.resolve() == path.parent, "Unexpected file location")
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(fd)
            require(
                stat.S_ISREG(info.st_mode) and info.st_size <= limit, "Check the file size and type"
            )
            data = f.read(limit + 1)
            require(len(data) == info.st_size, "File changed during read")
            return data
    except OSError:
        raise ValueError("File unavailable. Restore the original bytes and retry.") from None


def publish(path, data):
    """A verified, existing copy is reusable. Never replace a conflicting file."""
    mkdir(path.parent)
    if not path.exists():
        fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                pass
        finally:
            os.unlink(temp)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    require(read(path) == data, "Conflicting comparison file. Original preserved.")


def checked_id(key, size=32):
    require(
        isinstance(key, str) and len(key) == size and re.fullmatch("[a-f0-9]+", key),
        "Invalid comparison identifier",
    )
    return key


def put(data):
    key = sha(data)
    publish(directory() / "objects" / key, data)
    return key


def get(key):
    data = read(directory() / "objects" / checked_id(key, 64))
    require(sha(data) == key, "Evidence changed. Restore the original bytes to reopen.")
    return data


def database(create=False):
    root = directory()
    path = root / "index.sqlite3"
    require(path.resolve() == path, "Unexpected comparison location")
    if create:
        mkdir(root)
    elif not path.is_file():
        raise ValueError("No saved comparisons")
    db = sqlite3.connect(path.as_uri() + ("?mode=rwc" if create else "?mode=ro"), timeout=10, uri=True)
    db.row_factory = sqlite3.Row
    if create:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(
                id TEXT PRIMARY KEY, request TEXT UNIQUE NOT NULL, plan TEXT NOT NULL,
                snapshot TEXT NOT NULL, created TEXT NOT NULL, status TEXT NOT NULL,
                blocker TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS outputs(
                run TEXT, slot TEXT, hash TEXT, PRIMARY KEY(run,slot));
            CREATE TABLE IF NOT EXISTS grades(
                run TEXT, rule TEXT, hash TEXT NOT NULL, PRIMARY KEY(run,rule));
            CREATE TABLE IF NOT EXISTS events(
                run TEXT, at TEXT, kind TEXT, data TEXT);
        """)
    return db


def event(db, run, kind, **fields):
    db.execute("INSERT INTO events VALUES(?,?,?,?)", (run, now(), kind, encode(fields)))


def lookup(db, run):
    record = db.execute("SELECT * FROM runs WHERE id=?", (checked_id(run),)).fetchone()
    require(record, "Unknown comparison")
    return record, json.loads(get(record["snapshot"]))


def outputs(db, run):
    return dict(db.execute("SELECT slot,hash FROM outputs WHERE run=?", (run,)))


def lock(run):
    folder = directory() / "locks"
    mkdir(folder)
    fd = os.open(folder / checked_id(run), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        os.close(fd)
        raise
    return fd


@contextmanager
def exclusive(run):
    try:
        fd = lock(run)
    except BlockingIOError:
        raise ValueError("Comparison is busy") from None
    try:
        yield fd
    finally:
        os.close(fd)


def status(record):
    if record["status"] == "running":
        try:
            with exclusive(record["id"]):
                return "interrupted"
        except ValueError:
            return "running"
    return record["status"]
