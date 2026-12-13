"""Commit one local review revision under a process-scoped lock on its private directory."""
import fcntl
import hashlib
import os
import secrets
import sys


def save(directory, expected, content):
    # Locking the directory keeps the lock valid across replacement. The OS releases it on exit.
    folder = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            fd = os.open("review.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            current = "-"
        else:
            with os.fdopen(fd, "rb") as file:
                current = hashlib.sha256(file.read(65537)).hexdigest()
        if current != expected:
            raise ValueError("review changed")

        pending = ".review-" + secrets.token_hex(12)
        fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(pending, "review.json", src_dir_fd=folder, dst_dir_fd=folder)
        except BaseException:
            os.unlink(pending, dir_fd=folder)
            raise
    finally:
        os.close(folder)


if __name__ == "__main__":
    try:
        data = sys.stdin.buffer.read(65537)
        if not 0 < len(data) <= 65536 or len(sys.argv) != 3:
            raise ValueError("invalid revision")
        save(sys.argv[1], sys.argv[2], data)
    except (OSError, ValueError):
        sys.exit(1)
