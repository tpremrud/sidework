"""Exercise shell conflicts, SDK failures and private access without a real CLI or key."""
import json
import os
from pathlib import Path
import runpy
import tempfile
from unittest.mock import patch

flow = runpy.run_path(str(Path(__file__).with_name("connect-archil.py")))
ENTER, ESC = flow["ENTER"], flow["ESC"]


def run(root, app, integrated, width, height):
    home = root / str(width)
    library = home / "data"
    library.mkdir(parents=True)
    (home / "scenario").write_text("single")
    saved = library / "archil-selection.json"
    saved.write_text(json.dumps(dict(id="dsk-aaaa", region="aws-us-east-1")))
    saved.chmod(0o600)
    before = saved.read_bytes()
    commands = home / "commands"
    env = dict(HOME=str(home), PATH=os.environ["PATH"], TERM="xterm-256color", LANG="en_US.UTF-8")
    sdk = app / "apps/node_modules/disk/dist"
    (sdk / "tunnel.mjs").write_text("export function forwardPort() {}")
    (sdk / "index.mjs").write_text("""
export class Archil {
  constructor({apiKey, region}) {
    this.disks = {get(id) {
      if (apiKey === 'timeout') throw new DOMException('NEVER-SHOW', 'TimeoutError');
      if (apiKey === 'unknown') throw new Error('NEVER-SHOW');
      if (apiKey !== 'test-env') throw Object.assign(new Error('NEVER-SHOW'), {status:403});
      return {id, organization:'demo', provider:'aws', status:'available', region};
    }};
  }
}
""")

    def press(key, *words):
        if key:
            os.write(fd, key)
        frame = flow["read_frame"](fd, width, height, lambda f: all(word in f for word in words))
        assert not any(value in frame for value in ["NEVER-SHOW", "test-env", str(home)]), frame
        return frame

    def setup():
        flow["select_setup"](press, integrated)
        press(ENTER, "Use existing profile", "Account unchecked")

    def launch(**values):
        return patch.dict(os.environ, {**env, **values}, clear=True)

    def terminal():
        return flow["terminal"](app, library, width, height)

    for key in ("ARCHIL_PROFILE", "ARCHIL_API_KEY", "ARCHIL_REGION"):
        with launch(**{key:"NEVER-SHOW"}), terminal() as fd:
            setup()
            press(b"j", "› Sign in with browser")
            press(ENTER, key, "Last Disk unchanged")
            assert not commands.exists() and saved.read_bytes() == before

    cli = sdk / "archil-cli.mjs"
    missing = cli.rename(sdk / "absent")
    try:
        with launch(), terminal() as fd:
            setup()
            press(b"j", "› Sign in with browser")
            press(ENTER, "b Open browser")
            frame = press(b"b", "npm ci --prefix apps", "Last Disk unchanged")
            assert "If you approved" not in frame and not commands.exists()
    finally:
        missing.rename(cli)

    keyfile = home / "app-key"
    options = dict(ARCHIL_REGION="aws-us-east-1", ARCHIL_DISK_ID="dsk-0000000000001234",
                   SIDEWORK_ARCHIL_KEY_FILE=str(keyfile), SIDEWORK_ARCHIL_DISK_ID="dsk-ffff")
    for problem, status in [("timeout", "Timed out"), ("unknown", "Check failed"), ("denied", "Access denied")]:
        keyfile.write_text(problem)
        keyfile.chmod(0o600)
        with launch(**options), terminal() as fd:
            setup()
            press(ENTER, "Choose profile")
            press(ENTER, "› garden")
            press(ENTER, "v Verify access")
            checked = "1 of 2 checked" if problem == "denied" else "0 of 2 checked"
            press(b"v", "Disk visible", "App  " + status, "Incomplete", checked, "Last Disk unchanged")
            assert saved.read_bytes() == before

    commands.unlink()
    with launch(**options, ARCHIL_API_KEY="test-env"), terminal() as fd:
        setup()
        press(b"j", "› Sign in with browser")
        press(b"j", "› Use private key")
        press(ENTER, "Env key overrides files", "› App")
        press(ENTER, "v Verify access")
        press(b"v", "App  Visible", "Job  Different Disk", "Incomplete", "1 of 2 checked")
        assert json.loads(saved.read_bytes())["id"] == options["ARCHIL_DISK_ID"]
        press(b"1", "Unset ARCHIL_API_KEY", "SIDEWORK_ARCHIL_KEY_FILE", "Esc Back")
        press(b"2", "Unset ARCHIL_API_KEY", "SIDEWORK_ARCHIL_DISK_ID", "SIDEWORK_PYTHON", "Esc Back")
        press(ESC, "Private key")
        assert not commands.exists()

    # Simulate only the metadata response in this terminal's disposable copy.
    (app / "desktop/archil-job-check.py").write_text('print("Visible")\n')
    with launch(ARCHIL_REGION=options["ARCHIL_REGION"], ARCHIL_API_KEY="test-env",
                SIDEWORK_ARCHIL_DISK_ID=options["ARCHIL_DISK_ID"]), terminal() as fd:
        setup()
        press(b"j", "› Sign in with browser")
        press(b"j", "› Use private key")
        press(ENTER, "› Job")
        press(ENTER, "v Verify access")
        result = press(b"v", "Job  Visible", "Incomplete", "1 of 2 checked")
        assert "Job  Visible · Disk only" in result and "Experiments & compute untested" in result, result
        guide = press(b"2", "Job setup", "Esc Back")
        assert "Ordinary jobs · archil==0.26.0" in guide, guide
        explanation = "Run experiment (live) needs a separate Python 3.11+ env with archil==0.26.1"
        assert explanation in " ".join(guide.split()) and "one env per shell" in guide, guide
        assert "SIDEWORK_PYTHON" in guide and "SIDEWORK_ARCHIL_DISK_ID" in guide, guide
        assert "Scroll" not in guide and "Unset ARCHIL_API_KEY" in guide, guide
        press(ESC, "Job  Visible · Disk only")
        assert not commands.exists()
    print(f"PASS {width}×{height} · conflicts, SDK timeout, ambiguous failure, denial, private key precedence, job and live experiment scopes")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for width, height in [(34, 18), (95, 28)]:
            app = root / f"app-{width}"
            integrated = flow["prepare"](app)
            run(root, app, integrated, width, height)
