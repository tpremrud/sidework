"""Staging, bounded readback and cleanup confined to an unused, assigned Disk prefix."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import os
import re

from experiment_catalog import CAP
from experiment_plan import require
from worker import digest

BLOCK = 32 * 1024 * 1024
ANSWER_LIMIT = 65536
RECEIPT = "receipt/verified.json"


class Vault:
    def __init__(self, disk, release):
        self.disk = disk
        self.release = release
        self.prefix = release.doc["prefix"] + "/"

    @contextmanager
    def session(self):
        """Cleanup cannot race the controller or another operator on this Mac."""
        fd = os.open(self.release.root / "session.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Archil experiment is busy") from None
            yield

    def key(self, name):
        require(all(re.fullmatch("[a-zA-Z0-9_-][a-zA-Z0-9._-]*", part) for part in name.split("/")),
                "Invalid experiment file")
        return self.prefix + name

    def inventory(self):
        page = self.disk.list_objects(self.prefix, recursive=True, limit=128)
        uploads = self.disk.multipart.list_uploads(prefix=self.prefix, max_uploads=32)
        require(not page.is_truncated and not uploads.is_truncated and not uploads.common_prefixes
                and not page.common_prefixes, "Unexpected Disk listing")
        objects = {}
        for item in page.objects:
            name = item.key.removeprefix(self.prefix)
            require(self.key(name) == item.key and name not in objects, "Check Disk namespace")
            objects[name] = item.size
        pending = {}
        for item in uploads.uploads:
            name = item.key.removeprefix(self.prefix)
            require(self.key(name) == item.key and name not in pending, "Check pending uploads")
            pending[name] = item.upload_id
        return objects, pending

    def start(self):
        require(self.inventory() == ({}, {}), "Choose an unused Archil prefix")
        self.release.initialize()

    def reserve(self, name, size, sha=None):
        self.key(name)
        self.release.fresh()
        with self.release.update() as state:
            require(state["phase"] in ("staging", "claimed"), "Cannot add files in this phase")
            objects = state["objects"]
            if name in objects:
                old = objects[name]
                require(old["max"] == size and old["sha"] == sha, "Cannot replace an assigned file")
                return False
            require(size > 0 and sum(item["max"] for item in objects.values()) + size <= CAP["max_bytes"],
                    "Exceeds the allocated storage")
            require(self.disk.head_object(self.key(name)) is None, "Unexpected file at the output path")
            objects[name] = {"max": size, "sha": sha}
            return True

    def mark(self, name):
        head = self.disk.head_object(self.key(name))
        with self.release.update() as state:
            spec = state["objects"][name]
            require(head and head.size == spec["max"], "Incorrect staged size")
            spec["etag"] = head.etag

    def put(self, name, data):
        require(len(data) <= CAP["keep_bytes"], "Oversized experiment file")
        new = self.reserve(name, len(data), digest(data))
        if new or "etag" not in self.release.read()["objects"][name]:
            # A crash can separate a durable reservation from an idempotent small-object write.
            if new or self.disk.head_object(self.key(name)) is None:
                self.disk.put_object(self.key(name), data)
            self.mark(name)
        require(self.read(name) == data, "Staged file changed")

    def read(self, name):
        key = self.key(name)
        spec = self.release.read()["objects"][name]
        head = self.disk.head_object(key)
        require(head and 0 < head.size <= spec["max"] <= CAP["keep_bytes"], "Missing or oversized output")
        self.release.export(head.size)
        data = self.disk.get_object(key)
        require(len(data) == head.size and (not spec["sha"] or digest(data) == spec["sha"]), "Disk bytes changed")
        return data

    def upload(self, name, file, size, sha):
        require(self.reserve(name, size, sha), "Asset upload already attempted")
        key = self.key(name)
        service = self.disk.multipart
        token = service.create(key).upload_id
        with self.release.update() as state:
            state["uploads"][name] = token

        def upload(index):
            with file.open("rb") as f:
                f.seek(index * BLOCK)
                data = f.read(min(BLOCK, size - index * BLOCK))
                require(len(data) == min(BLOCK, size - index * BLOCK), "Asset size changed")
            return service.upload_part(key, token, index + 1, data)

        try:
            with ThreadPoolExecutor(4) as pool:
                parts = list(pool.map(upload, range((size + BLOCK - 1) // BLOCK)))
            service.complete(key, token, parts)
        except BaseException:
            if self.disk.head_object(key) is None:
                service.abort(key, token)
            raise
        self.mark(name)
        with self.release.update() as state:
            state["uploads"].pop(name)

    def pin_worker_output(self, folder, checksum, size):
        """Record both identities only after verifying the assigned answer and its final seal."""
        files = {folder + "/answer.json": (checksum, size),
                 folder + "/finished.sha256": (digest(checksum.encode()), 64)}
        heads = {name: self.disk.head_object(self.key(name)) for name in files}
        with self.release.update() as state:
            for name, (sha, length) in files.items():
                spec = state["objects"][name]
                head = heads[name]
                require(head and head.size == length <= spec["max"] and spec["sha"] in (None, sha)
                        and spec.get("etag", head.etag) == head.etag, "Worker output changed")
                spec.update(sha=sha, etag=head.etag)

    def check_identity(self, name, size, spec):
        small = spec["max"] <= CAP["keep_bytes"]
        require(spec["sha"] and (small or spec.get("etag")), "Cannot remove an unverified file")
        head = self.disk.head_object(self.key(name))
        require(head and size == head.size <= spec["max"] and (not spec.get("etag") or spec["etag"] == head.etag),
                "File identity changed before cleanup")
        if small:
            self.read(name)  # Verify the bytes even when metadata is stale.

    def clean(self, keep=False):
        with self.session():
            return self._clean(keep)

    def _clean(self, keep):
        self.release.ensure_stopped()
        state = self.release.read()
        objects, uploads = self.inventory()
        require(all(state["uploads"].get(k) == v for k, v in uploads.items()), "Unrecognized unfinished upload")
        require(objects.keys() <= state["objects"].keys(), "Unrecognized file in the assigned prefix")
        retained = {}
        if keep:
            require(state["phase"] in ("verified", "retained") and RECEIPT in objects,
                    "The receipt is not verified")
            retained[RECEIPT] = len(self.read(RECEIPT))
        for name, size in objects.items():
            self.check_identity(name, size, state["objects"][name])
        for name, token in uploads.items():
            self.disk.multipart.abort(self.key(name), token)
        for name in sorted(objects.keys() - retained.keys()):
            # The SDK has no conditional delete. Recheck under the exclusive session lock.
            self.check_identity(name, objects[name], state["objects"][name])
            self.disk.delete_object(self.key(name))
        require(self.inventory() == (retained, {}), "Check cleanup before continuing")
        if keep:
            self.read(RECEIPT)
        with self.release.update() as state:
            state.update(phase="retained" if keep else "cleaned", retained=retained, uploads={})
        return {"files": len(retained), "bytes": sum(retained.values()), "pending_uploads": 0}
