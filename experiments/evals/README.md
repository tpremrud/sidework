# Three published evaluations

The same harness evaluates product matching with WDC Products, question answering with SQuAD 2.0, and offline tool calling with Berkeley BFCL. A Mac originally performed the model inference. A fresh Archil worker scored the saved predictions and checked how the scores change if a response is missing. [Recorded smoke scores](evidence/dec8-evals-v1/complete-report.json) · [Omission comparison](evidence/dec8-evals-v1/omission-report.json) · [Expanded evaluation](EXPANDED.md)

The smoke run uses 24 cases per suite. The WDC matcher scores title overlap. SQuAD uses the published quantized TinyRoBERTa model. BFCL predicts tool names and arguments using deterministic rules and checks the calls against Berkeley’s AST checker. The package includes experiment code, aggregate reports, policy choices and upstream checksums. Inputs, model weights, per-case outputs and the complete browser or cloud traces are generated or kept locally.

## Reproduce the smoke run

From the repository root in a POSIX shell, use a Python virtual environment with `numpy==2.4.6`, `onnxruntime==1.32.0` and `tokenizers==0.23.3`. The historic environment also used `archil==0.26.1` for live cloud verification. The BFCL wheel and the upstream SQuAD scorer are fetched as checksummed inputs. The runner selects the necessary scorer files.

```sh
EVAL=experiments/evals
WORK=$(mktemp -d)
CACHE="$WORK/cache"
python -B "$EVAL/test_numeric_calls.py"
python -B "$EVAL/prepare.py" "$CACHE" "$WORK/smoke" --fetch --fetch-model
python -B "$EVAL/infer.py" "$CACHE" "$WORK/smoke"
python -B "$EVAL/evaluate.py" run "$WORK/smoke" "$WORK/complete"
python -B "$EVAL/evaluate.py" verify "$WORK/smoke" "$WORK/complete"
python -B "$EVAL/evaluate.py" run "$WORK/smoke" "$WORK/omission" --omit-abstention
python -B "$EVAL/evaluate.py" verify "$WORK/smoke" "$WORK/omission"
```

For an offline run, point `CACHE` at previously downloaded files and omit both fetch flags. Use a new work directory. The verifier reports how many results were expected, scored and missing. An omitted response has a different meaning from a model that explicitly abstained.

## Upstream sources

- WDC Products uses published pairwise matches from the 80% corner-case release. Its publisher offers the source archive directly. [WDC benchmark](https://webdatacommons.org/largescaleproductcorpus/wdc-products/)
- SQuAD 2.0 from Rajpurkar, Jia and Liang is distributed under CC BY-SA 4.0. The harness uses the public development split and upstream scoring functions. [Dataset and license](https://rajpurkar.github.io/SQuAD-explorer/) · [Model revision](https://huggingface.co/onnx-community/tinyroberta-squad2-ONNX/tree/7c9f69b7e6228375169a4553bcfa6639152e3a69)
- The Berkeley Function Calling Leaderboard dataset uses Apache 2.0. The benchmark takes the non-live single-turn multiple-function category from `bfcl-eval==2026.3.23`. [Dataset card](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard) · [Pinned URLs and SHA-256 digests](evidence/dec8-evals-v1/sources.json)
