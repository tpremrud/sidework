"""Run CPU extractive QA and save predictions that can be scored offline."""

import argparse
from importlib.metadata import version
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from prepare import MODEL, MODEL_REV, json_bytes, load_lines, source


def extract(session, tokenizer, question, context):
    encoded = tokenizer.encode(question, context)
    columns = {
        "input_ids": encoded.ids, "attention_mask": encoded.attention_mask,
        "token_type_ids": encoded.type_ids,
    }
    feed = {item.name: np.array([columns[item.name]], dtype=np.int64) for item in session.get_inputs()}
    start, end = session.run(["start_logits", "end_logits"], feed)
    start, end = start[0], end[0]
    null_score = float(start[0] + end[0])
    context_indices = [
        i for i, part in enumerate(encoded.sequence_ids)
        if part == 1 and encoded.offsets[i][1] > encoded.offsets[i][0]
    ]
    best, left, right = max(
        (float(start[i] + end[j]), encoded.offsets[i][0], encoded.offsets[j][1])
        for index, i in enumerate(context_indices)
        for j in context_indices[index:index + 30]
    )
    return {"span": context[left:right], "margin": best - null_score,
            "truncated_context": bool(encoded.overflowing)}


def infer(cache, bundle):
    for name in ("tokenizer.json", "model.onnx"):
        source(cache, name, False)
    tokenizer = Tokenizer.from_file(str(cache / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512, strategy="only_second")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(cache / "model.onnx"), options, providers=["CPUExecutionProvider"])
    rows = []
    for case in load_lines((bundle / "cases.jsonl").read_bytes()):
        if case["suite"] != "squad":
            continue
        try:
            raw = extract(session, tokenizer, **case["input"])
            rows.append({"id": case["id"], "status": "output", "raw": raw})
        except Exception as exc:
            rows.append({"id": case["id"], "status": "timeout" if isinstance(exc, TimeoutError) else "error",
                         "detail": f"{type(exc).__name__}: {exc}"})
    with (bundle / "inference.json").open("xb") as handle:
        handle.write(json_bytes({
            "origin": "actual_local_cpu_inference", "model": MODEL, "revision": MODEL_REV,
            "implementation": "best context span up to 30 tokens versus CLS null logits",
            "runtime": {name: version(name) for name in ("onnxruntime", "tokenizers", "numpy")},
            "outputs": rows,
        }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    infer(args.cache, args.bundle)
