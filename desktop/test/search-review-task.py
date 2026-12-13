"""Read the actual portable task and independently exercise sample and returned answers."""
import json
import os
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory

helpers = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = helpers["ROOT"]
controls, terminal = helpers["controls"], helpers["terminal"]
save = helpers["save"]
FIXTURES = helpers["PACKET"].parent


def task(app, library, size):
    width, height = size
    folder = library / "search-review/agent"
    assignment = folder / "assignment.json"
    instructions = folder / "TASK.md"
    reply = folder / "reply.json"
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        helpers["choose_review"](see, press)
        press(b"\r", "t Agent task")
        press(b"p", "Pinned")
        press(b"r", "Outside filter")
        preview = press(b"t", "2 cases", "4 products", "Codex", "Enter save", "0 model calls")
        assert not folder.exists()
        save(width, "task-preview", preview)
        sent = press(b"\r", "TASK.md", "reply.json", "search-review/agent", "g Check", "e Example")
        save(width, "task", sent)
        assert assignment.read_bytes() == (ROOT / FIXTURES / "assignment.json").read_bytes()
        assert not reply.exists(), "No launch, invented answer or reply overwrite"
        raw = instructions.read_text()
        assert instructions.stat().st_mode & 0o077 == 0 and len(raw.encode()) < 4096
        data = json.loads(assignment.read_bytes())
        for case in data["cases"]:
            assert case["id"] in raw and case["query"] in raw
            for product in case["products"]:
                assert product["product_id"] in raw and product["title"] in raw
        assert data["assignment_sha256"] in raw and "reply.json" in raw
        assert not any(word in raw for word in ("in_filter", '"correct"', '"label"', '"pin"', str(library), "PRIVATE_"))
        press(b"g", "No reply.json", "0 of 2")
        example = press(b"e", "Example reply", "2 of 2 exact", "LED strips", "machine", "blind")
        save(width, "example", example)
        assert not reply.exists()
        press(b"\x1b", "TASK.md", "g Check")
        reply.write_bytes((ROOT / FIXTURES / "reply.json").read_bytes())
        answer = press(b"g", "Imported reply", "2 of 2 exact", "LED strips", "machine", "blind")
        assert "Example reply" not in answer
        save(width, "imported", answer)
        wrong = json.loads(reply.read_bytes())
        wrong["choices"]["us:80253"] = "B087RMGJ2R"
        reply.write_text(json.dumps(wrong))
        stale = see("Reply changed", "g Check")
        assert "2 of 2 exact" not in stale
        failed = press(b"g", "1 of 2 exact", "curtains", "machine")
        save(width, "wrong", failed)
        press(b"\x1b", "TASK.md")
        print("PASS", size, "· inert two-case handoff, exact assignment, sample, real local import and stale grade")
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        helpers["choose_review"](see, press)
        press(b"\r", "80 losses", "Outside filter")
        press(b"t", "TASK.md", "g Check")
        press(b"g", "1 of 2 exact")
        press(b"\x1b", "TASK.md")
        press(b"\x1b", "Pinned", "80 losses")
        print("PASS", size, "· reopen the same task without a new run")



def feedback(app, library, size):
    folder = library / "search-review/agent"
    reply = folder / "reply.json"
    source = json.loads((ROOT / FIXTURES / "reply.json").read_bytes())
    with terminal(app, library, *size) as fd:
        see, press = controls(fd, *size)
        helpers["choose_review"](see, press)
        press(b"\r", "t Agent task")
        press(b"t", "Enter save")
        press(b"\r", "g Check")
        for index, bad in enumerate(({"us:80253": None}, {"us:80253": "B0757VK1YX"}, [], {"other": "PRIVATE_TEXT"})):
            reply.write_text(json.dumps({**source, "choices": bad}))
            if index:
                see("Reply changed")
            invalid = press(b"g", "Invalid reply", "No grade")
            assert "of 2" not in invalid and "PRIVATE" not in invalid, invalid
        for key in ("us:80253", "us:91984"):
            partial = {**source, "choices": {key: source["choices"][key]}}
            reply.write_text(json.dumps(partial))
            missing = "sewing machine" if key == "us:80253" else "pink lights"
            press(b"g", "Incomplete", "1 of 2", missing)
            reply.write_text(json.dumps(source))
            notice = see("Reply changed")
            assert "Incomplete" not in notice and "exact" not in notice, notice
        press(b"g", "2 of 2 exact")
        press(b"\x1b", "g Check")
        verifier = app / "runtime/search_review.py"
        clean = verifier.read_bytes()
        try:
            verifier.write_bytes(b"")
            failed = press(b"g", "Check unavailable", "No grade")
            assert "Invalid reply" not in failed and "exact" not in failed
        finally:
            verifier.write_bytes(clean)
        press(b"g", "2 of 2 exact")
        press(b"\x1b", "g Check")
        reply.write_text(json.dumps(source).replace('"us:80253":', '"us:80253":null,"us:80253":'))
        press(b"g", "Invalid reply")
        reply.write_bytes(b"x" * 65537)
        see("Reply changed")
        press(b"g", "Invalid reply")
        reply.unlink()
        see("Reply changed")
        reply.symlink_to(app / FIXTURES / "reply.json")
        press(b"g", "Invalid reply")
        reply.unlink()
        press(b"g", "0 of 2")

        guide = folder / "TASK.md"
        original = guide.read_bytes()
        try:
            verifier.write_bytes(b"import time;time.sleep(0.6)\n" + clean)
            press(b"e", "Checking local files")
            guide.write_text("PRIVATE_TASK_CHANGED")
            first = helpers["first"]["HELPERS"]["read_frame"](
                fd, *size, lambda frame: "Checking local files" not in frame)
            assert "Task files unavailable" in first and "Example" not in first and "PRIVATE" not in first, first
        finally:
            guide.write_bytes(original)
            verifier.write_bytes(clean)
        press(b"\r", "g Check")
        press(b"e", "Example reply", "2 of 2 exact")
    print("PASS", size, "· partial membership, feedback invalidation, damaged guide during example and recovery")


def stage(app):
    helpers["stage"](app)
    helpers["install_evidence"](app)
    for file in ("assignment.json", "reply.json", "grade.json"):
        shutil.copyfile(ROOT / FIXTURES / file, app / FIXTURES / file)


if __name__ == "__main__":
    if not (ROOT / "runtime/search_review.py").exists():
        print("SKIP task comparison · offline verifier is absent")
    else:
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            stage(app)
            for size in helpers["SIZES"]:
                feedback(app, app / f"feedback-{size[0]}", size)
                task(app, app / f"task-{size[0]}", size)
