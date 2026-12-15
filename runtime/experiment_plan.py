"""Resolve an experiment without touching a provider, a library or an output directory."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from experiment_grader import TASKS
from worker import digest, encoded

PARSER = Path(__file__).resolve().parents[1] / "desktop/parse-experiment.mjs"
MAX_YAML = 16384
MAX_DATA = 524288
MAX_CASES = 10
KNOWN_DATA = {
    "b7ba65d212a1cf3e05ccc9ec5db8d5d2f1e9f238c1f69927d46840ca0f477fc3": "Numeric replay",
    "7b69ab74426c4e9ec5d3c8e8da04b001e8df3cbb50eac42a19b040f5aa571fb9": "Recorded answers",
    "1c5bd2a6031cf76e8b8f6335d91c5c3b69cc9d259e83dfbc3ff744218c4b871a": "Recorded answers",
    "a25faefa9e1b0dca52bff92f552074720314268323c5795e6f65435285769443": "Synthetic control",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(data, keys, label):
    require(type(data) is dict and set(data) == set(keys.split()), f"Check the fields in {label}")


def positive(value, limit, label):
    require(type(value) is int and 1 <= value <= limit, f"Choose 1–{limit} for {label}")
    return value


def relative(value, suffix=""):
    require(isinstance(value, str) and 0 < len(value) <= 240, "Use a relative path beside the YAML")
    name = value.removeprefix("./")
    require(name.endswith(suffix) and all(re.fullmatch(r"[\w-][\w .-]{0,100}", part)
                                          for part in name.split("/")),
            "Use a relative path inside the YAML folder")
    return name


@contextmanager
def directory(root, parts=(), create=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    fd = os.open(root, flags)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_at(fd, name, limit):
    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(handle, "rb") as stream:
        require(stat.S_ISREG(os.fstat(handle).st_mode), "Choose a regular input file")
        raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, f"Input must be between 1 and {limit} bytes")
    return raw


def read_file(root, name, limit):
    path = Path(name)
    try:
        with directory(root, path.parts[:-1]) as fd:
            return read_at(fd, path.name, limit)
    except OSError:
        raise ValueError("Check the input file and permissions. Links are unsupported.") from None


def no_credentials(value):
    require(not re.search(r"(?i)(?:(?:sk-|glpat-|xox[baprs]-|github_pat_)[\w-]{8,}|gh[pousr]_\w{10,}"
                          r"|(?:AKIA|ASIA)[A-Z0-9]{16}|-----BEGIN [\w ]*KEY"
                          r"|bearer\s+\S{6,}|(?:api[_ -]?key|password|token)\s*[=:]\s*\S+)", value),
            "Remove credentials from the experiment")


def definition(raw):
    try:
        proc = subprocess.run(["node", str(PARSER)], input=raw.decode("utf-8"), text=True,
                              timeout=4, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env={"PATH": os.environ.get("PATH", os.defpath)})
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Check Node 22+ and install the desktop dependencies") from None
    except UnicodeError:
        raise ValueError("Choose a UTF-8 YAML file") from None
    require(proc.returncode == 0, "Check YAML syntax, duplicate keys, tags, aliases and document count")
    return json.loads(proc.stdout)


def unique_fields(items):
    require(len(dict(items)) == len(items), "Remove duplicate JSON keys")
    return dict(items)


def amounts(values, keys):
    fields(values, keys, "the amounts")
    require(all(type(n) is int and 0 <= n <= 10**12 for n in values.values()), "Use whole nonnegative amounts")


def validate_refund(case):
    require(case["units"] == "USD millions", "Use USD millions")
    eft = "business_eft individual_eft"
    amounts(case["table_II"], eft)
    amounts(case["table_V"], eft + " business_checks individual_checks")
    require(all(v == case["table_V"][k] for k, v in case["table_II"].items()),
            "Source tables disagree on the EFT rows")


def saved_cases(data, count, variants, task):
    display = TASKS[task]
    try:
        cases = [json.loads(line, object_pairs_hook=unique_fields) for line in data.decode().splitlines()]
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise ValueError("Check the JSONL data and duplicate fields") from None
    require(len(cases) == count, "Dataset count must match the requested cases")
    for case in cases:
        no_credentials(json.dumps(case, ensure_ascii=False))
        fields(case, "case_id units saved_answers source " + display["fields"], "a saved case")
        require(type(case["case_id"]) is str and re.fullmatch(r"[\w.-]{1,48}", case["case_id"]),
                "Choose a short case ID")
        fields(case["saved_answers"], " ".join(variants), "saved answers")
        for answer in case["saved_answers"].values():
            amounts(answer, " ".join(display["labels"]))
        if task == "word-count-v1":
            require(case["source"] == "Inline control" and case["units"] == "words", "Use an inline word control")
            require(type(case["text"]) is str and 1 <= len(case["text"]) <= 2000 and case["text"].isprintable(),
                    "Use a short sentence")
        else:
            require(type(case["source"]) is str and re.fullmatch(r"https://github\.com/tpremrud/sidework/blob/"
                    r"[0-9a-f]{40}/experiments/[\w./-]+", case["source"]), "Use a pinned SideWork evidence link")
            if task == "daily-refunds-v1":
                validate_refund(case)
            else:
                require(case["units"] == "USD millions", "Use USD millions")
                amounts(case["deposits"], "today mtd fytd")
    require(len({c["case_id"] for c in cases}) == count, "Case IDs must be unique")
    return cases


def treasury_source(case_id, task):
    pages = {"daily-refunds-v1": "Tables II and V · pp. 1, 3",
             "customs-deposits-v1": "Table II · deposits"}
    return {"label": "Daily Treasury Statement · " + pages[task],
            "url": "https://fiscaldata.treasury.gov/static-data/published-reports/dts/"
                   + "DailyTreasuryStatement_" + case_id.replace("-", "") + ".pdf"}


def plan(path):
    require(not str(path).startswith("~") or str(path).startswith("~/"), "Choose your own YAML folder")
    location = Path(path).expanduser()
    require(location.name.endswith((".yaml", ".yml", ".yaml.example")), "Choose .yaml, .yml or .yaml.example")
    require(not re.search(r"[\x00-\x1f\x7f]", str(location)), "Check the YAML path")
    try:
        root = location.parent.resolve()
    except (OSError, RuntimeError):
        raise ValueError("Check the YAML folder") from None
    no_credentials(str(root / location.name))
    raw = read_file(root, location.name, MAX_YAML)
    spec = definition(raw)
    no_credentials(json.dumps(spec, ensure_ascii=False))
    require(type(spec) is dict, "Use an experiment mapping")
    live = spec.get("runner") == "paired-llm-v1"
    keys = "version name task dataset runner variants grader compute results limits"
    fields(spec, keys + (" model prompt" if live else ""), "the experiment")
    require(type(spec["version"]) is int and spec["version"] == 1, "Use version 1")
    require(type(spec["name"]) is str and re.fullmatch(r"[\w ,.?()'-]{1,90}", spec["name"]), "Use a short title")
    if live:
        from experiment_catalog import prepare
        return prepare(root, location, raw, spec)
    require(spec["runner"] == "score-saved-v1", "Choose a registered runner")
    require(type(spec["task"]) is str and spec["task"] in TASKS and spec["grader"] == TASKS[spec["task"]]["grader"],
            "Choose a supported task and grader")
    dataset, compute, limits = spec["dataset"], spec["compute"], spec["limits"]
    fields(dataset, "path cases", "the local dataset")
    count = positive(dataset["cases"], MAX_CASES, "cases")
    name = relative(dataset["path"], ".jsonl")
    fields(spec["results"], "path", "local results")
    results = relative(spec["results"]["path"])
    require(results != name, "Keep results separate from the dataset")
    try:
        with directory(root, Path(results).parts):
            pass
    except FileNotFoundError:
        pass
    except OSError:
        raise ValueError("Choose a results folder without links") from None
    fields(compute, "backend max_parallel timeout_seconds retries_per_job", "compute")
    require(compute["backend"] == "local", "Use the local backend for saved answers")
    positive(compute["max_parallel"], 4, "max_parallel")
    positive(compute["timeout_seconds"], 15, "timeout_seconds")
    require(type(compute["retries_per_job"]) is int and compute["retries_per_job"] == 0,
            "Use zero retries for local scoring")
    require(type(spec["variants"]) is list and len(spec["variants"]) == 2, "Choose two variants")
    variants = []
    for item in spec["variants"]:
        fields(item, "id", "each saved variant")
        variant = item["id"]
        require(type(variant) is str and re.fullmatch(r"[a-z][a-z0-9-]{0,27}", variant)
                and variant not in variants, "Use two distinct variant IDs")
        variants.append(variant)
    fields(limits, "max_jobs max_cost_usd", "limits")
    jobs = count * len(variants)
    require(positive(limits["max_jobs"], 20, "max_jobs") >= jobs, "Job count exceeds max_jobs")
    require(limits["max_cost_usd"] == "0.00", 'Use "0.00" for local scoring')
    data = read_file(root, name, MAX_DATA)
    cases = saved_cases(data, count, variants, spec["task"])
    manifest = {
        "provenance": KNOWN_DATA.get(digest(data), "Custom data"),
        "display": TASKS[spec["task"]], "spec": spec,
        "reads": [str(root / location.name), str(root / name)], "results": str(root / results),
        "hashes": {"yaml": digest(raw), "data": digest(data), "cases": digest(encoded(cases)),
                   "grader": digest(Path(__file__).with_name("experiment_grader.py").read_bytes())},
        "case_ids": [c["case_id"] for c in cases], "jobs": jobs, "model_calls": 0, "cost_usd": "0.00",
    }
    if manifest["provenance"] in ("Recorded answers", "Numeric replay"):
        manifest["sources"] = [treasury_source(c["case_id"], spec["task"]) for c in cases]
    return {**manifest, "digest": digest(encoded(manifest))}, cases
