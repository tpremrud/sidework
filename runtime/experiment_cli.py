"""Experiment commands are independent of the registered project and feed queues."""
import argparse
import sqlite3

from experiment_executor import launch, work
from experiment_plan import plan, require
from experiment_store import cancel, database, get_run, read_runs, submit


def approved(manifest, *, preview=False):
    from experiment_release import Release
    from experiment_transport import prerequisites
    release = Release(manifest)
    try:
        state = release.read()
        check = state["calls"].get("stage", {})
        require(check.get("status") == "completed" and check.get("output") == "verified",
                "Check the staged model and runtime")
        require(state["phase"] == "ready" or (not preview and state.get("run")),
                "Reservation in use. Open the saved run.")
    except (OSError, KeyError, TypeError, AttributeError):
        raise ValueError("Needs a staged Archil reservation") from None
    try:
        prerequisites()  # Local package and metadata only. Never reads the credential.
    except (ImportError, OSError):
        raise ValueError("Check the Archil SDK and private job credential") from None
    return release


def availability(manifest):
    try:
        release = approved(manifest, preview=True)
        return {"ready": True, "approval": release.binding, "checkpoint": release.doc["checkpoint_after_save"]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        reason = str(exc) if type(exc) is ValueError else "Check the local reservation"
        return {"ready": False, "reason": reason}


def daily_view(report):
    """Explain mixed errors and restore filtered Archil citations only on a verified display copy."""
    if not ("daily" in report or "grade" in report):
        return report
    import json
    from experiment_daily import measure
    from experiment_store import checked_bytes, output_name
    from experiment_verifier import unique
    archil = report["backend"] == "archil-exec"
    for job in report["jobs"]:
        if job["state"] != "complete":
            continue
        mixed = ("daily" in report and job["slot"] not in report["daily"]["spelling_only"]
                 and "Wrong period" in job["citation_issues"])
        if not (archil or mixed):
            continue
        raw = checked_bytes(report["manifest"], report["id"], output_name(job), job["output_hash"])
        data = json.loads(raw, object_pairs_hook=unique)
        answer = json.loads(data["raw"], object_pairs_hook=unique) if archil else data["answer"]
        case = report["cases"][job["case_index"]]
        if mixed and any(type(c) is dict and c.get("column") == "Today" for c in answer["evidence"]):
            job["remaining_issues"] = measure(case, answer)["citation_issues"]
        if not archil:
            continue
        rows = {row["id"] for row in case["rows"]}
        job["citations"] = [
            f"{cell['row']} · {cell['column']} · {cell['value']:,}"
            for cell in answer["evidence"][:12]
            if type(cell) is dict and set(cell) == {"row", "column", "value"}
            and type(cell["row"]) is str and cell["row"] in rows
            and cell["column"] in ("today", "Today", "mtd", "fytd") and type(cell["value"]) is int
        ]
    return report


def command(argv, home):
    parser = argparse.ArgumentParser(prog="sidework.py experiment")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("preview").add_argument("path")
    packets = commands.add_parser("requests", help="Inspect exact proposed Responses request bodies offline")
    packets.add_argument("path")
    packets.add_argument("--digest", required=True)
    send = commands.add_parser("export", help="Save a data-only assignment without starting a job")
    send.add_argument("path")
    send.add_argument("--digest", required=True)
    send.add_argument("--key", required=True)
    for action in ("preview-import", "import"):
        receive = commands.add_parser(action, help="Check returned JSON against a previously exported task")
        receive.add_argument("path")
        receive.add_argument("answers")
        if action == "import":
            receive.add_argument("--digest", required=True)
            receive.add_argument("--key", required=True)
    confirm = commands.add_parser("confirm")
    confirm.add_argument("path")
    confirm.add_argument("--digest", required=True)
    confirm.add_argument("--key", required=True)
    confirm.add_argument("--approve-live")
    confirm.add_argument("--approve-openai", help="One active controller approval for this exact digest")
    decline = commands.add_parser("disarm", help="Decline one unclaimed OpenAI reservation")
    decline.add_argument("id")
    decline.add_argument("--digest", required=True)
    confirm.add_argument("--queue-only", action="store_true")
    commands.add_parser("list")
    from experiment_daily import RULE
    review = commands.add_parser("preview-regrade", help="Compare a second local rule on saved answers")
    review.add_argument("id")
    regrade = commands.add_parser("regrade", help="Save a linked local grade without relaunching jobs")
    regrade.add_argument("id")
    regrade.add_argument("--digest", required=True)
    for sub in (review, regrade):
        sub.add_argument("--rule", choices=[RULE], help="Select the optional daily citation check")
    for action in ("show", "work", "cancel", "resume"):
        sub = commands.add_parser(action)
        sub.add_argument("id")
        if action == "show":
            view = sub.add_mutually_exclusive_group()
            view.add_argument("--grade", help="Open a saved linked rule by ID")
            view.add_argument("--explain", action="store_true", help="Identify strict misses due only to Today vs today")
        if action == "resume":
            sub.add_argument("--if-current")
    args = parser.parse_args(argv)
    try:
        if args.action == "disarm":
            from experiment_offers import disarm
            return disarm(home, args.id, args.digest)
        if args.action == "requests":
            from experiment_responses import inspect_packets
            manifest, cases = plan(args.path)
            require(args.digest == manifest["digest"], "Inputs changed. Review the preview again.")
            return inspect_packets(manifest, cases)
        if args.action == "export":
            from experiment_exchange import export
            return export(home, args.path, args.digest, args.key)
        if args.action in ("preview-import", "import"):
            from experiment_exchange import review
            manifest, cases, raw = review(home, args.path, args.answers)
            if args.action == "preview-import":
                return manifest
            require(args.digest == manifest["digest"], "Inputs changed. Review the return again.")
            run, created = submit(home, manifest, cases, args.key, returned=raw)
            if created:
                launch(home, run)
            return {"id": run, "created": created}
        if args.action == "preview":
            manifest = plan(args.path)[0]
            if "inference" in manifest:
                from experiment_offers import availability as hosted_availability
                offer = hosted_availability(home, manifest)
                # Readiness is transient. Keep the digest of the underlying plan stable.
                if offer["ready"]:
                    explanation = ("Intercepted test. No API calls." if offer["mode"] == "intercepted" else
                                   "Live OpenAI. A fresh paid confirmation is required.")
                    manifest["inference"] = {**manifest["inference"], "enabled": True, "reason": explanation}
                return {**manifest, "availability": offer}
            if manifest["spec"]["compute"]["backend"] == "archil-exec":
                return {**manifest, "availability": availability(manifest)}
            return manifest
        if args.action == "list":
            return read_runs(home)
        if args.action in ("preview-regrade", "regrade") or (args.action == "show" and args.grade is not None):
            if getattr(args, "rule", None) == RULE or getattr(args, "grade", None) == RULE:
                from experiment_daily import linked as daily_grade
                result = daily_grade(home, args.id, confirmed_digest=getattr(args, "digest", None),
                                     reopen=args.action == "show")
                return daily_view(result)
            from experiment_regrade import linked
            return linked(home, args.id, confirmed_digest=getattr(args, "digest", None), rule=getattr(args, "grade", None))
        if args.action == "show":
            result = read_runs(home, args.id)
            if args.explain:
                from experiment_daily import explain
                return daily_view(explain(result))
            return result
        if args.action in ("cancel", "resume"):
            run = read_runs(home, args.id)
            require(run["status"] != "damaged", "Restore the original evidence first")
            if args.action == "resume":
                if args.if_current is not None:
                    require(args.if_current == f"{run['status']}:{run['cursor']}", "Run changed. Check the latest step.")
                require(run["backend"] != "archil-exec" or run["status"] != "running",
                        "This experiment already has a controller")
            if (args.action == "resume" and run["backend"] == "archil-exec"
                    and run["status"] in ("queued", "interrupted") and not run["cancel_requested"]
                    and all(j["state"] == "queued" and not j["attempt"] for j in run["jobs"])):
                # A crash can leave the queue committed but the grant unclaimed.
                release = approved(run["manifest"])
                with database(home) as db:
                    key = get_run(db, args.id)["confirmation"]
                release.claim(home, key, expected=args.id)
            if "hosted" in run["manifest"] and not run["finished_at"]:
                from experiment_store import controller_present
                if args.action == "cancel":
                    cancel(home, args.id)
                if not controller_present(home, args.id):
                    launch(home, args.id)  # Keyless settlement only.
                return {"id": args.id}
            if not run["finished_at"] and (args.action == "resume" or cancel(home, args.id)):
                launch(home, args.id)
            return {"id": args.id}
        if args.action == "work":
            work(home, args.id)
            return {"id": args.id}
        # A file can disappear or become malformed between preview and confirmation.
        # This is a known pre-submission failure, distinct from a lost launch reply.
        try:
            manifest, cases = plan(args.path)
        except (OSError, ValueError):
            raise ValueError("Inputs changed. Refresh the preview to check the files.") from None
        require(args.digest == manifest["digest"], "Inputs changed. Refresh the preview to check the files.")
        if "inference" in manifest:
            from experiment_offers import authorized_plan
            require(args.approve_openai and not args.queue_only and not args.approve_live,
                    "OpenAI needs a separate foreground confirmation.")
            approved_run = authorized_plan(home, manifest, cases, args.approve_openai)
            run, created = submit(home, approved_run, cases, args.key)
            return {"id": run, "created": created}
        require(args.approve_openai is None, "This file has no OpenAI reservation")
        if manifest["spec"]["compute"]["backend"] == "archil-exec":
            require(args.approve_live and not args.queue_only, "Confirm the live reservation separately")
            release = approved(manifest)
            require(args.approve_live == release.binding, "Reservation changed. Review again.")
            with release.registering(home, args.key) as (run, first):
                if first:
                    run, created = submit(home, manifest, cases, args.key, approved_id=run)
                else:
                    saved = read_runs(home, run)
                    require(saved["status"] != "damaged" and saved["manifest"]["digest"] == manifest["digest"],
                            "Check the original saved run")
                    created = False
        else:
            require(args.approve_live is None, "This file runs locally only")
            run, created = submit(home, manifest, cases, args.key)
        if created and not args.queue_only:
            launch(home, run)
        return {"id": run, "created": created}
    except (OSError, sqlite3.Error):
        raise ValueError("Check the experiment library and folder permissions") from None
