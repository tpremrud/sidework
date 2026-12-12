"""Inspect actual SDK frames without a usable API key or a network connection."""
import asyncio
from importlib.metadata import PackageNotFoundError, version
import subprocess
import sys
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

try:
    pinned = version("archil") == "0.26.1"
except PackageNotFoundError:
    pinned = False


class Ledger:
    doc = {"prefix": "offline-only"}
    manifest = {"spec": {"compute": {"timeout_seconds": 285}}}

    def __init__(self):
        self.events = []

    def intent(self, _):
        self.events.append("intent")

    def record(self, _, state, **details):
        self.events.append(state)

    def export(self, size):
        assert size <= 65536


class CommandDeadline(TestCase):
    def test_success_and_forced_exit_before_hard_timeout(self):
        from experiment_transport import WATCHDOG, bounded
        self.assertIn("275", bounded("true"))
        for script, code in [("exit 6", 6), ("exec sleep 10", 124)]:
            p = subprocess.run([sys.executable, "-I", "-B", "-c", WATCHDOG, "0.15", script], timeout=3)
            self.assertEqual(p.returncode, code)


@skipUnless(pinned, "Install archil 0.26.1 for the real serialization check")
class Protocol(TestCase):
    def intercepted(self, drop):
        from archil import Archil
        from archil._process_spec import PROTOCOL
        from archil_api_types import process_pb2 as pb
        from websockets.protocol import State
        from experiment_transport import call, Uncertain
        ledger, starts, opened = Ledger(), [], []

        class Socket:
            state = State.OPEN
            subprotocol = PROTOCOL

            def __init__(self):
                self.queue = asyncio.Queue()

            async def close(self, *args, **kwargs):
                await self.queue.put(None)

            async def send(self, data):
                frame = pb.ClientFrame.FromString(data)
                if frame.WhichOneof("body") != "exec":
                    return
                starts.append(frame.exec)
                if drop:
                    await self.close()
                    return
                for payload in (dict(started={"process_id": "worker"}),
                                dict(stdout={"data": b"ok\n"}),
                                dict(exit={"status": pb.Exit.COMPLETED, "cursor": 3, "exit_code": 0})):
                    reply = pb.ServerFrame(channel_id=frame.channel_id, **payload)
                    await self.queue.put(reply.SerializeToString())

            async def __aiter__(self):
                while (message := await self.queue.get()) is not None:
                    yield message

        async def connect(*args, **kwargs):
            opened.append(1)
            if len(opened) == 1:
                raise OSError("before the channel opened")
            return Socket()

        with patch("archil._archil._open_exec_socket", connect), patch("archil._process_connection._retry_delay", return_value=0):
            with Archil(api_key="offline-only", region="aws-us-east-1", max_throttle_wait=0) as client:
                def dispatch():
                    return call(client, SimpleNamespace(id="fixture"), ledger, "producer-0", "true",
                                {"input": "inputs/job-0", "output": "out/job-0"}, lambda: ledger.events.append("start"))
                if drop:
                    with self.assertRaises(Uncertain):
                        dispatch()
                    self.assertEqual(ledger.events, ["intent", "unknown"])
                else:
                    self.assertEqual(dispatch(), "ok")
                    self.assertEqual(ledger.events, ["intent", "running", "start", "completed"])
        self.assertEqual((len(opened), len(starts)), (2, 1))
        start, sandbox = starts[0].start, starts[0].sandbox
        self.assertEqual((start.timeout_seconds, sandbox.vcpus, sandbox.memory_mib), (285, 4, 8192))
        self.assertIn("275", start.command)
        self.assertFalse(start.env)
        self.assertEqual(sandbox.network.egress.default_action, pb.SandboxEgressPolicy.DENY)
        self.assertFalse(sandbox.network.egress.allow)
        self.assertEqual([(m.path, m.subdirectory, m.read_only, m.conditional) for m in sandbox.mounts],
                         [("/mnt/archil/input", "offline-only/inputs/job-0", True, False),
                          ("/mnt/archil/output", "offline-only/out/job-0", False, True)])

    def test_wire_payload_and_retry_before_start(self):
        self.intercepted(False)

    def test_disconnect_after_send_never_retries(self):
        self.intercepted(True)
