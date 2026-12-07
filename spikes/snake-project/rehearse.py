"""Replay one explicitly selected project check in fresh local processes."""

import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
SELECTION = ("handoff.json", "snake.py", "test_snake.py")


def run_selected_check():
    snapshot = Path.cwd()
    experiment = snapshot.parent.parent
    opened = set()

    def record_fixture_reads(event, args):
        if event == "open" and isinstance(args[0], str):
            path = Path(args[0]).resolve()
            if path.is_relative_to(experiment) and path.is_file():
                if path.parent != snapshot or path.name not in SELECTION:
                    raise RuntimeError(f"Unexpected fixture read: {path}")
                opened.add(path.name)

    sys.addaudithook(record_fixture_reads)
    sys.path.insert(0, str(snapshot))
    handoff = json.loads((snapshot / "handoff.json").read_text())
    check = runpy.run_path(str(snapshot / handoff["test_file"]))[handoff["check"]]
    try:
        check()
    except AssertionError as error:
        result = str(error)
        code = 1
    else:
        result = "collision detected"
        code = 0
    assert opened == set(SELECTION), opened
    print(f"{snapshot.name} {handoff['check']}: {result}; read {', '.join(sorted(opened))}")
    return code


def publish(project, snapshot):
    snapshot.mkdir()
    for name in SELECTION:
        shutil.copyfile(project / name, snapshot / name)
    assert {file.name for file in snapshot.iterdir()} == set(SELECTION)


def verify(snapshot, expected):
    child = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(HERE / "rehearse.py"), "--worker"],
        cwd=snapshot, env={}, text=True, capture_output=True,
    )
    if child.stderr or child.returncode != expected:
        raise RuntimeError(f"Worker exited {child.returncode}: {child.stderr or child.stdout}")
    print(f"exit {child.returncode} | {child.stdout.strip()}")


def rehearse():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = root / "working-project"
        shutil.copytree(HERE / "example", project)
        (project / "unselected.txt").write_text("Leave this file on the Mac.")
        snapshots = root / "snapshots"
        snapshots.mkdir()
        first, second = snapshots / "v1", snapshots / "v2"
        publish(project, first)
        verify(first, expected=1)

        game = project / "snake.py"
        original = game.read_text()
        assert original.count("x > width") == 1
        game.write_text(original.replace("x > width", "x >= width"))
        publish(project, second)
        verify(second, expected=0)
        verify(first, expected=1)
        print("unselected.txt absent from both snapshots")


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        sys.exit(run_selected_check())
    rehearse()
