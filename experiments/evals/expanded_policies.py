"""Deterministic scoring policies. Candidate switches affect one decision at a time."""

from decimal import Decimal
from functools import lru_cache
import re

from evaluate import overlap, tokens, tool_prediction


PRIOR = {"wdc": {"threshold": 0.25}, "squad": {"threshold": 0}, "bfcl": {}}

NUMBER = re.compile(
    r"(?<![\w.])[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?:[eE][+-]?\d+)?(?!\w|\.\d)"
)
CODE = re.compile(r"(?=\w*[a-z])(?=\w*\d)[a-z0-9]{4,}")


@lru_cache(maxsize=12000)
def trigrams(title):
    clean = " ".join(re.findall(r"[^\W_]+", (title or "").casefold()))
    return {clean[i:i + 3] for i in range(max(0, len(clean) - 2))}


def wdc_score(inputs, policy):
    a, b = map(tokens, inputs)
    result = overlap(a, b)
    if policy.get("containment"):
        smaller = min(len(a), len(b))
        result = 0.7 * result + (0.3 * len(a & b) / smaller if smaller else 0)
    if policy.get("trigrams"):
        result = 0.6 * result + 0.4 * overlap(*map(trigrams, inputs))
    if policy.get("model_guard"):
        codes_a = {word for word in a if CODE.fullmatch(word)}
        codes_b = {word for word in b if CODE.fullmatch(word)}
        if codes_a and codes_b and codes_a.isdisjoint(codes_b):
            result = 0.0
    return result


def numeric_argument(text, kind):
    if text is None:
        return None
    value = Decimal(text.replace(",", ""))
    if kind == "integer":
        return int(value) if value == value.to_integral_value() else None
    if value.is_finite() and abs(value) <= Decimal("1e308"):
        return float(value)
    return None


def bfcl_call(inputs, policy):
    if not policy:
        return tool_prediction(inputs, True)
    question = inputs["question"]
    question_tokens = tokens(question)

    def similarity(tool):
        name = tokens(tool["name"].replace("_", " "))
        description = tokens(tool["description"])
        if policy.get("name_weight"):
            return 0.65 * overlap(question_tokens, name) + 0.35 * overlap(question_tokens, description)
        return overlap(question_tokens, name | description)

    tool = max(inputs["tools"], key=similarity)
    numbers = iter(match.group() for match in NUMBER.finditer(question))
    strings = iter(re.findall(r'["“]([^"”]+)["”]', question))
    parameters = tool["parameters"]
    output = {}
    for name in parameters["required"]:
        definition = parameters["properties"][name]
        kind = definition["type"]
        value = None
        if kind in {"integer", "float", "number"}:
            value = numeric_argument(next(numbers, None), kind)
        elif kind == "string":
            value = next(strings, None)
            if value is None and policy.get("typed_values"):
                dates = list(re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", question))
                if len(dates) == 1 and ("date" in name or "date" in definition.get("description", "").lower()):
                    value = dates[0].group()
        elif kind in {"boolean", "bool"} and policy.get("typed_values"):
            flags = re.findall(r"\b(true|false)\b", question, re.I)
            if len(flags) == 1:
                value = flags[0].lower() == "true"
        if value is not None:
            output[name] = value
    return [{tool["name"]: output}]


def squad_prediction(case, row, policy):
    raw = row["best_window"] if policy.get("overflow") else row["first"]
    threshold = policy["threshold"]
    if policy.get("quantity_gate") and re.match(r"^how (many|much)\b", case["input"]["question"], re.I):
        if not re.search(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten)\b", raw["span"], re.I):
            return ""
    return raw["span"] if raw["margin"] > threshold else ""


def predict(case, variant, policy, inference):
    suite = case["suite"]
    row = {"id": case["id"], "status": "output", "origin": "deterministic_policy"}
    if suite == "wdc":
        if variant == "baseline":
            titles = [" ".join(re.findall(r"[^\W_]+", (x or "").casefold())) for x in case["input"]]
            value = int(bool(titles[0]) and titles[0] == titles[1])
        else:
            value = int(wdc_score(case["input"], policy) >= policy["threshold"])
    elif suite == "bfcl":
        value = tool_prediction(case["input"], False) if variant == "baseline" else bfcl_call(case["input"], policy)
    elif variant == "baseline":
        value = ""
    else:
        raw = inference.get(case["id"])
        if raw is None:
            return None
        row.update(raw, origin="stored_local_cpu_inference")
        if raw["status"] != "output":
            return row
        value = squad_prediction(case, raw, policy)
    return dict(row, prediction=value)
