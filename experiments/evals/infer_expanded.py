"""Run the same pinned QA model in batches and retain first-window and overflow scores."""

import argparse
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path
import time

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from prepare import MODEL, MODEL_REV, json_bytes, load_lines, source


def spans(encoded, context, start, end):
    null = float(start[0] + end[0])
    offsets = np.asarray(encoded.offsets)
    indices = np.flatnonzero(
        np.asarray([part == 1 for part in encoded.sequence_ids]) & (offsets[:, 1] > offsets[:, 0])
    )
    if not len(indices):
        raise ValueError("No context tokens")
    endings = np.arange(len(indices))[:, None] + np.arange(30)
    safe = endings.clip(max=len(indices) - 1)
    scores = np.where(endings < len(indices), start[indices, None] + end[indices[safe]], -np.inf)
    best = float(scores.max())
    left, right = max(
        (int(offsets[indices[i], 0]), int(offsets[indices[j], 1]))
        for i, j in np.argwhere(scores == best).tolist()
        for j in (i + j,)
    )
    return {"span": context[left:right], "margin": best - null}


def run_batch(session, batch, pad_id):
    size = max(len(encoded.ids) for _, _, encoded in batch)
    columns = {name: [] for name in ("input_ids", "attention_mask", "token_type_ids")}
    for _, _, encoded in batch:
        padding = size - len(encoded.ids)
        columns["input_ids"].append(encoded.ids + [pad_id] * padding)
        columns["attention_mask"].append(encoded.attention_mask + [0] * padding)
        columns["token_type_ids"].append(encoded.type_ids + [0] * padding)
    feed = {item.name: np.asarray(columns[item.name], dtype=np.int64) for item in session.get_inputs()}
    return session.run(["start_logits", "end_logits"], feed)


def infer(cache, bundle, output):
    start = time.monotonic()
    for name in ("tokenizer.json", "model.onnx"):
        source(cache, name, False)
    tokenizer = Tokenizer.from_file(str(cache / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512, strategy="only_second", stride=96)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(cache / "model.onnx"), options, providers=["CPUExecutionProvider"])
    cases = [row for row in load_lines((bundle / "cases.jsonl").read_bytes()) if row["suite"] == "squad"]
    contexts = {case["id"]: case["input"]["context"] for case in cases}
    pending = []
    results = defaultdict(dict)
    errors = {}
    for case in cases:
        cid = case["id"]
        raw = case["input"]
        try:
            encoded = tokenizer.encode(raw["question"], raw["context"])
            pending.extend((cid, window_index, window)
                           for window_index, window in enumerate([encoded, *encoded.overflowing]))
        except Exception as exc:
            errors[cid] = exc
    pending.sort(key=lambda job: len(job[2].ids))
    for offset in range(0, len(pending), 12):
        batch = pending[offset:offset + 12]
        try:
            all_start, all_end = run_batch(session, batch, tokenizer.token_to_id("<pad>"))
        except Exception as exc:
            for cid, _, _ in batch:
                errors[cid] = exc
            continue
        for (cid, window_index, encoded), a, b in zip(batch, all_start, all_end):
            try:
                results[cid][window_index] = spans(encoded, contexts[cid], a, b)
            except Exception as exc:
                errors[cid] = exc
    rows = []
    for case in cases:
        cid = case["id"]
        if cid in errors:
            exc = errors[cid]
            status = "timeout" if isinstance(exc, TimeoutError) else "error"
            rows.append({"id": cid, "status": status, "detail": f"{type(exc).__name__}: {exc}"})
            continue
        windows = results[cid]
        best = max(windows, key=lambda idx: (windows[idx]["margin"], -idx))
        rows.append({"id": cid, "status": "output", "first": windows[0],
                     "best_window": dict(windows[best], index=best), "window_count": len(windows)})
    with output.open("xb") as handle:
        handle.write(json_bytes({
            "origin": "actual_local_cpu_inference", "model": MODEL, "revision": MODEL_REV,
            "runtime": {name: version(name) for name in ("onnxruntime", "numpy", "tokenizers")},
            "implementation": "512 tokens, 96 token stride, 30 token maximum answer span",
            "wall_s": round(time.monotonic() - start, 3),
            "windows": len(pending), "outputs": rows,
        }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    infer(args.cache, args.bundle, args.output)
