"""One HTTPS request to a fixed endpoint. Only validated fields cross the controller boundary."""
import http.client
import json
import re
import signal
import ssl

from experiment_plan import no_credentials, require, unique_fields
from experiment_records import validate_output
from experiment_responses import HOST, INPUT_NANO_USD, MAX_INPUT_TOKENS, METHOD, MODEL, OUTPUT_NANO_USD, PATH
from worker import digest

MAX_REPLY = 131072
TIMEOUT = 90
REJECTIONS = {400: "Request rejected", 401: "Authentication denied", 403: "Access denied",
              404: "Model unavailable", 429: "Rate or quota limit"}


class NotSent(Exception):
    """The foreground approval was invalidated before the HTTP request."""


def post(body, key, guard):
    """Foreground only. No SDK, redirects, retries, environment proxies or logging."""
    def expired(*_):
        raise TimeoutError()

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, TIMEOUT)
    connection = None
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        connection = http.client.HTTPSConnection(HOST, timeout=TIMEOUT, context=context)
        connection.connect()
        guard()  # TLS negotiation may have outlasted the reservation.
        connection.request(METHOD, PATH, body, headers={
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
    incoming, outgoing, total = (data.get(k) for k in ("input_tokens", "output_tokens", "total_tokens"))
    if not (type(incoming) is int and 0 < incoming <= MAX_INPUT_TOKENS and
            type(outgoing) is int and 0 < outgoing <= output_limit and
            type(total) is int and total == incoming + outgoing):
        return None
    result = {"input_tokens": incoming, "output_tokens": outgoing, "total_tokens": total,
              "bound_nano_usd": incoming * INPUT_NANO_USD + outgoing * OUTPUT_NANO_USD}
    for field, name, limit in (("input_tokens_details", "cached_tokens", incoming),
                               ("output_tokens_details", "reasoning_tokens", outgoing)):
        details = data.get(field, {})
        if type(details) is not dict:
            return None
        count = details.get(name)
        if name in details and not (type(count) is int and 0 <= count <= limit):
            return None
        result[name] = count
    return result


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
    valid_id = type(reference) is str and re.fullmatch("[a-zA-Z0-9_-]{1,256}", reference)
    metadata = {"response_sha256": digest(raw),
                "id_sha256": digest(reference.encode()) if valid_id else None,
                "store": False if data.get("store") is False else None,
                "model": MODEL["id"] if model == MODEL["id"] else None,
                "effort": "high" if type(effort) is dict and effort.get("effort") == "high" else None,
                "tier": "default" if tier == "default" else None,
                "completion": data.get("status") if data.get("status") in ("completed", "failed", "incomplete") else None,
                "usage": usage}
    if metadata["completion"] != "completed" or data.get("error") is not None:
        return {**metadata, "status": "uncertain", "reason": "Response incomplete"}
    if not metadata["id_sha256"]:
        return {**metadata, "status": "uncertain", "reason": "Missing response ID"}
    if metadata["store"] is not False:
        return {**metadata, "status": "uncertain", "reason": "Storage setting unconfirmed"}
    if usage is None:
        return {**metadata, "status": "uncertain", "reason": "Usage unconfirmed"}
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
    except NotSent:
        return {"status": "unsent", "reason": "Stopped before sending"}
    except Exception:
        # A client timeout or parse failure cannot justify a second send.
        return {"status": "uncertain", "reason": "Response unconfirmed"}
