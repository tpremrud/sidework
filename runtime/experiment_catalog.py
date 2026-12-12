"""A closed catalog for paired inference. This module never imports a provider SDK."""
import json
from pathlib import Path
import random
import re

from experiment_grader import TASKS
from experiment_plan import directory, fields, positive, read_file, relative, require, treasury_source
from worker import digest, encoded

CATALOG = "treasury/development.json"
CATALOG_HASH = "cf0ea5576b4168642980a05fc74e28789b53b4eefa5648f8b07056e6f453f5dc"
NOTE = "treasury/analyst-v1.md"
NOTE_HASH = "0de717df7795f1b2534068e95025d6182ef09da23e12570ea43294a1973ce22b"
WEIGHTS = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
MODEL = {"provider": "gguf", "id": "qwen2.5-7b-instruct-q4-k-m-v1"}
ASSETS = {
    "llamafile": "5f75c5bb5b4b120e27a8f964d95fab3ccb994099909d6ee512a06b7c33bcdea2",
    WEIGHTS: "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db",
    WEIGHTS.replace("00001", "00002"): "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a",
}
DECODING = {"seed": 191, "temperature": 0, "max_tokens": 512, "context": 8192}
CAP = {"max_exec": 8, "max_units": 16, "vcpu": 4, "memory_mib": 8192,
       "max_bytes": 5_050_000_000, "max_export_bytes": 100_000_000, "keep_bytes": 102400}
# Full month of hot and archived storage, outgoing transfer and 16 compute units, rounded up.
COST_FLOOR_CENTS = 108
ORDER_SEED = 761212
PRODUCER = Path(__file__).with_name("experiment_producer.py")
VERIFIER = Path(__file__).with_name("experiment_verifier.py")


def pinned(root, name, expected):
    data = read_file(root, name, 65536)
    require(digest(data) == expected, "Registered experiment input changed. Restore the original files.")
    return data


def template(value):
    require(isinstance(value, str) and 30 <= len(value.encode()) <= 1200, "Use a short text prompt")
    for token in ("{{case_id}}", "{{source_rows}}"):
        require(value.count(token) == 1, "Use case_id and source_rows once each in the prompt")
        value = value.replace(token, "")
    require(re.fullmatch(r"[\w ,.?()'’:+/\-\n]+", value) and not re.search(r"//|(?:\w+\.)+(com|org|net)\b", value, re.I),
            "Use plain prompt text without URLs, commands or extra fields")


def parse_cost(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]?)\.[0-9]{2}", value),
            "Give max_cost_usd as a quoted dollar amount with two decimal places")
    return int(value.replace(".", ""))


def controller_hash():
    root = Path(__file__).resolve().parent
    files = [*sorted(root.glob("experiment_*.py")), root / "worker.py",
             root.parent / "desktop/parse-experiment.mjs"]
    return digest(encoded({p.name: digest(p.read_bytes()) for p in files}))


def prepare(root, location, raw, spec):
    require(spec["task"] == "daily-refunds-v1" and spec["grader"] == "refund-citations-v1",
            "Choose the registered live task and grader")
    hosted = type(spec["model"]) is dict and spec["model"].get("provider") == "openai"
    require(hosted or spec["model"] == MODEL, "Unsupported model for this runner")
    template(spec["prompt"])
    dataset, compute, limits = spec["dataset"], spec["compute"], spec["limits"]
    fields(dataset, "manifest cases" if hosted else "disk manifest cases", "the prepared dataset")
    if not hosted:
        require(dataset["disk"] == "demo", "Choose a registered Disk alias")
    require(dataset["manifest"] == CATALOG, "Choose the registered statement manifest")
    count = positive(dataset["cases"], 10, "cases")
    registered = json.loads(pinned(root, CATALOG, CATALOG_HASH))["cases"]
    require(count <= len(registered), "Too few prepared cases. Review the registered manifest.")
    fields(compute, "backend max_parallel timeout_seconds retries_per_job", "compute")
    backend = "local" if hosted else "archil-exec"
    require(compute["backend"] == backend, "Use the registered " + backend + " backend")
    positive(compute["max_parallel"], 2, "max_parallel")
    require(compute["timeout_seconds"] == 285, "Use the reviewed timeout of 285 seconds")
    require(type(compute["retries_per_job"]) is int and compute["retries_per_job"] == 0,
            "Use zero producer retries for this runtime")
    require(spec["variants"] == [{"id": "documents"}, {"id": "with-note", "note": "analyst-v1"}],
            "Choose the registered documents and with-note variants")
    fields(limits, "max_jobs max_openai_usd max_output_tokens" if hosted else "max_jobs max_cost_usd", "limits")
    jobs = 2 * count
    require(positive(limits["max_jobs"], 20, "max_jobs") >= jobs, "Job count exceeds max_jobs")
    if not hosted:
        require(parse_cost(limits["max_cost_usd"]) >= COST_FLOOR_CENTS, "The complete run exceeds the cost limit")
    fields(spec["results"], "path", "results")
    dest = relative(spec["results"]["path"])
    require(Path(dest).parts[0] != "treasury", "Keep results separate from statement data")
    try:
        with directory(root, Path(dest).parts):
            pass
    except FileNotFoundError:
        pass
    except OSError:
        raise ValueError("Choose a results folder without links") from None
    cases, sources = [], []
    paths = [str(root / location.name), str(root / CATALOG)]
    hashes = {"yaml": digest(raw), "data": CATALOG_HASH, "note": NOTE_HASH,
              "planner": digest(Path(__file__).read_bytes()), "grader": digest(VERIFIER.read_bytes()),
              "runner": digest(PRODUCER.read_bytes()), "controller": controller_hash()}
    for row in registered[:count]:
        name = "treasury/" + row["file"]
        packet = json.loads(pinned(root, name, row["sha256"]))
        require(packet["case_id"] == row["id"], "Wrong prepared statement")
        source = treasury_source(row["id"], spec["task"])
        source["pdf_sha256"] = packet["pdf_sha256"]
        cases.append({**packet, "source": source["url"]})
        sources.append(source)
        paths.append(str(root / name))
        hashes[row["id"]] = row["sha256"]
    pinned(root, NOTE, NOTE_HASH)
    paths.append(str(root / NOTE))
    order = list(range(jobs))
    random.Random(ORDER_SEED).shuffle(order)
    hashes["cases"] = digest(encoded(cases))
    manifest = {
        "provenance": "Public statements", "reads": paths, "results": str(root / dest),
        "case_ids": [c["case_id"] for c in cases], "sources": sources, "hashes": hashes, "spec": spec,
        "display": {**TASKS[spec["task"]], "grader": spec["grader"],
                    "scope": "All three numbers and six unique daily cells. No explanation grade."},
        "jobs": jobs, "order_seed": ORDER_SEED, "order": order,
    }
    if hosted:
        from experiment_responses import preview
        preview(manifest, cases, root)
    else:
        hashes["assets"] = digest(encoded(ASSETS))
        manifest.update(model_calls=jobs, cost_usd=limits["max_cost_usd"], limits=CAP,
                        assets=ASSETS, decoding=DECODING)
    return {**manifest, "digest": digest(encoded(manifest))}, cases


def request_for(manifest, case, run, slot):
    """Bind the attempt to its slot. Identifiers never appear in the rendered prompt."""
    require(type(slot) is int and 0 <= slot < manifest["jobs"]
            and manifest["case_ids"][slot // 2] == case["case_id"] and re.fullmatch("[0-9a-f]{32}", run),
            "Check the assigned case and job")
    return {"run": run, "slot": slot, "attempt": 1, "case": case, "prompt": manifest["spec"]["prompt"],
            "decoding": manifest["decoding"]}


def assignment(manifest, case, run, slot):
    from experiment_producer import render
    request = request_for(manifest, case, run, slot)
    raw = encoded(request)
    note = pinned(Path(manifest["reads"][0]).parent, NOTE, NOTE_HASH) if slot % 2 else b""
    return raw, {"request_sha": digest(raw), "note_sha": digest(note) if note else None,
                 "prompt_sha": digest(render(request, note.decode()).encode())}
