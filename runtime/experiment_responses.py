"""Build inspectable Responses API request data on the controller. There is no HTTP transport here."""
from pathlib import Path

from experiment_catalog import NOTE, NOTE_HASH, parse_cost, pinned
from experiment_exchange import answer_schema
from experiment_grader import TASKS
from experiment_plan import positive, require
from experiment_producer import task_text
from worker import digest, encoded

MODEL = {"provider": "openai", "id": "gpt-6-luna", "reasoning_effort": "high"}
MAX_INPUT_BYTES = 16384
MAX_OUTPUT = 8192
MAX_CENTS = 10
MAX_INPUT_TOKENS = MAX_INPUT_BYTES + 2048
INPUT_NANO_USD = 250  # Upper listed short-context cache write rate per token.
OUTPUT_NANO_USD = 500
PRICES = "https://developers.openai.com/api/docs/pricing"
HOST = "api.openai.com"
PATH = "/v1/responses"
METHOD = "POST"
ENDPOINT = f"https://{HOST}{PATH}"


def requests(spec, cases, root):
    model = spec["model"]
    require(model == MODEL, "Select GPT-6 Luna High for this preview")
    limit = positive(spec["limits"]["max_output_tokens"], MAX_OUTPUT, "max_output_tokens")
    require(limit >= 16, "OpenAI requires at least 16 output tokens")
    schema = answer_schema({"spec": spec, "display": TASKS[spec["task"]]})
    note = pinned(root, NOTE, NOTE_HASH).decode()
    captured = []
    for case in cases:
        for extra in ("", note):
            task = task_text({"case": case, "prompt": spec["prompt"]}, extra)
            body = {
                "model": model["id"], "reasoning": {"effort": model["reasoning_effort"]}, "input": task,
                "max_output_tokens": limit, "store": False, "tools": [], "service_tier": "default",
                "text": {"format": {"type": "json_schema", "name": "daily_refunds", "strict": True,
                                    "schema": schema}},
            }
            require(len(encoded(body)) <= MAX_INPUT_BYTES, "OpenAI input is too long")
            captured.append({"method": METHOD, "url": ENDPOINT, "json": body})
    return captured


def inspect_packets(manifest, cases):
    require("inference" in manifest, "Choose a Responses definition")
    captured = requests(manifest["spec"], cases, Path(manifest["reads"][0]).parent)
    require(manifest["inference"]["request_hashes"] == [digest(encoded(r)) for r in captured],
            "Inputs changed. Inspect the request again.")
    return [{**r, "id": f"job-{i+1}", "body_sha256": digest(encoded(r["json"]))}
            for i, r in enumerate(captured)]


def preview(manifest, cases, root):
    spec = manifest["spec"]
    captured = requests(spec, cases, root)
    cap = parse_cost(spec["limits"]["max_openai_usd"])
    limit = spec["limits"]["max_output_tokens"]
    # Standard USD list rates, conservatively pricing input at cache-write rate. Recheck before enabling.
    # Budget arithmetic in nanodollars. Reserve additional room for request framing.
    per_request = MAX_INPUT_TOKENS * INPUT_NANO_USD + limit * OUTPUT_NANO_USD
    estimate = (len(captured) * per_request + 9_999_999) // 10_000_000
    require(estimate <= cap <= MAX_CENTS, "Check the independent OpenAI cost cap")
    manifest["hashes"]["runner"] = digest(Path(__file__).read_bytes())
    manifest.update(order=list(range(len(captured))), order_seed=None)
    manifest.update(cost_usd="0.00", model_calls=0, limits=spec["limits"], inference={
        "provider": "openai", "enabled": False, "max_input_bytes": MAX_INPUT_BYTES,
        "endpoint": ENDPOINT, "prices": PRICES, "service_tier": "default", "max_input_tokens": MAX_INPUT_TOKENS,
        "bound_nano_usd": per_request, "input_rate_nano_usd": INPUT_NANO_USD, "output_rate_nano_usd": OUTPUT_NANO_USD,
        "max_openai_usd": spec["limits"]["max_openai_usd"], "estimated_cents": estimate,
        "request_hashes": [digest(encoded(request)) for request in captured],
        "cancellation_policy": ("Before approval, decline for zero calls. After approval, cancel unsent jobs. "
                                "An active request may finish. Every reserved attempt counts against the limit. "
                                "No automatic retries."),
        "fields": ["task", "public statement rows", "analyst note for the second variant", "answer schema"],
        "reason": "Needs a separate OpenAI reservation and an existing key.",
    })
