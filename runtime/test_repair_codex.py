"""Only synthetic executables and temporary profiles. Never invoke installed Codex."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import repair_codex as cli


class Transport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fake cli ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.program = self.root / "program"
        (self.root / "codex").symlink_to(self.program)
        profile = self.root / "profile"
        profile.mkdir()
        env = patch.dict(os.environ, {"PATH": str(self.root), "HOME": str(self.root),
                                     "CODEX_HOME": str(profile), "TEST_PRIVATE": "private"},
                         clear=True)
        env.start()
        self.addCleanup(env.stop)

    def install(self, script):
        self.program.write_text(f"#!{sys.executable} -I\n" + script)
        self.program.chmod(0o700)

    def test_pin_resolved_executable_without_launch(self):
        self.install("open(__file__ + '.launched', 'w').close()")
        self.assertEqual(cli.locate(), {
            "path": str(self.program),
            "sha256": hashlib.sha256(self.program.read_bytes()).hexdigest(),
        })
        self.assertFalse((self.root / "program.launched").exists())
        self.program.chmod(0o600)
        with self.assertRaises(ValueError):
            cli.locate()
        self.program.chmod(0o700)
        os.environ["PATH"] = os.path.relpath(self.root)
        with self.assertRaises(ValueError):
            cli.locate()

    def test_npm_shim_binds_native_binary_without_node(self):
        package = self.root / "@openai" / "codex"
        shim = package / "bin" / "codex.js"
        shim.parent.mkdir(parents=True)
        shim.write_text("#!/usr/bin/env node\n")
        shim.chmod(0o700)
        (self.root / "codex").unlink()
        (self.root / "codex").symlink_to(shim)
        native = (package / "node_modules/@openai/codex-darwin-arm64/vendor"
                  / "aarch64-apple-darwin/bin/codex")
        native.parent.mkdir(parents=True)
        with patch.object(sys, "platform", "darwin"), patch("platform.machine", return_value="arm64"):
            with self.assertRaises(ValueError):
                cli.locate()
            native.write_bytes(b"native")
            native.chmod(0o700)
            self.assertEqual(cli.locate(), {"path": str(native),
                                            "sha256": hashlib.sha256(b"native").hexdigest()})

    def test_one_fresh_scoped_exec(self):
        self.install(FAKE)
        (self.root / "node").symlink_to(self.program)
        self.assertEqual(cli.call(cli.locate(), b"test prompt"), REPLY)
        self.assertEqual((self.root / "calls").read_text(), "login exec ")
        self.assertFalse(Path((self.root / "cwd").read_text()).exists())

    def test_wrong_identity_never_launches(self):
        self.install(FAKE)
        identity = cli.locate()
        self.install(FAKE + "\n# update")
        with self.assertRaises(RuntimeError):
            cli.call(identity, b"test prompt")
        self.assertFalse((self.root / "calls").exists())

    def test_other_login_cannot_launch(self):
        for status in ("Logged in using an API key: secret", "Not logged in",
                       "Logged in using ChatGPT plus unexpected output"):
            self.install(FAKE.replace("Logged in using ChatGPT", status))
            with self.assertRaisesRegex(RuntimeError, "^Codex ChatGPT login required$"):
                cli.call(cli.locate(), b"test prompt")
        self.assertEqual((self.root / "calls").read_text(), "login " * 3)

    def test_changed_after_auth(self):
        self.install(FAKE.replace("sys.exit(0)", "Path(__file__).write_text('changed'); sys.exit(0)"))
        with self.assertRaisesRegex(RuntimeError, "changed"):
            cli.call(cli.locate(), b"test prompt")
        self.assertEqual((self.root / "calls").read_text(), "login ")

    def test_rejects_tool_or_uncertain_completion_without_retry(self):
        bad = [
            FAKE.replace("agent_message", "command_execution"),
            FAKE.replace("turn.completed", "turn.failed"),
            FAKE.replace("turn.started", "unexpected"),
            FAKE.replace("print(json.dumps", """print('{"type":"item.started","item":{"type":"mcp_tool_call"}}')
print(json.dumps"""),
            FAKE.replace("target.write_text(reply)", "target.write_text('secret')"),
            FAKE.replace("target.write_text(reply)", "target.symlink_to(root / 'calls')"),
            FAKE.replace("target.write_text(reply)", "pass"),
            FAKE + "print('secret')",
            FAKE + "sys.exit('secret')",
            FAKE + "print('secret'*400000)",
        ]
        for index, program in enumerate(bad, 1):
            self.install(program)
            with self.subTest(index=index), self.assertRaises(RuntimeError) as raised:
                cli.call(cli.locate(), b"test prompt")
            self.assertNotIn("secret", str(raised.exception))
            self.assertEqual((self.root / "calls").read_text(), "login exec " * index)

    def test_reply_limit_in_bytes(self):
        for n in (0, 1):
            self.install(FAKE.replace("target = Path", f"reply += ' ' * {131072 + n - len(REPLY)}\ntarget = Path"))
            if n:
                with self.assertRaises(RuntimeError):
                    cli.call(cli.locate(), b"test prompt")
            else:
                self.assertEqual(len(cli.call(cli.locate(), b"test prompt")), 131072)

    def test_deadline_includes_child_holding_stdout(self):
        self.install(FAKE + """
import subprocess
subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(8)"])
""")
        with patch.object(cli, "_TIMEOUT", 1), self.assertRaisesRegex(RuntimeError, "timed out"):
            cli.call(cli.locate(), b"test prompt")
        self.assertEqual((self.root / "calls").read_text(), "login exec ")
        self.assertFalse(Path((self.root / "cwd").read_text()).exists())


REPLY = b'{"request":"id","summary":"done","source":""}'
FAKE = r'''
import json, os, sys
from pathlib import Path
root = Path(__file__).parent
args = sys.argv[1:]
with (root / "calls").open("a") as log:
    log.write(args[0] + " ")
assert not list(Path.cwd().iterdir())
assert os.environ["CODEX_HOME"] == str(root / "profile")
assert os.environ["PATH"] == "/usr/bin:/bin"
assert "TEST_PRIVATE" not in os.environ
assert not os.environ.keys() & {"OPENAI_API_KEY", "CODEX_API_KEY", "NODE_OPTIONS", "PYTHONPATH"}
if args == ["login", "status"]:
    assert not sys.stdin.buffer.read()
    print("Logged in using ChatGPT", file=sys.stderr)
    sys.exit(0)
assert args[0] == "exec" and args[-1] == "-"
assert sys.stdin.buffer.read() == b"test prompt"
assert {"--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config"} <= set(args)
assert not set(args) & {"--ignore-rules", "--trust", "--approve-for-me", "--dangerously-bypass-approvals-and-sandbox"}
assert args[args.index("--sandbox")+1] == "read-only"
assert {'model_reasoning_effort="low"', 'web_search="disabled"', 'forced_login_method="chatgpt"'} <= set(args)
assert {args[i+1] for i, a in enumerate(args) if a == "--disable"} >= set(
    "shell_tool unified_exec apps plugins hooks multi_agent multi_agent_v2 computer_use image_generation memories shell_snapshot sleep_tool".split())
schema = json.loads(Path(args[args.index("--output-schema")+1]).read_bytes())
assert schema == dict(type="object", required=["request","summary","source"], additionalProperties=False,
                      properties={k: {"type":"string"} for k in ("request","summary","source")})
(root / "cwd").write_text(str(Path.cwd()))
reply = '{"request":"id","summary":"done","source":""}'
target = Path(args[args.index("-o")+1])
target.write_text(reply)
print('{"type":"thread.started","thread_id":"t"}')
print('{"type":"turn.started"}')
print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", text=reply))))
print('{"type":"turn.completed"}')
'''


if __name__ == "__main__":
    unittest.main()
