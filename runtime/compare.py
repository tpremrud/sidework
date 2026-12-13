"""Compare trusted project implementations, then recheck a single revision."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parent
if sys.flags.isolated:
    sys.path.insert(0, str(HERE))
from comparison_runner import load_recipe, execute, grade
from comparison_store import (
    directory,
    database,
    checked_id,
    encode,
    event,
    exclusive,
    get,
    lookup,
    now,
    outputs,
    put,
    require,
    sha,
    status,
)


def engine():
    return sha(
        b"".join(
            (HERE / name).read_bytes()
            for name in ("compare.py", "comparison_store.py", "comparison_runner.py")
        )
    )


def describe(file, archil=False):
    path = Path(file).expanduser().absolute()
    recipe = load_recipe(path)
    cfg = recipe["config"]
    names = {row["id"]: row["title"] for row in recipe["cases"]}
    hashes = recipe["hashes"]
    plan = dict(
        config=cfg,
        path=str(path),
        backend="archil" if archil else "local",
        library=str(directory()),
        hashes=hashes,
        titles=names,
        rule=cfg["rules"][0],
        parent=None,
        engine=engine(),
    )
    if archil:
        import comparison_archil

        plan["cloud"] = comparison_archil.preview(plan)
    return plan, recipe["files"]


def preview(plan, files):
    cfg = plan["config"]
    cloud = plan.get("cloud", {})
    return dict(
        name=cfg["name"],
        path=plan["path"],
        backend=plan["backend"],
        digest=sha(encode(plan)),
        count=len(plan["titles"]),
        rules=cfg["rules"],
        candidates=[dict(c, sha256=plan["hashes"][c["file"]]) for c in cfg["candidates"]],
        files=[dict(file=k, sha256=plan["hashes"][k], bytes=len(v)) for k, v in files.items()],
        calls=cloud.get("calls", 0),
        cap_usd=cloud.get("cap_usd", 0),
    )


def launch(run, fd):
    # Hold the same lock in the detached controller across the client's exit.
    command = [sys.executable, "-IB", str(HERE / "compare.py"), "_worker", run, str(fd)]
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(fd,),
        start_new_session=True,
    )


def submit(plan, files, digest, key):
    token = sha(encode(plan))
    require(digest == token, "Plan changed. Preview again.")
    checked_id(key)
    for name, code in files.items():
        require(put(code) == plan["hashes"][name], "Changed input")
    snapshot = put(encode(plan))
    run = uuid4().hex
    with closing(database(True)) as db, exclusive(run) as fd:
        with db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT id,plan FROM runs WHERE request=?", (key,)).fetchone()
            if old:
                require(old["plan"] == token, "Confirmation already used")
                return dict(run=old["id"])
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,'running','')", (run, key, token, snapshot, now())
            )
            event(db, run, "approved", digest=token)
        launch(run, fd)
    return dict(run=run)


def verify_inputs(plan):
    return {name: get(digest) for name, digest in plan["hashes"].items()}


def compute_grades(plan, files, raw, rule):
    cfg = plan["config"]
    require(rule in cfg["rules"], "Unknown grading rule")
    return {
        slot: grade(files[cfg["grader"]], files[cfg["cases"]], files[cfg["references"]], data, rule)
        for slot, data in raw.items()
    }


def save_grade(db, run, plan, files, rule, remote=None):
    hashes = outputs(db, run)
    slots = [c["id"] for c in plan["config"]["candidates"]]
    require(set(slots) == hashes.keys(), "Incomplete comparison")
    raw = {slot: get(hashes[slot]) for slot in slots}
    scores = compute_grades(plan, files, raw, rule)
    receipt = dict(
        run=run, rule=rule, plan=sha(encode(plan)), outputs=hashes, grades=scores, created=now()
    )
    if remote:
        receipt["cloud"] = remote.verify(raw, rule, scores)
    for key in hashes.values():
        get(key)
    checksum = put(encode(receipt))
    with db:
        db.execute("INSERT INTO grades VALUES(?,?,?)", (run, rule, checksum))
        event(db, run, "graded", rule=rule, receipt=checksum)


def finish(db, run, state, reason=""):
    with db:
        db.execute("UPDATE runs SET status=?,blocker=? WHERE id=?", (state, reason, run))
        event(db, run, state, reason=reason)


def collect(db, run, plan, files, remote=None):
    cfg = plan["config"]
    inputs = files[cfg["cases"]]
    existing = outputs(db, run)
    for value in existing.values():
        get(value)
    todo = [c for c in cfg["candidates"] if c["id"] not in existing]
    if remote:
        remote.prepare(files, todo)
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = {}
        for c in todo:
            slot = c["id"]
            with db:
                event(db, run, "started", slot=slot)
            code = files[c["file"]]
            f = (
                pool.submit(remote.run, slot, code, inputs)
                if remote
                else pool.submit(execute, code, inputs)
            )
            pending[f] = slot
        failures = []
        for f in as_completed(pending):
            slot = pending[f]
            try:
                digest = put(f.result())
            except Exception:
                with db:
                    event(db, run, "failed", slot=slot)
                failures.append(slot)
                continue
            with db:
                db.execute("INSERT INTO outputs VALUES(?,?,?)", (run, slot, digest))
                event(db, run, "saved", slot=slot, sha256=digest)
        require(not failures, "Check the failed implementation")
    save_grade(db, run, plan, files, plan["rule"], remote)
    finish(db, run, "complete")


def worker(run, fd):
    require(
        os.path.samestat(os.fstat(fd), (directory() / "locks" / checked_id(run)).stat()),
        "Missing controller lock",
    )
    with closing(database(True)) as db:
        record, plan = lookup(db, run)
        require(record["status"] == "running" and status(record) == "running", "Inactive controller")
        try:
            require(engine() == plan["engine"], "Controller changed")
            files = verify_inputs(plan)
            if plan["backend"] == "archil":
                import comparison_archil

                with comparison_archil.session(plan, run) as remote:
                    collect(db, run, plan, files, remote)
            else:
                collect(db, run, plan, files)
        except Exception as exc:
            reason = (
                str(exc)
                if isinstance(exc, (ValueError, RuntimeError))
                else "Check saved files and controller"
            )
            finish(db, run, "incomplete", reason[:180])
            raise


def summary(record, plan):
    return dict(
        run=record["id"],
        name=plan["config"]["name"],
        created=record["created"],
        backend=plan["backend"],
        count=len(plan["titles"]),
        parent=plan["parent"],
        status=status(record),
    )


def history():
    if not (directory() / "index.sqlite3").exists():
        return dict(runs=[])
    with closing(database()) as db:
        rows = db.execute("SELECT * FROM runs ORDER BY rowid DESC").fetchall()
        return dict(runs=[summary(r, json.loads(get(r["snapshot"]))) for r in rows])


def report(db, run, plan, rule):
    row = db.execute("SELECT hash FROM grades WHERE run=? AND rule=?", (run, rule)).fetchone()
    require(row, "No saved grade for this rule")
    receipt = json.loads(get(row["hash"]))
    hashes = outputs(db, run)
    require(
        receipt["outputs"] == hashes
        and receipt["run"] == run
        and receipt["rule"] == rule
        and receipt["plan"] == sha(encode(plan)),
        "Grade does not match the run",
    )
    for digest in hashes.values():
        get(digest)
    return row["hash"], receipt


def show(db, run, rule=None, candidate=None):
    db.execute("BEGIN")
    record, plan = lookup(db, run)
    cfg = plan["config"]
    selected = candidate or plan.get("changed") or cfg["candidates"][1]["id"]
    rule = rule or plan["rule"]
    require(
        rule in cfg["rules"] and selected in [c["id"] for c in cfg["candidates"]], "Unknown selection"
    )
    view = summary(record, plan)
    hashes = outputs(db, run)
    events = db.execute("SELECT kind,data FROM events WHERE run=? ORDER BY rowid", (run,))
    states = {
        json.loads(e["data"])["slot"]: e["kind"] for e in events if e["kind"] in ("started", "failed")
    }
    graded = [r[0] for r in db.execute("SELECT rule FROM grades WHERE run=? ORDER BY rowid", (run,))]
    view.update(
        path=plan["path"],
        rules=cfg["rules"],
        graded=graded,
        rule=rule,
        selected=selected,
        jobs=[],
        rows=[],
        blocker=record["blocker"],
        digest=record["plan"],
        receipt=None,
    )
    for c in cfg["candidates"]:
        slot = c["id"]
        state = states.get(slot, "queued")
        if slot in hashes:
            state = "saved"
        elif state == "started":
            state = "running" if view["status"] == "running" else "failed"
        view["jobs"].append(
            dict(
                c,
                sha256=plan["hashes"][c["file"]],
                state=state,
                output_sha256=hashes.get(slot),
                metrics={},
                passed=0,
            )
        )
    if view["status"] != "complete":
        return view
    verify_inputs(plan)
    view["receipt"], receipt = report(db, run, plan, rule)
    scores = receipt["grades"]
    if "cloud" in receipt:
        view["cloud"] = receipt["cloud"]
    index = {}
    for job in view["jobs"]:
        score = scores[job["id"]]
        job["metrics"] = score["metrics"]
        job["passed"] = sum(r["ok"] for r in score["rows"])
        index[job["id"]] = {r["id"]: r for r in score["rows"]}
    baseline = index[view["jobs"][0]["id"]]
    for key, title in plan["titles"].items():
        old = baseline[key]
        new = index[selected][key]
        outcome = (
            ("kept" if old["ok"] else "gained") if new["ok"] else ("lost" if old["ok"] else "miss")
        )
        view["rows"].append(
            dict(new, title=title, before=old["actual"], before_ok=old["ok"], outcome=outcome)
        )
    return view


def arguments():
    root = argparse.ArgumentParser(allow_abbrev=False)
    commands = root.add_subparsers(dest="action", required=True)

    def command(name, *keys):
        p = commands.add_parser(name, allow_abbrev=False)
        for key in keys:
            p.add_argument(key)
        return p

    command("list")
    command("_worker", "run", "fd")
    for name in ("preview", "run"):
        p = command(name, "file")
        p.add_argument("--archil", action="store_true")
        if name == "run":
            p.add_argument("--key", required=True)
            p.add_argument("--digest", required=True)
    p = command("show", "run")
    p.add_argument("--rule")
    p.add_argument("--candidate")
    return root.parse_args()


def main(args):
    if args.action == "_worker":
        return worker(args.run, int(args.fd))
    if args.action == "list":
        return history()
    if args.action == "show":
        with closing(database()) as db:
            return show(db, args.run, args.rule, args.candidate)
    plan, files = describe(args.file, args.archil)
    if args.action == "preview":
        return preview(plan, files)
    return submit(plan, files, args.digest, args.key)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        result = main(arguments())
        if result is not None:
            sys.stdout.buffer.write(encode(result) + b"\n")
    except Exception as exc:
        message = (
            str(exc)
            if isinstance(exc, (ValueError, RuntimeError))
            else "Check the comparison library and Python setup"
        )
        print(json.dumps(dict(error=message[:240])))
        sys.exit(1)
