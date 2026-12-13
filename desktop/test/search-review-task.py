"""Read the actual portable task and independently exercise sample and returned answers."""
from hashlib import sha256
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
    folder = library / "search-review/agent-v2"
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
        assert assignment.read_bytes() == (ROOT / FIXTURES / "assignment-v2.json").read_bytes()
        assert not reply.exists(), "No launch, invented answer or reply overwrite"
        raw = instructions.read_text()
        assert instructions.stat().st_mode & 0o077 == 0 and len(raw.encode()) < 4096
        data = json.loads(assignment.read_bytes())
        for case in data["cases"]:
            assert case["id"] in raw and case["query"] in raw
            for product in case["products"]:
                assert product["product_id"] in raw and product["title"] in raw
        binding = sha256(assignment.read_bytes()).hexdigest()
        assert binding in raw and data["assignment_sha256"] not in raw and "reply.json" in raw
        assert data["schema"] == "sidework.search-review.assignment.v2"
        assert not any(word in raw for word in ("in_filter", '"correct"', '"label"', '"pin"', str(library), "PRIVATE_"))
        press(b"g", "No reply.json", "0 of 2")
        example = press(b"e", "Example reply", "2 of 2 exact", "LED strips", "machine", "blind")
        save(width, "example", example)
        assert not reply.exists()
        press(b"\x1b", "TASK.md", "g Check")
        reply.write_bytes((ROOT / FIXTURES / "reply-v2.json").read_bytes())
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
    folder = library / "search-review/agent-v2"
    reply = folder / "reply.json"
    source = json.loads((ROOT / FIXTURES / "reply-v2.json").read_bytes())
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
        reply.symlink_to(app / FIXTURES / "reply-v2.json")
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



def versions(app, library, size):
    folder = library / "search-review/agent-v2"
    assignment = folder / "assignment.json"
    guide = folder / "TASK.md"
    reply = folder / "reply.json"
    with terminal(app, library, *size) as fd:
        see, press = controls(fd, *size)
        helpers["choose_review"](see, press)
        press(b"\r", "t Agent task")
        press(b"t", "Enter save")
        press(b"\r", "g Check", "agent-v2/")
        good = assignment.read_bytes()
        task_data = json.loads(good)
        template = json.loads((ROOT / FIXTURES / "reply-v2.json").read_bytes())
        assert sha256(good).hexdigest() == template["assignment_sha256"]
        # Read the options as the recipient sees them. Either constant position must miss one case.
        text = guide.read_text()
        for slot in (0, 1):
            picks = {}
            for case in task_data["cases"]:
                options = sorted((p["product_id"] for p in case["products"]), key=text.index)
                assert options == [p["product_id"] for p in case["products"]]
                picks[case["id"]] = options[slot]
            reply.write_text(json.dumps({**template, "choices": picks}))
            press(b"g", "Imported reply", "1 of 2 exact")
            press(b"\x1b", "g Check")
        reply.write_bytes((ROOT / FIXTURES / "reply.json").read_bytes())
        press(b"g", "Invalid reply")
        reply.write_text(json.dumps(template))
        see("Reply changed")
        press(b"g", "2 of 2 exact")
        # Even a newly computed digest cannot make an altered assignment authoritative.
        task_data["cases"][0]["products"].reverse()
        altered = json.dumps(task_data, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        assignment.write_bytes(altered)
        reply.write_text(json.dumps({**template, "assignment_sha256": sha256(altered).hexdigest()}))
        refused = see("Task files unavailable")
        assert "2 of 2 exact" not in refused and assignment.read_bytes() == altered
        assignment.write_bytes(good)
        press(b"\r", "g Check")
        press(b"g", "Invalid reply")
        assignment.write_bytes(good.rstrip())
        see("Task files unavailable")
        assignment.write_bytes(good)
        reply.write_text(json.dumps(template))
        press(b"\r", "g Check")

    # Reconstruct the exact prior files a v1 profile would have. V2 must not rewrite any of them.
    prior = library / "search-review/agent"
    prior.mkdir()
    old = (ROOT / FIXTURES / "assignment.json").read_bytes()
    old_body = json.loads(old)["assignment_sha256"]
    old_guide = text.replace(template["assignment_sha256"], old_body).replace("reply.v2", "reply.v1").splitlines()
    options = [i for i, line in enumerate(old_guide) if line.startswith("- ")]
    a, b = options[-2:]
    old_guide[a], old_guide[b] = old_guide[b], old_guide[a]
    previous = ("\n".join(old_guide) + "\n").encode()
    assert sha256(previous).hexdigest() == "5d0e99f298d8c77d991e5ba4be7dd234ce766d6d27f46cf2cea8130e2f03665a"
    previous_reply = (ROOT / FIXTURES / "reply.json").read_bytes()
    expected = {"assignment.json":old, "TASK.md":previous, "reply.json":previous_reply}
    for name, content in expected.items():
        (prior / name).write_bytes(content)
    # Give the two versions different answers. A focus change cannot silently switch tasks.
    reply.write_text(json.dumps({**template, "choices": picks}))
    with terminal(app, library, *size, with_resize=True) as (fd, resize):
        see, press = controls(fd, *size)
        helpers["choose_review"](see, press)
        press(b"\r", "t Agent task")
        press(b"t", "1 Prior task", "agent-v2/")
        press(b"1", "2 Current task", "agent/", "v1")
        press(b"g", "2 of 2 exact")
        press(b"\x1b", "2 Current task")
        press(b"\t", "Reading list")
        returned = press(b"\t", "g Check")
        assert "Prior task" in returned and "agent/" in returned, returned
        press(b"g", "2 of 2 exact", "v1")
        press(b"\x1b", "2 Current task")
        resize(33, 17)
        controls(fd, 33, 17)[0]("Enlarge pane")
        os.write(fd, b"g\r")
        resize(32, 17)
        controls(fd, 32, 17)[0]("Enlarge pane")
        resize(*size)
        returned = see("g Check")
        assert "Prior task" in returned and "agent/" in returned, returned
        press(b"g", "2 of 2 exact", "v1")
        press(b"\x1b", "2 Current task")
        press(b"2", "agent-v2/", "v2")
        press(b"g", "1 of 2 exact", "v2")
        press(b"\t", "Reading list")
        (folder / "TASK.md").write_bytes(b"changed")
        press(b"\t", "Task files unavailable", "1 Prior task")
        (folder / "TASK.md").write_text(text)
        press(b"\r", "agent-v2/", "g Check")
        press(b"g", "1 of 2 exact", "v2")
        press(b"\x1b", "1 Prior task")
        press(b"1", "agent/", "v1")
        (prior / "reply.json").write_text(json.dumps(template))
        press(b"g", "Invalid reply")
        (prior / "reply.json").write_bytes(previous_reply)
        press(b"2", "agent-v2/", "v2")
        press(b"g", "1 of 2 exact", "v2")
        press(b"\x1b", "1 Prior task")
        (prior / "assignment.json").write_bytes(old + b" ")
        press(b"1", "Task files unavailable", "2 Current task")
        assert (prior / "assignment.json").read_bytes() == old + b" "
        (prior / "assignment.json").write_bytes(old)
        press(b"\r", "agent/", "v1")
        assert {p.name:p.read_bytes() for p in prior.iterdir()} == expected
    print("PASS", size, "· both fixed positions, exact v2 bytes, reordered products, old task and cross-version refusal")


def stage(app):
    helpers["stage"](app)
    helpers["install_evidence"](app)
    for file in ("assignment.json", "reply.json", "assignment-v2.json", "reply-v2.json"):
        shutil.copyfile(ROOT / FIXTURES / file, app / FIXTURES / file)


if __name__ == "__main__":
    if not (ROOT / "runtime/search_review.py").exists():
        print("SKIP task comparison · offline verifier is absent")
    else:
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            stage(app)
            for size in helpers["SIZES"]:
                versions(app, app / f"versions-{size[0]}", size)
                feedback(app, app / f"feedback-{size[0]}", size)
                task(app, app / f"task-{size[0]}", size)
