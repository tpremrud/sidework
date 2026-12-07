import os, pty, select, subprocess, sys, termios, fcntl, struct, time, tempfile, re
from pathlib import Path

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as folder:
    env = dict(
        os.environ,
        SIDEWORK_DATA_DIR=folder,
        TERM="xterm-256color",
        CI="false",
        FORCE_COLOR="0",
    )
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import {saveLink} from './desktop/library.mjs'; saveLink('https://example.org/legacy-link')",
        ],
        cwd=root,
        env=env,
        check=True,
    )
    subprocess.run(
        ["python3", "-B", "s3jobs/feed.py", "import"],
        cwd=root,
        env=env,
        input=b"https://example.org/storage\tStorage stories",
        check=True,
        stdout=subprocess.DEVNULL,
    )
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 106, 0, 0))
    proc = subprocess.Popen(
        ["node", "desktop/main.mjs"],
        cwd=root,
        env=env,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    raw = bytearray()

    def read(sec):
        deadline = time.monotonic() + sec
        while time.monotonic() < deadline:
            if select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
                try:
                    raw.extend(os.read(master, 65536))
                except OSError:
                    break

    def send(data):
        os.write(master, data)
        read(0.55)

    read(1.2)
    send(b"\t")
    send(b"t")
    send(b"t")
    send(b"a")
    send(b"\x1b[200~https://example.org/checkout\x1b[201~")
    send(b"\r")
    send(b"\r")
    send(b"\x1b")
    send(b"q")
    try:
        proc.wait(2)
    except subprocess.TimeoutExpired:
        proc.terminate()
        proc.wait(2)
    os.close(master)
    text = re.sub(rb"\x1b\[[?\d;:]*[a-zA-Z~]", b"", bytes(raw)).decode(errors="replace")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text)
    for target in [
        "Daily project brief",
        "legacy-link",
        "Storage stories",
        "Followed interests",
        "checkout",
    ]:
        assert target in text, (target, text[-2800:])
    assert proc.returncode == 0, (proc.returncode, text[-1600:])
    from json import loads

    state = loads(
        subprocess.check_output(
            ["python3", "-B", "s3jobs/feed.py", "list"], cwd=root, env=env
        )
    )
    assert any(
        x["url"] == "https://example.org/checkout" and x["saved"] and x["is_read"]
        for x in state["articles"]
    ), state
    print(
        "Actual Ink PTY: Projects brief, Explore legacy/canonical links, topics, paste+save+read, clean quit. PASS"
    )
