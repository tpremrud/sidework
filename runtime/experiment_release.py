"""One externally approved, single-use Archil reservation, independent of the selected data library."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

from experiment_catalog import CAP, parse_cost
from experiment_plan import fields, read_at, require, unique_fields
from store import now
from worker import digest, encoded


def target_digest():
    region, disk = os.environ.get("ARCHIL_REGION"), os.environ.get("SIDEWORK_ARCHIL_DISK_ID")
    require(region and disk and not os.environ.get("ARCHIL_API_KEY"), "Check the approved region and job Disk")
    return digest(encoded([region, disk]))


def private(path, folder=False):
    s = path.lstat()
    expected = stat.S_ISDIR(s.st_mode) if folder else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    require(expected and s.st_uid == os.getuid() and not s.st_mode & 0o077,
            "Use owner-only reservation files and directory")


def read_private(path):
    private(path)
    return json.loads(read_at(None, str(path), 512 * 1024), object_pairs_hook=unique_fields)


def expires(value):
    require(isinstance(value, str), "Check reservation expiry")
    try:
        until = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Check reservation expiry") from None
    require(until.tzinfo is not None, "Include the reservation time zone")
    return until


class Release:
    def __init__(self, manifest, *, cleanup=False):
        filename = os.environ.get("SIDEWORK_EXPERIMENT_RELEASE")
        require(filename, "Needs a staged Archil reservation")
        path = Path(filename)
        require(path.is_absolute() and path.name == "release.json" and path.resolve() == path
                and not path.is_relative_to(Path(manifest["reads"][0]).parent), "Check the external reservation")
        self.root = path.parent
        self.path = path
        self.ledger = self.root / "ledger.json"
        private(self.root, folder=True)
        self.manifest = manifest
        self.doc = doc = read_private(path)
        fields(doc, "version plan prefix alias target disk_name region max_cost_usd expires_at limits "
                    "checkpoint_after_save", "the reservation")
        require(type(doc["version"]) is int and doc["version"] == 1 and type(doc["checkpoint_after_save"]) is bool
                and isinstance(doc["prefix"], str) and re.fullmatch("[a-z][a-z0-9-]{11,79}", doc["prefix"])
                and isinstance(doc["disk_name"], str) and bool(doc["disk_name"]), "Check the reservation")
        require(manifest["spec"]["compute"]["backend"] == "archil-exec" and doc["plan"] == manifest["digest"]
                and doc["alias"] == manifest["spec"]["dataset"]["disk"], "Wrong plan for this reservation")
        require(doc["target"] == target_digest() and doc["region"] == os.environ["ARCHIL_REGION"],
                "Archil target changed. Review the reservation")
        require(parse_cost(manifest["cost_usd"]) <= parse_cost(doc["max_cost_usd"])
                and encoded(doc["limits"]) == encoded(CAP) == encoded(manifest["limits"]),
                "The plan exceeds the reservation")
        self.until = expires(doc["expires_at"])
        self.binding = digest(encoded(doc))
        self.cleanup = cleanup
        self.queue = None
        if not cleanup:
            self.fresh()

    def fresh(self):
        require(not self.cleanup and datetime.now(timezone.utc) < self.until, "Archil reservation expired")
        require(self.doc["target"] == target_digest() and digest(encoded(read_private(self.path))) == self.binding,
                "Reservation changed")

    def read(self):
        state = read_private(self.ledger)
        require(state["binding"] == self.binding, "Wrong reservation ledger")
        return state

    @contextmanager
    def update(self, *, create=False):
        # A separate lock remains stable across atomic ledger replacements.
        lock = self.root / "ledger.lock"
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            private(lock)
            if create:
                require(not os.path.lexists(self.ledger) and os.fstat(fd).st_size == 0, "Reservation already used")
                # Losing a ledger must never reopen authorization for a second paid batch.
                handle.write(self.binding.encode())
                handle.flush()
                os.fsync(fd)
                state = {"binding": self.binding, "phase": "staging", "created": now(), "calls": {},
                         "exports": 0, "objects": {}, "uploads": {}}
            else:
                require(handle.read() == self.binding.encode(), "Check reservation lock")
                state = self.read()
            yield state
            temp = self.root / ("ledger-" + uuid4().hex)
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(encoded(state))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.ledger)
            folder = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)

    def initialize(self):
        self.fresh()
        with self.update(create=True):
            pass

    def transition(self, old, new):
        with self.update() as state:
            require(state["phase"] == old, "Reservation phase changed")
            state["phase"] = new

    @contextmanager
    def registering(self, home, key):
        """Commit the queue before claiming the grant. No paid operation can run in this window."""
        self.fresh()
        require(re.fullmatch("[0-9a-f]{32}", key), "Use a fresh confirmation")
        binding = digest(encoded([str(home.resolve()), key]))
        with self.update() as state:
            self.consistent(state)
            if state["phase"] == "ready":
                run = digest(encoded([self.binding, binding]))[:32]
                state.update(phase="claimed", run=run, confirmation=binding,
                             library=digest(str(home.resolve()).encode()))
                yield run, True
                return
            require(state.get("confirmation") == binding, "Reservation unavailable or already used")
            run = state["run"]
        # Release the ledger lock before reading a queue that might already be dispatching.
        yield run, False

    def claim(self, home, key, *, expected=None):
        with self.registering(home, key) as (run, _):
            require(expected is None or run == expected, "Check the original reservation")
            return run

    def bound(self, home, run):
        state = self.read()
        require(state.get("run") == run and state.get("library") == digest(str(home.resolve()).encode())
                and state["phase"] in ("claimed", "verified"), "Check the reservation and the selected run")

    @contextmanager
    def scheduling(self):
        # Serialize a paid intent with cancellation in the controller database.
        if self.queue is None:
            yield
            return
        from experiment_store import database, get_run
        home, run = self.queue
        with database(home, create=True) as db, db:
            db.execute("BEGIN IMMEDIATE")
            require(not get_run(db, run)["canceled"], "Experiment canceled")
            yield

    def consistent(self, state):
        marks = {p.name.removeprefix("sent-") for p in self.root.glob("sent-*")}
        require(marks == set(state["calls"]), "Check the original dispatch records")

    def incident(self, name):
        call = self.read()["calls"][name]
        return digest(encoded([self.binding, name, call]))

    def intent(self, operation):
        self.fresh()
        with self.scheduling(), self.update() as state:
            self.consistent(state)
            allowed = {"producer-" + str(i) for i in range(self.manifest["jobs"])}
            allowed.update("verify-" + str(i) for i in range(len(self.manifest["case_ids"])))
            allowed.add("confirm-receipt")
            if operation.endswith("-readback"):
                original = operation.removesuffix("-readback")
                require(original in allowed and not original.startswith("producer-")
                        and state["calls"].get(original, {}).get("status") == "expired-read"
                        and len(state["calls"]) + 1 < CAP["max_exec"], "Readback is not authorized")
                allowed.add(operation)
            phase = state["phase"]
            require((phase == "staging" and operation == "stage") or (phase == "claimed" and operation in allowed),
                    "Operation outside the approved run")
            calls = state["calls"]
            require(operation not in calls and len(calls) < CAP["max_exec"]
                    and 2 * (len(calls) + 1) <= CAP["max_units"], "Call reserved already or limit reached")
            # This exclusive file survives rollback of the replaceable ledger. A lost write fails closed.
            path = self.root / ("sent-" + operation)
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as marker:
                marker.write(self.binding.encode())
                marker.flush()
                os.fsync(marker.fileno())
            calls[operation] = {"status": "sending", "submitted": now()}

    def record(self, operation, status, **data):
        with self.update() as state:
            call = state["calls"][operation]
            require(call["status"] in ("sending", "running") and status in ("running", "completed", "failed", "unknown"),
                    "Cannot replace a recorded outcome")
            stamp = "started" if status == "running" else "returned"
            call.update(status=status, **{stamp: now()}, **data)

    def ensure_stopped(self):
        with self.update() as state:
            self.consistent(state)
            require(all(c["status"] in ("completed", "failed", "expired-read") for c in state["calls"].values()),
                    "Check the prior call before continuing")

    def export(self, size):
        with self.update() as state:
            state["exports"] += size
            require(0 <= size and state["exports"] <= CAP["max_export_bytes"], "Readback exceeds the transfer budget")
