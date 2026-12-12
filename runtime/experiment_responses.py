"""Build inspectable Responses API request data on the controller. There is no HTTP transport here."""
from pathlib import Path

from experiment_catalog import NOTE, NOTE_HASH, parse_cost, pinned
from experiment_plan import positive, require
from experiment_producer import task_text
from worker import digest, encoded

MODEL = {"provider": "openai", "id": "gpt-6-luna", "reasoning_effort": "high"}
MAX_INPUT_BYTES = 16384
MAX_OUTPUT = 8192
MAX_CENTS = 2000
ENDPOINT = "https://api.openai.com/v1/responses"


def requests(spec, cases, root):
    model = spec["model"]
    require(model == MODEL, "Select GPT-6 Luna High for this preview")
    limit = positive(spec["limits"]["max_output_tokens"], MAX_OUTPUT, "max_output_tokens")
    note = pinned(root, NOTE, NOTE_HASH).decode()
    captured = []
    for case in cases:
        for extra in ("", note):
            task = task_text({"case": case, "prompt": spec["prompt"]}, extra)
            require(len(task.encode()) <= MAX_INPUT_BYTES, "OpenAI input is too long")
            captured.append({"method": "POST", "url": ENDPOINT, "json": {
                "model": model["id"], "reasoning": {"effort": model["reasoning_effort"]}, "input": task,
                "max_output_tokens": limit, "store": False,
            }})
    return captured


def preview(manifest, cases, root):
    spec = manifest["spec"]
    captured = requests(spec, cases, root)
    cap = parse_cost(spec["limits"]["max_openai_usd"])
    limit = spec["limits"]["max_output_tokens"]
    # Standard USD list rates, conservatively pricing input at cache-write rate. Recheck before enabling.
    # Budget arithmetic in nanodollars. Reserve additional room for request framing.
    per_request = (MAX_INPUT_BYTES + 2048) * 125 + limit * 500
    estimate = (len(captured) * per_request + 9_999_999) // 10_000_000
    require(estimate <= cap <= MAX_CENTS, "Check the independent OpenAI cost cap")
    manifest["hashes"]["runner"] = digest(Path(__file__).read_bytes())
    manifest.update(cost_usd="0.00", model_calls=0, limits=spec["limits"], inference={
        "provider": "openai", "enabled": False, "max_input_bytes": MAX_INPUT_BYTES,
        "max_openai_usd": spec["limits"]["max_openai_usd"], "estimated_cents": estimate,
        "request_hashes": [digest(encoded(request)) for request in captured],
        "reason": "Preview only. Needs a separate OpenAI reservation and an existing key.",
    })
