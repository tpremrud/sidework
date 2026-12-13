"""One HTTPS request to a fixed endpoint. Only validated fields cross the controller boundary."""
import http.client
import json
import signal
import ssl

from experiment_plan import no_credentials, require, unique_fields
from experiment_records import validate_output
from experiment_responses import INPUT_NANO_USD, MAX_INPUT_TOKENS, MODEL, OUTPUT_NANO_USD
from worker import digest

MAX_REPLY = 131072
TIMEOUT = 90
REJECTIONS = {400: "Request rejected", 401: "Authentication denied", 403: "Access denied",
              404: "Model unavailable", 429: "Rate or quota limit"}


def post(body, key):
    """Foreground only. No SDK, redirects, retries, environment proxies or logging."""
    def expired(*_):
        raise TimeoutError()

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, TIMEOUT)
    connection = None
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        connection = http.client.HTTPSConnection("api.openai.com", timeout=TIMEOUT, context=context)
        connection.request("POST", "/v1/responses", body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
        })
        reply = connection.getresponse()
        return reply.status, reply.read(MAX_REPLY + 1) if reply.status == 200 else b""
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if connection:
            connection.close()


def usage_for(data, output_limit):
    if type(data) is not dict:
        return None
    incoming, outgoing = data.get("input_tokens"), data.get("output_tokens")
    if not (type(incoming) is int and 0 <= incoming <= MAX_INPUT_TOKENS and
            type(outgoing) is int and 0 <= outgoing <= output_limit):
        return None
    details = data.get("output_tokens_details")
    reasoning = details.get("reasoning_tokens") if type(details) is dict else None
    if reasoning is not None and not (type(reasoning) is int and 0 <= reasoning <= outgoing):
        return None
    return {"input_tokens": incoming, "output_tokens": outgoing, "reasoning_tokens": reasoning,
            "bound_nano_usd": incoming * INPUT_NANO_USD + outgoing * OUTPUT_NANO_USD}


def decode_reply(status, raw, packet, secret):
    """Return an inert answer or a safe reason. Never carry arbitrary API text into evidence."""
    if status != 200:
        return {"status": "uncertain", "reason": REJECTIONS.get(status, "Response unconfirmed")}
    require(type(raw) is bytes and 0 < len(raw) <= MAX_REPLY, "Response unconfirmed")
    data = json.loads(raw.decode(), object_pairs_hook=unique_fields)
    require(type(data) is dict, "Response unconfirmed")
    model = data.get("model")
    effort = data.get("reasoning") or {}
    tier = data.get("service_tier")
    usage = usage_for(data.get("usage"), packet["max_output_tokens"])
    reference = data.get("id")
    metadata = {"response_sha256": digest(raw),
                "id_sha256": digest(reference.encode()) if type(reference) is str and reference else None,
                "model": MODEL["id"] if model == MODEL["id"] else None,
                "effort": "high" if type(effort) is dict and effort.get("effort") == "high" else None,
                "tier": "default" if tier == "default" else None,
                "completion": data.get("status") if data.get("status") in ("completed", "failed", "incomplete") else None,
                "usage": usage}
    if metadata["completion"] != "completed" or data.get("error") is not None:
        return {**metadata, "status": "uncertain", "reason": "Response incomplete"}
    if not metadata["id_sha256"]:
        return {**metadata, "status": "uncertain", "reason": "Missing response ID"}
    if model != MODEL["id"] or not metadata["effort"] or not metadata["tier"]:
        return {**metadata, "status": "uncertain", "reason": "Requested profile unconfirmed"}
    output = data.get("output")
    require(type(output) is list and all(type(x) is dict and x.get("type") in ("reasoning", "message")
                                         for x in output), "Unexpected response item")
    messages = [x for x in output if x["type"] == "message"]
    require(len(messages) == 1 and messages[0].get("role") == "assistant"
            and messages[0].get("status") == "completed", "Expected one completed message")
    content = messages[0].get("content")
    require(type(content) is list and len(content) == 1 and type(content[0]) is dict, "Expected one answer")
    if content[0].get("type") == "refusal":
        return {**metadata, "status": "declined", "reason": "Agent declined"}
    try:
        text = content[0]["text"]
        require(content[0].get("type") == "output_text" and type(text) is str and len(text) <= 12288,
                "Invalid output")
        answer = json.loads(text, object_pairs_hook=unique_fields)
        validate_output(answer, packet["text"]["format"]["schema"])
        decoded = json.dumps(answer, ensure_ascii=False)
        no_credentials(decoded)
        require(secret not in decoded, "Invalid output")
    except (ValueError, KeyError, TypeError, RecursionError):
        return {**metadata, "status": "invalid", "reason": "Invalid answer format"}
    return {**metadata, "status": "answered", "output": answer, "text_sha256": digest(text.encode())}


def receive(transport, body, key):
    try:
        status, raw = transport(body, key)
        return decode_reply(status, raw, json.loads(body), key)
    except Exception:
        # A client timeout or parse failure cannot justify a second send.
        return {"status": "uncertain", "reason": "Response unconfirmed"}
