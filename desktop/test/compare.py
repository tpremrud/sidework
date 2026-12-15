"""Exercise the operator's local comparison path with a clean, offline library."""
import hashlib
import shutil
import time
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest.mock import patch

H = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = H["ROOT"]


def choose(fd, size):
    see, press = H["controls"](fd, *size)
    H["choose_review"](see, press)
    press(b"j", "› Compare implementations")
    press(b"\r", "Search relevance", "CI file selection")
    return see, press


def compare(folder, size):
    profile = folder / "library"
    with H["terminal"](ROOT, profile, *size) as fd:
        see, press = choose(fd, size)
        press(b"2", "CI file selection", "Local", "9 cases", "0 calls", "Enter run")
        assert not (profile / "comparisons/index.sqlite3").exists()
        press(b"\r", "Skip leak probes", "root", "standard")
        press(b"p", "KEEP", "root")
        press(b"n", "FIX", "probe1", "KEEP", "root")
        press(b"\r", "Expected · Include", "Actual · Skip", "t Prepare repair")
        press(b"\t", "Reading list")
        press(b"\t", "probe1", "t Prepare repair")
        press(b"\x1b", "FIX", "probe1")
        press(b"r", "no-leaks", "0 candidate", "Enter grade")
        press(b"\r", "no-leaks", "probe1", "KEEP", "root")
        press(b"r", "standard", "FIX", "probe1")
    with H["terminal"](ROOT, profile, *size) as fd:
        _, press = choose(fd, size)
        press(b"\r", "FIX", "probe1", "KEEP", "root")
        press(b"t", "Prepare repair", "probe1", "root", "Enter save")
        press(b"\r", "Repair saved", "v Check revision")
        [repair] = (profile / "comparisons/repairs").glob("*.json")
        assert hashlib.sha256(repair.read_bytes()).hexdigest() == repair.stem
        pair = json.loads(repair.read_bytes())
        assert pair["loss"]["id"] == "probe1" and pair["pin"]["id"] == "root"
        press(b"v", "Revised .py")
        revised = folder / "my change.py"
        shutil.copyfile(ROOT / "examples/compare/ci/revised.py", revised)
        press(b"\x1b[200~"+os.fsencode(revised)+b"\x1b[201~", "change.py")
        press(b"\r", "Check revision", "swapped.py", "Enter run")
        frame = press(b"\r", "Revised", "Parent +", "Pair passed", "probe1", "KEEP", "root")
        assert "9/9" in frame, frame
        press(b"\r", "Parent · Skip", "Actual · Include", "Baseline")
        press(b"\x1b", "Pair passed")
        press(b"a", "Local run", "Checked 2 cases", "Reused")
        press(b"a", "Pair passed", "KEEP")
        press(b"i", "Full coverage", "Pair · root", "Pair · probe1")
        press(b"\x1b", "Pair passed")
        press(b"r", "no-leaks", "Enter grade")
        press(b"\r", "no-leaks", "probe1", "7/9")
        press(b"x", "probe2", "KEEP", "root", "x losses")
        press(b"x", "probe1", "KEEP", "root")
        press(b"i", "Pair · probe1 · Pass → Fail", "Pair · root · Pass → Pass")
        press(b"\x1b", "7/9")
        press(b"\x1b", "recorded", "Enter verify run")


def own(folder, size):
    project = folder / "q h project"
    shutil.copytree(ROOT / "examples/compare/search", project)
    profile = folder / "own"
    file = project / "comparison.json"
    source = project / "a.py"
    path = b"\x1b[200~" + os.fsencode(file) + b"\x1b[201~"
    # The only chat available is a recording stub. Never fall through to a system executable.
    for name in ("rex", "codex"):
        stub = folder / name
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$HOME/opened"\n')
        stub.chmod(0o700)
    links = profile / "session-links"
    links.mkdir(parents=True)
    binding = links / (hashlib.sha256(os.fsencode(project)).hexdigest()+".json")
    session = "11111111-2222-3333-4444-555555555555"
    def bind(key):
        binding.write_text(json.dumps(dict(project=str(project), cwd=str(project), link="codex "+key)))
    bind(session)
    opened = folder / "opened"
    with patch.dict(os.environ, HOME=str(folder), REX_BLOCK="fake", PATH=str(folder)+":"+os.environ["PATH"]):
        with H["terminal"](ROOT, profile, *size) as fd:
            see, press = choose(fd, size)
            press(b"1", "8 cases", "Enter run")
            press(b"a", "Archil needs")
            press(b"\x1b", "Search relevance")
            press(b"f", "Open comparison.json")
            def paste_project_path():
                # In a narrow pane either space in the directory name can wrap.
                frame = press(path, "project/comparison.json▏")
                assert "q h project/comparison.json▏" in " ".join(frame.split()), frame

            paste_project_path()
            press(b"\r", "Enter run", "8 cases")
            original = source.read_bytes()
            source.write_bytes(original+b"\n")
            press(b"\r", "Plan changed")
            source.write_bytes(original)
            assert not (profile / "comparisons/index.sqlite3").exists()
            press(b"\x1b", "Search relevance")
            press(b"f", "Open comparison.json")
            paste_project_path()
            press(b"\r", "Enter run")
            os.write(fd,b"\r\r")
            time.sleep(.25)
            if size[0] == 34:
                press(b"\x1b[F", "Plan SHA-256")
            assert not (profile / "comparisons/index.sqlite3").exists()
            press(b"\r", "VIEW", "q001", "Keep brand")
            press(b"c", "Type then color")
            press(b"c", "Keep brand")
            press(b"j", "VIEW", "q002")
            press(b"p", "KEEP", "q002")
            press(b"n", "FIX", "q006", "t  Preview")
            press(b"t", "Prepare repair")
            press(b"\r", "g Review linked chat")
            press(b"g", "Open linked chat", "11111111")
            bind(session.replace("1111","8888"))
            press(b"\r", "Chat link changed")
            assert not opened.exists()
            bind(session)
            press(b"\x1b", "Enter verify run")
            press(b"\r", "FIX", "q006", "KEEP", "q002")
            press(b"t", "g Review linked chat")
            press(b"g", "Open linked chat")
            press(b"\r", "Chat opened")
            assert opened.read_text().splitlines() == [
                "split", "-b", "fake", "-c", str(project), "--shell=none", "--label",
                "codex chat", "--", str(folder / "codex"), "resume", session]
            [repair] = (profile / "comparisons/repairs").glob("*.json")
            raw = repair.read_bytes()
            repair.write_bytes(raw[:-1]+b"x")
            see("Comparison unavailable")
            repair.write_bytes(raw)
            press(b"\x1b", "Enter verify run")
            press(b"\r", "FIX", "q006")
            receipt = profile / "comparisons/objects" / json.loads(raw)["receipt"]
            body = receipt.read_bytes()
            receipt.write_bytes(body[:-1]+b"x")
            frame = see("Comparison unavailable")
            assert "q006" not in frame and "Keep brand" not in frame
            receipt.write_bytes(body)
            press(b"r", "Enter verify run")
            press(b"\r", "FIX", "q006", "KEEP", "q002")


def simulated(folder, size):
    """Check operator arguments without an SDK, grant, credentials or real backend."""
    app = folder / "stub"
    H["stage"](app)
    (app / "runtime/search_review.py").touch()
    helper = app / "runtime/compare.py"
    helper.write_text("""
from pathlib import Path
import sys, json
action,*args = sys.argv[1:]
run = '2'*32
jobs = [dict(name=k, id=k, file=k+'.py', sha256='x', state='saved', passed=1,
             gained=0,lost=0,critical=0,metrics={},output_sha256='x') for k in ['base','trial']]
plan = dict(name='Stub',path='/example',backend='archil',digest='1'*64,count=1,
            rules=['first','second','third'],candidates=jobs,files=[],calls=4,cap_usd=1,region='test-region',
            changes=[dict(id='trial',file='trial.py',diff='+print(1)')])
if action=='list':
    data=dict(runs=[])
elif action=='preview':
    data=plan if '--archil' in args else dict(plan,backend='local',calls=0,cap_usd=0)
elif action=='show':
    rule='second' if '--rule=second' in args else 'first'
    data=dict(plan,run=run,status='complete',receipt=rule,selected='trial',jobs=jobs,rule=rule,
              graded=['first','second'] if Path('graded').exists() else ['first'],rows=[dict(title='Demo',id='demo',actual='ok',outcome='kept',ok=True)])
    if Path('single').exists():
        data.update(rules=['first'],graded=['first'])
    if Path('child').exists():
        data.update(parent='3'*32,changed='trial',pair_rule='first',pair_check=dict(rows=[]))
    if Path('losses').exists():
        data.update(parent='3'*32,changed='trial',pair_rule='first',pair_check=dict(rows=[]))
        jobs[1].update(previous_lost=4,previous_gained=1)
        for name in ('ordinary','baseline','urgent','another','critical'):
            base = name != 'urgent'
            data['rows'].append(dict(id=name,title=name,ok=False,actual='wrong',expected='right',
                detail='test',previous='prior',previous_ok=name!='baseline',before='base',
                before_ok=base,outcome='lost' if base else 'miss',
                severity='critical' if name in ('urgent','critical') else 'standard'))
        data['count']=len(data['rows'])
elif action=='pair':
    import hashlib
    path=Path('repair.json').resolve()
    body=b'{"test":true}'
    if '--save' in args:
        path.write_bytes(body)
    data=dict(run=run,file='trial.py',project=str(path.parent),rule='first',receipt='first',
              source_sha256='x',path=str(path),digest=hashlib.sha256(body).hexdigest(),
              loss=dict(id='urgent',title='Urgent'),pin=dict(id='demo',title='Demo'),prompt='Test')
else:
    if action=='regrade':
        Path('graded').touch()
    with Path('actions').open('a') as f:
        print(json.dumps([action,*args]),file=f)
    data=dict(run=run)
print(json.dumps(data))
""")
    shutil.copyfile(helper, app / "runtime/comparison_review.py")
    (app / "runtime/comparison_repair.py").write_text(helper.read_text().replace(
        "action,*args = sys.argv[1:]", "action, *args = 'pair', *sys.argv[2:]"))
    actions = app / "actions"
    with patch.dict(os.environ, SIDEWORK_COMPARISON_RELEASE="simulated"):
        with H["terminal"](app, folder / "sim", *size, with_resize=True) as (fd, resize):
            see, press = choose(fd, size)
            press(b"1", "Local", "Enter run")
            press(b"a", "Archil", "4 calls", "$1 series", "test-region", "d Review code")
            press(b"d", "Changes vs base.py", "+print(1)")
            os.write(fd,b"\r")
            time.sleep(.15)
            press(b"\x1b", "Enter run", "Archil")
            other = (95,28) if size[0]==34 else (34,18)
            resize(*other)
            H["controls"](fd,*other)[0]("Compare implementations", "Enter preview")
            resize(*size)
            see("Enter preview")
            assert not actions.exists()
            press(b"1", "Local", "Enter run")
            press(b"a", "Archil", "4 calls")
            press(b"\r", "Archil", "VIEW", "demo")
            press(b"r", "1 Archil verifier", "Enter grade")
            press(b"\r", "Archil", "second", "VIEW", "demo")
            press(b"r", "Archil", "first", "VIEW", "demo")
            press(b"r", "Archil", "second", "VIEW", "demo")
            press(b"r", "Archil", "first", "VIEW", "demo")
            for mode in ("child", "single"):
                press(b"i", "Saved grades")
                marker = app / mode
                marker.touch()
                frame = press(b"\x1b", "VIEW", "demo")
                assert ("r rule" if size[0]==34 else "r Change rule") not in frame, frame
                os.write(fd,b"r")
                time.sleep(.2)
                info = press(b"i", "Saved grades")
                if mode == "child":
                    assert "new series" in info, info
                marker.unlink()
                press(b"\x1b", "VIEW", "demo", "r rule" if size[0]==34 else "r Change rule")
            press(b"i", "Saved grades")
            (app / "losses").touch()
            press(b"\x1b", "Parent +1 −4", "x losses")
            press(b"p", "KEEP", "demo")
            for case in ("urgent", "critical", "ordinary", "another", "urgent"):
                press(b"x", "FIX", case, "KEEP", "demo")
            press(b"\r", "Miss · urgent", "Parent pass → fail", "Baseline · base · Fail")
            press(b"t", "Enter save")
            saved = press(b"\r", "New comparison required", "Repair saved")
            assert "v Check revision" not in saved
            os.write(fd,b"v")
            time.sleep(.2)
            press(b"\x1b", "FIX", "urgent", "KEEP", "demo")
            start, grade = map(json.loads, actions.read_text().splitlines())
            assert start[0]=="run" and start[2:-1]==["--archil","--digest","1"*64,"--key"]
            assert len(start[-1])==32
            assert grade==["regrade","2"*32,"--rule=second","--approve","2"*32]


if __name__ == "__main__":
    if not (ROOT / "runtime/compare.py").is_file():
        print("SKIP · comparison controller is a separate checkout")
        raise SystemExit
    os.environ.pop("SIDEWORK_COMPARISON_RELEASE", None)
    for size in H["SIZES"]:
        with TemporaryDirectory() as tmp:
            simulated(Path(tmp).resolve(), size)
            own(Path(tmp).resolve(), size)
            compare(Path(tmp).resolve(), size)
        print("PASS", size)
