"""One bounded comparison, one rule change, one revision on a temporary Archil Disk prefix.

Operator grants are local, short-lived and pinned to an exact plan. A grant is
consumed even if the first network connection fails. Only use a dedicated prefix
with trusted writers. There is no automatic retry of a remote operation.
"""

import argparse
from contextlib import closing, contextmanager
import fcntl
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from uuid import uuid4

HERE = Path(__file__).resolve().parent
if sys.flags.isolated:
    sys.path.insert(0, str(HERE))
from comparison_store import checked_id, encode, now, publish, read, require, sha
from experiment_disk import Vault
from experiment_transport import call, prerequisites, read_at

REGION = "aws-us-east-1"
ENDPOINT = "https://s3.green.us-east-1.aws.prod.archil.com"
# One dollar total reserved across the three phases. Serverless only.
MAX_CALLS = 11
MAX_STAGE = 64 << 20
MAX_DOWNLOAD = 2 << 30
MAX_OUTPUT = 32 << 20
TOOLS = ("comparison_task.py", "comparison_runner.py")


def folder():
    location = os.getenv("SIDEWORK_COMPARISON_RELEASE", "")
    root = Path(location)
    require(
        root.is_absolute() and root.resolve() == root,
        "Choose an absolute, private comparison release folder first",
    )
    return root


def binding(root):
    file_info = root.stat()
    return sha(encode([str(root), file_info.st_dev, file_info.st_ino]))


def init(dest):
    require(
        set(dest) == {"region", "disk", "name"}
        and dest["region"] == REGION
        and re.fullmatch("dsk-[a-f0-9]{16}", dest["disk"])
        and dest["name"],
        "Check the approved Disk",
    )
    root = folder()
    root.mkdir(mode=0o700)
    doc = dict(
        target=dest,
        directory=binding(root),
        prefix="sidework-compare/" + uuid4().hex,
        expires=int(time.time()) + 3 * 3600,
    )
    publish(root / "scope.json", encode(doc))
    with closing(sqlite3.connect(root / "budget.db")) as db, db:
        db.execute("CREATE TABLE ledger (data BLOB NOT NULL)")
        db.execute(
            "INSERT INTO ledger VALUES(?)",
            (
                encode(
                    dict(
                        scope=sha(encode(doc)),
                        grants={},
                        claimed={},
                        jobs={},
                        objects={},
                        download=0,
                        closed=False,
                    )
                ),
            ),
        )


class Ledger:
    manifest = {"spec": {"compute": {"timeout_seconds": 285}}}

    def __init__(self):
        self.root = folder()
        info = self.root.stat()
        require(
            info.st_uid == os.getuid() and not info.st_mode & 0o077,
            "Private operator directory required",
        )
        self.doc = json.loads(read(self.root / "scope.json", 4096))
        require(
            self.doc.get("directory") == binding(self.root), "Return to the original operator folder"
        )
        self.operations = ()

    @contextmanager
    def lock(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("A comparison operator is still active") from None
            yield
        finally:
            os.close(fd)

    @contextmanager
    def update(self):
        path = self.root / "budget.db"
        require(path.resolve() == path, "Changed operator database")
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            raw = db.execute("SELECT data FROM ledger").fetchone()[0]
            state = json.loads(raw)
            require(state["scope"] == sha(encode(self.doc)), "Disk reservation changed")
            yield state
            data = encode(state)
            if data != raw:
                db.execute("UPDATE ledger SET data=?", (data,))

    def read(self):
        with self.update() as state:
            return state

    def fresh(self, state):
        require(
            not state["closed"] and self.doc["expires"] > time.time(),
            "Comparison release closed or expired",
        )

    def arm(self, phase, digest, rule=None):
        checked_id(digest, 64)
        require(
            (phase == "regrade") == bool(rule) and phase in ("compare", "regrade", "revise"),
            "Select a valid phase and rule",
        )
        with self.lock(), self.update() as state:
            self.fresh(state)
            require(phase not in state["grants"], "Grant already issued")
            state["grants"][phase] = dict(digest=digest, rule=rule, time=now())

    def export(self, size):
        with self.update() as state:
            state["download"] += size
            require(0 <= size and state["download"] <= MAX_DOWNLOAD, "Readback budget exhausted")

    def intent(self, name):
        with self.update() as state:
            self.fresh(state)
            jobs = state["jobs"]
            require(
                name in self.operations and name not in jobs and len(jobs) < MAX_CALLS,
                "Unapproved or repeated attempt",
            )
            jobs[name] = dict(state="reserved", reserved=now())

    def record(self, name, status, **data):
        with self.update() as state:
            job = state["jobs"][name]
            require(job["state"] in ("reserved", "running"), "Attempt already ended")
            job.update(state=status, **{status: now()}, **data)

    def idle(self):
        require(
            all(j["state"] in ("completed", "failed") for j in self.read()["jobs"].values()),
            "Check outstanding workers before continuing",
        )


def preview(plan):
    ledger = Ledger()
    ledger.fresh(ledger.read())
    scripts = {
        name: sha(read(HERE / name))
        for name in (
            *TOOLS,
            "comparison_archil.py",
            "experiment_transport.py",
            "experiment_disk.py",
            "experiment_catalog.py",
        )
    }
    return dict(
        calls=3 if plan["parent"] else len(plan["config"]["candidates"]) + 1,
        cap_usd=1,
        scope=sha(encode(ledger.doc)),
        scripts=scripts,
        region=REGION,
    )


def check_grant(plan, run):
    """Check before queuing. The detached worker must claim again under the lock."""
    ledger = Ledger()
    with ledger.lock():
        claim(ledger, plan, run, check_only=True)


def claim(ledger, plan, run, rule=None, *, check_only=False):
    require(preview(plan) == plan["cloud"], "Archil plan changed")
    phase = "regrade" if rule else "revise" if plan["parent"] else "compare"
    digest = sha(encode(plan))
    ledger.idle()
    with ledger.update() as state:
        ledger.fresh(state)
        grant = state["grants"].get(phase)
        require(
            grant and grant["digest"] == digest and grant["rule"] == rule,
            "Ask the operator to arm this exact preview",
        )
        require(phase not in state["claimed"], "Approval consumed. No remote retry.")
        if phase != "compare":
            parent = state["claimed"].get("compare")
            require(
                parent and parent["run"] == (plan["parent"] if phase == "revise" else run),
                "Wrong parent run",
            )
        if rule:
            require(
                not plan["parent"] and rule in plan["config"]["rules"] and rule != plan["rule"],
                "Choose a different rule on the original",
            )
            ledger.operations = ("regrade",)
        elif phase == "revise":
            ledger.operations = ("producer-pair", "producer-revision", "review")
        else:
            ledger.operations = tuple(
                "producer-" + str(i) for i in range(len(plan["config"]["candidates"]))
            ) + ("verify",)
        if not check_only:
            state["claimed"][phase] = dict(run=checked_id(run), at=now(), digest=digest)


@contextmanager
def session(plan, run, rule=None):
    ledger = Ledger()
    with ledger.lock():
        claim(ledger, plan, run, rule)
        with target(ledger) as disk:
            yield Remote(ledger, disk, plan, rule)


class Disk:
    """Conditional upload, bounded streaming reads, no redirects or automatic resends."""

    def __init__(self, client, disk, ledger, http):
        self.client, self.disk, self.ledger, self.http = client, disk, ledger, http
        self.vault = Vault(disk, ledger)

    def inventory(self):
        self.ledger.export(524288)
        objects, pending = self.vault.inventory()
        require(not pending, "Active uploads found")
        return objects

    def request(self, verb, name, size, statuses, **kwargs):
        self.ledger.export(size)
        url = f"{ENDPOINT}/{self.disk.id}/{self.vault.key(name)}"
        with self.http.stream(verb, url, **kwargs) as response:
            require(response.status_code in statuses, "Object request was not confirmed")
            result = bytearray()
            for block in response.iter_raw(65536):
                require(len(result) + len(block) <= size, "Oversize Disk object")
                result.extend(block)
        return bytes(result)

    def put(self, name, data):
        self.request(
            "PUT",
            name,
            65536,
            (200, 201, 204),
            content=data,
            headers={"If-None-Match": "*", "Content-Type": "application/octet-stream"},
        )

    def get(self, name, size):
        return self.request("GET", name, size, (200,))

    def delete(self, name):
        self.request("DELETE", name, 65536, (200, 204))

    def dispatch(self, operation, spec, paths):
        import comparison_task

        return call(
            self.client, self.disk, self.ledger, operation, comparison_task.command(spec), paths
        )


@contextmanager
def target(ledger):
    from archil import Archil
    import httpx

    destination = ledger.doc["target"]
    require(
        destination["region"] == REGION and re.fullmatch("dsk-[a-f0-9]{16}", destination["disk"]),
        "Unexpected destination",
    )
    ledger.export(65536)
    auth = read_at(None, str(prerequisites()), 8192).decode().strip()
    require(auth and not any(c.isspace() for c in auth), "Check job credential")
    with Archil(api_key=auth, region=REGION, timeout=310, max_throttle_wait=0) as api:
        disk = api.disks.get(destination["disk"])
        require(
            disk.id == destination["disk"]
            and disk.name == destination["name"]
            and disk.status == "available"
            and REGION in (disk.region, disk.provider + "-" + disk.region),
            "Disk unavailable",
        )
        with httpx.Client(
            headers={"Authorization": "Bearer " + auth, "Accept-Encoding": "identity"},
            trust_env=False,
            follow_redirects=False,
            timeout=60,
        ) as http:
            yield Disk(api, disk, ledger, http)


def grade_hash(value):
    return sha(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    )


def checked_read(disk, path, meta):
    data = disk.get(path, meta["size"])
    require(len(data) == meta["size"] and sha(data) == meta["sha256"], "Disk contents changed")
    return data


class Remote:
    def __init__(self, ledger, disk, plan, rule=None):
        self.ledger, self.disk, self.plan, self.regrade = ledger, disk, plan, rule
        self.cfg = plan["config"]
        self.slots = [item["id"] for item in self.cfg["candidates"]]
        self.inputs = plan["hashes"][self.cfg["cases"]]
        self.changed = plan.get("changed")

    def confirm_inventory(self):
        state = self.ledger.read()
        require(
            self.disk.inventory() == {k: m["size"] for k, m in state["objects"].items()},
            "Unexpected Disk inventory",
        )

    def stage(self, files):
        with self.ledger.update() as state:
            self.ledger.fresh(state)
            objects = state["objects"]
            require(not objects.keys() & files.keys(), "File already assigned")
            require(
                sum(len(raw) for raw in files.values())
                + sum(m["size"] for m in objects.values() if m["source"] == "controller")
                <= MAX_STAGE,
                "Use less than 64 MiB of compressed files",
            )
            for path, data in files.items():
                objects[path] = dict(size=len(data), sha256=sha(data), source="controller")
        for path, data in files.items():
            self.disk.put(path, data)
            checked_read(self.disk, path, self.ledger.read()["objects"][path])
        self.confirm_inventory()

    def prepare(self, files, todo):
        self.confirm_inventory()
        require(
            [j["id"] for j in todo] == ([self.changed] if self.changed else self.slots),
            "Wrong upload set",
        )
        require(all(sha(files[k]) == v for k, v in self.plan["hashes"].items()), "Snapshot changed")
        if self.changed:
            self.stage(
                {
                    "revision/candidate.py": files[todo[0]["file"]],
                    "pair/ready": b"ready",
                    "revised/ready": b"ready",
                }
            )
            return
        data = {"tool/" + name: read(HERE / name) for name in TOOLS}
        require(
            all(sha(data["tool/" + name]) == self.plan["cloud"]["scripts"][name] for name in TOOLS),
            "Worker changed",
        )
        data["input/cases.json.gz"] = gzip.compress(files[self.cfg["cases"]], compresslevel=3, mtime=0)
        data["audit/labels.json.gz"] = gzip.compress(
            files[self.cfg["references"]], compresslevel=3, mtime=0
        )
        data["audit/grade.py"] = files[self.cfg["grader"]]
        for i, job in enumerate(todo):
            data[f"code{i}/candidate.py"] = files[job["file"]]
            data[f"out{i}/ready"] = b"ready"
        self.stage(data)

    def invoke(self, op, spec, paths, fields):
        with self.ledger.update() as state:
            state.setdefault("mounts", {})[op] = dict(paths=paths, spec=spec)
        raw = self.disk.dispatch(op, spec, paths)
        result = json.loads(raw)
        require(
            set(result) == set(fields) | {"boot", "started_ns", "ended_ns"}
            and type(result["started_ns"]) is int
            and type(result["ended_ns"]) is int
            and 0 < result["started_ns"] <= result["ended_ns"],
            "Unexpected worker report",
        )
        key = checked_id(result["boot"], 64)
        with self.ledger.update() as state:
            boots = state.setdefault("boots", {})
            require(
                key not in boots and state["jobs"][op]["state"] == "completed",
                "Worker identity or exit missing",
            )
            boots[key] = op
        return result

    def produce(self, slot, code, inputs, pair):
        i = self.slots.index(slot)
        config = self.cfg["candidates"][i]
        require(sha(code) == self.plan["hashes"][config["file"]], "Candidate changed")
        require(
            self.changed == slot if self.changed else not pair, "Wrong implementation for this step"
        )
        if not pair:
            require(self.inputs == sha(inputs), "Case selection changed")
        output = ("pair" if pair else "revised") if self.changed else f"out{i}"
        paths = dict(
            tool="tool", input="input", code="revision" if self.changed else f"code{i}", output=output
        )
        spec = dict(
            action="run", input=self.inputs, code=sha(code), ids=self.plan["check_ids"] if pair else []
        )
        op = "producer-" + (("pair" if pair else "revision") if self.changed else str(i))
        response = self.invoke(op, spec, paths, ("sha256", "size"))
        path = output + "/result.json"
        size = response["size"]
        require(type(size) is int and 0 < size <= MAX_OUTPUT, "Invalid result size")
        meta = dict(size=size, sha256=checked_id(response["sha256"], 64), source=op)
        with self.ledger.update() as state:
            require(path not in state["objects"], "Repeated result")
            state["objects"][path] = meta
        return checked_read(self.disk, path, meta)

    def run(self, slot, code, inputs):
        return self.produce(slot, code, inputs, False)

    def check(self, slot, code, inputs):
        return self.produce(slot, code, inputs, True)

    def verify(self, raw, rule, scores):
        self.ledger.idle()
        self.confirm_inventory()
        require(
            self.slots == list(raw) and rule == (self.regrade or self.plan["rule"]),
            "Wrong verification inputs",
        )
        paths = dict(tool="tool", input="input", audit="audit")
        expected = {}
        results = {}
        objects = self.ledger.read()["objects"]
        for i, slot in enumerate(self.slots):
            key = f"r{i}"
            paths[key] = "revised" if slot == self.changed else f"out{i}"
            results[key] = sha(raw[slot])
            require(
                objects[paths[key] + "/result.json"]["sha256"] == results[key], "Wrong result for slot"
            )
            expected[key] = grade_hash(scores[slot])
        spec = dict(
            action="verify",
            input=self.inputs,
            labels=self.plan["hashes"][self.cfg["references"]],
            grader=self.plan["hashes"][self.cfg["grader"]],
            rule=rule,
            outputs=results,
        )
        op = "regrade" if self.regrade else ("review" if self.changed else "verify")
        report = self.invoke(op, spec, paths, ("grades",))
        require(report["grades"] == expected, "Independent grade mismatch")
        state = self.ledger.read()
        jobs = {
            name: dict(
                state=row["state"],
                exit=row["exit"],
                started=row["running"],
                finished=row["completed"],
                **json.loads(row["output"]),
            )
            for name, row in state["jobs"].items()
        }
        return dict(
            verifier=op,
            jobs=jobs,
            case_sha256=self.inputs,
            scope=state["scope"],
            staged_bytes=sum(m["size"] for m in objects.values() if m["source"] == "controller"),
            transferred_limit=state["download"],
            uploads={k: m["sha256"] for k, m in objects.items() if m["source"] == "controller"},
        )


def cleanup(ledger, disk):
    """Only delete checked objects under the exclusive prefix after terminal exits."""
    ledger.idle()
    with ledger.update() as state:
        state["closed"] = True
        state.setdefault("closed_at", now())
    objects = state["objects"]
    current = disk.inventory()
    require(current.keys() <= objects.keys(), "Unrecognized files in the release")
    for path, size in current.items():
        require(objects[path]["size"] == size, "Size changed before cleanup")
        checked_read(disk, path, objects[path])
    for path in sorted(current):
        # Disk deletes by key. Recheck immediately and require exclusive writers.
        checked_read(disk, path, objects[path])
        disk.delete(path)
    for i in range(2):
        require(not disk.inventory(), "Check pending cleanup")
        with ledger.update() as state:
            state.setdefault("empty_at", []).append(now())


def cli():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    new = actions.add_parser("init", allow_abbrev=False)
    new.add_argument("destination", type=Path)
    new.add_argument("--reserve-usd", required=True, choices=["1"])
    arm = actions.add_parser("arm", allow_abbrev=False)
    arm.add_argument("phase", choices=["compare", "regrade", "revise"])
    arm.add_argument("digest")
    arm.add_argument("--rule")
    actions.add_parser("status")
    clean = actions.add_parser("cleanup", allow_abbrev=False)
    clean.add_argument("--scope", required=True)
    args = parser.parse_args()
    if args.action == "init":
        init(json.loads(read(args.destination.absolute(), 4096)))
    ledger = Ledger()
    if args.action == "arm":
        ledger.arm(args.phase, args.digest, args.rule)
    if args.action == "cleanup":
        with ledger.lock():
            require(args.scope == ledger.read()["scope"], "Confirm the exact release")
            ledger.idle()
            with target(ledger) as disk:
                cleanup(ledger, disk)
    print(json.dumps(ledger.read(), ensure_ascii=True))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        cli()
    except Exception as exc:
        sys.exit(
            str(exc)
            if type(exc) is ValueError
            else "Review the comparison release, operator setup and Disk access"
        )
