"""Use a case-sensitive in-memory Disk. No key, account or billable operations."""
from types import SimpleNamespace
from unittest.mock import patch
from test_experiment_live import Approved
from worker import digest


class Disk:
    def __init__(self):
        self.files = {}
        self.pending = {}
        self.multipart = self
        self.writes = []
        self.id = "fixture"

    def put_object(self, key, body):
        assert key not in self.files
        self.writes.append(key)
        self.files[key] = body

    def head_object(self, key):
        if key in self.files:
            return SimpleNamespace(key=key, size=len(self.files[key]), etag=digest(self.files[key]))

    def list_objects(self, prefix, **kw):
        assert kw.get("recursive") is True and prefix == "offline-test-only-1234/"
        return SimpleNamespace(objects=[self.head_object(k) for k in self.files if k.startswith(prefix)],
                               is_truncated=False, common_prefixes=[])

    def create(self, key):
        self.pending[key] = {}
        return SimpleNamespace(key=key, upload_id="fixture-part")

    def upload_part(self, key, upload_id, index, data):
        self.pending[key][index] = data
        return index

    def complete(self, key, upload_id, parts):
        assert parts == sorted(self.pending[key])
        self.put_object(key, b"".join(self.pending[key][i] for i in parts))
        self.pending.pop(key)

    def abort(self, key, upload_id):
        self.pending.pop(key)

    def list_uploads(self, prefix, **kw):
        return SimpleNamespace(uploads=[SimpleNamespace(key=k, upload_id="fixture-part")
                                        for k in self.pending if k.startswith(prefix)], is_truncated=False, common_prefixes=[])

    def delete_object(self, key):
        del self.files[key]

    def get_object(self, key):
        return self.files[key]


class Storage(Approved):
    def setUp(self):
        super().setUp()
        from experiment_disk import Vault
        self.r = self.reservation(self.manifest)
        self.d = Disk()
        self.v = Vault(self.d, self.r)
        self.key = self.document["prefix"] + "/"
        self.d.files["outside/example"] = b"keep"

    def test_preexisting_data_and_nonempty_uploads_block_staging(self):
        k = self.key + "model/old"
        self.d.files[k] = b"someone else"
        with self.assertRaises(ValueError):
            self.v.start()
        del self.d.files[k]
        self.d.create(k)
        with self.assertRaises(ValueError):
            self.v.start()
        self.assertFalse(self.d.writes)

    def test_cleanup_only_owns_the_manifest_and_rejects_unknowns(self):
        self.v.start()
        self.v.put("runner/file", b"one")
        self.v.put("runner/file", b"one")
        self.assertEqual(len(self.d.writes), 1)
        with self.assertRaises(ValueError):
            self.v.put("runner/file", b"two")
        self.v.put("receipt/verified.json", b"receipt")
        for path in ("../x", "/outside", "a/./b", "a//b"):
            with self.assertRaises(ValueError):
                self.v.put(path, b"no")
        self.d.files[self.key + "surprise"] = b"unexpected"
        with self.assertRaises(ValueError):
            self.v.clean()
        self.assertEqual(len(self.d.files), 4)
        del self.d.files[self.key + "surprise"]
        self.d.files[self.key + "runner/file"] = b"two"
        with self.assertRaises(ValueError):
            self.v.clean()
        self.d.files[self.key + "runner/file"] = b"one"
        with self.assertRaises(ValueError):
            self.v.clean(keep=True)
        self.r.transition("staging", "verified")
        self.assertEqual(self.v.clean(keep=True)["bytes"], 7)
        self.assertEqual(self.d.files, {"outside/example": b"keep", self.key + "receipt/verified.json": b"receipt"})
        self.assertEqual(self.v.clean()["bytes"], 0)
        self.assertEqual(self.d.files, {"outside/example": b"keep"})

    def test_cleanup_rejects_unconfirmed_bytes_in_reserved_slot(self):
        self.v.start()
        self.v.put("runner/file", b"owned")
        self.v.reserve("out/job/answer.json", 65536)
        self.d.files[self.key + "out/job/answer.json"] = b"unverified"
        before = self.d.files.copy()
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.v.clean()
        self.assertEqual(self.d.files, before)

    def test_cleanup_rechecks_identity_if_an_object_changes_after_preflight(self):
        self.v.start()
        self.v.put("runner/first", b"one")
        self.v.put("runner/second", b"two")
        delete = self.d.delete_object

        def first(key):
            delete(key)
            if key.endswith("/first"):
                self.d.files[self.key + "runner/second"] = b"new"

        with patch.object(self.d, "delete_object", first), self.assertRaisesRegex(ValueError, "changed"):
            self.v.clean()
        self.assertEqual(self.d.files[self.key + "runner/second"], b"new")
        self.assertEqual(self.d.files["outside/example"], b"keep")

    def test_cleanup_cannot_race_a_staging_or_running_session(self):
        from experiment_disk import Vault
        self.v.start()
        self.v.put("runner/file", b"owned")
        with self.v.session(), self.assertRaisesRegex(ValueError, "busy"):
            Vault(self.d, self.r).clean()
        self.assertEqual(self.d.files[self.key + "runner/file"], b"owned")
        self.assertEqual(self.v.clean()["files"], 0)

    def test_size_limits_unknown_exec_and_corrupt_readback(self):
        self.v.start()
        with self.assertRaises(ValueError):
            self.v.reserve("model/too-large", 5050000001)
        self.v.reserve("out/job/answer.json", 65536)
        self.d.files[self.key + "out/job/answer.json"] = b"a" * 65537
        with self.assertRaises(ValueError):
            self.v.read("out/job/answer.json")
        self.r.intent("stage")
        with self.assertRaises(ValueError):
            self.v.clean()
        self.assertEqual(len(self.d.files), 2)

    def test_only_tracked_multipart_uploads_are_aborted(self):
        self.v.start()
        item = self.root / "part"
        item.write_bytes(b"abcdefgh")
        with patch("experiment_disk.BLOCK", 3):
            self.v.upload("model/part", item, 8, digest(item.read_bytes()))
        self.assertEqual(self.d.files[self.key + "model/part"], item.read_bytes())
        with patch.object(self.d, "upload_part", side_effect=ValueError("stale")):
            with self.assertRaises(ValueError):
                self.v.upload("model/lost", item, 8, digest(item.read_bytes()))
        self.assertFalse(self.d.pending)
        self.d.create(self.key + "other")
        with self.assertRaises(ValueError):
            self.v.clean()
        self.assertIn(self.key + "other", self.d.pending)


class Stage(Approved):
    def setUp(self):
        super().setUp()
        from experiment_operator import preflight, stage
        from experiment_disk import Vault
        self.d = Disk()
        self.r = self.reservation(self.manifest)
        self.v = Vault(self.d, self.r)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        (self.assets / "llamafile").write_bytes(b"checked")
        self.manifest["assets"] = {"llamafile": digest(b"checked")}
        self.stage, self.preflight = stage, preflight

    def test_asset_check_precedes_all_writes(self):
        (self.assets / "llamafile").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            self.preflight(self.manifest, self.assets)
        self.assertFalse(self.d.files)
        self.assertFalse(self.r.ledger.exists())

    def test_stage_requires_remote_checksum_and_rerun_never_reuses_the_prefix(self):
        sizes = self.preflight(self.manifest, self.assets)
        with patch("experiment_operator.call", return_value="verified") as check:
            self.stage(None, self.v, sizes)
            _, _, _, action, command, mounts = check.call_args.args
            self.assertEqual(action, "stage")
            self.assertIn("sha256sum -c", command)
            self.assertEqual(set(mounts), {"model", "runner", "verify", "note"})
            self.assertIn(digest(b"checked"), command)
            self.assertNotIn("reference", command)
            self.assertEqual(self.r.read()["phase"], "ready")
            with self.assertRaises(ValueError):
                self.stage(None, self.v, sizes)
            self.assertEqual(check.call_count, 1)
            self.v.clean()
            self.assertFalse(self.d.files)

    def test_failed_stage_stays_closed_and_can_be_cleaned_after_expiry(self):
        from experiment_operator import recovery
        with patch("experiment_operator.call", return_value="partial"), self.assertRaises(ValueError):
            self.stage(None, self.v, self.preflight(self.manifest, self.assets))
        self.assertEqual(self.r.read()["phase"], "staging")
        self.path.unlink()
        with patch("experiment_release.Release.fresh", side_effect=ValueError("expired")):
            self.v.release = recovery(self.manifest["digest"])
            self.v.clean()
        self.assertFalse(self.d.files)
