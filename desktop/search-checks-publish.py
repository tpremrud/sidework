"""Publish one explicitly confirmed pair while holding the saved selection's lock."""
from contextlib import ExitStack
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys


def publish(expected, digest, run, *options):
    if not all(re.fullmatch("[0-9a-f]{64}", key) for key in (expected, digest, run)):
        return 1
    with ExitStack() as stack:
        def folder(name, parent=None):
            fd = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        base = folder(os.environ["SIDEWORK_DATA_DIR"])
        view = folder(run, folder("search-checks-view", base))
        # Use the same lock as search-review-save.py. A second desktop cannot move
        # the pin between the final compare and publication.
        fcntl.flock(view, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd = os.open("review.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=view)
        with os.fdopen(fd, "rb") as file:
            if sha256(file.read(65537)).hexdigest() != expected:
                return 2

        reader = Path(__file__).resolve().parents[1] / "runtime" / "search_checks.py"
        result = subprocess.run([sys.executable, "-IB", reader, "pair", run, *options],
                                capture_output=True, timeout=4)
        if result.returncode or sha256(result.stdout).hexdigest() != digest:
            return 1

        try:
            os.mkdir("search-checks-pairs", 0o700, dir_fd=base)
            os.fsync(base)
        except FileExistsError:
            pass
        target = folder("search-checks-pairs", base)
        info = os.fstat(target)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            return 3
        # One exclusive create, no temporary aliases. A pre-existing file is
        # never opened for writing, even if another process just created it.
        try:
            fd = os.open(digest + ".json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=target)
        except FileExistsError:
            return 3  # The next read can verify the existing copy without claiming a fresh save.
        else:
            with os.fdopen(fd, "wb") as file:
                file.write(result.stdout)
                file.flush()
                os.fsync(fd)
            os.fsync(target)
        sys.stdout.buffer.write(result.stdout)
        return 0


if __name__ == "__main__":
    try:
        sys.exit(publish(*sys.argv[1:]))
    except OSError:
        sys.exit(3)
    except (TypeError, KeyError, subprocess.TimeoutExpired):
        sys.exit(1)
