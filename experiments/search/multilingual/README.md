# Multilingual shopping search

Four development trials compared how the rankers handle Spanish accents, Japanese characters and adjacent word fragments, and product attribute weight. The selected recipe keeps Spanish accent folding and Japanese character bigrams. On the published test split, the equal-locale mean nDCG@10 increased from 0.677318 for title-only BM25 to 0.703864. Across all locales this covers 14,496 queries and 336,373 judged pairs. The US test split had previously been examined. Spanish and Japanese test judgments were first opened after development. [Trial ledger](autoresearch/loop-261208/results.tsv) · [Historical recipe](evidence/recipe.json) · [Mac results](evidence/mac-summary.json) · [Archil results](evidence/archil-100/summary.json)

## Reproduce from source

Use the Git checkout, Python environment and two checksummed Amazon source files described in the [US benchmark](../README.md). Run from the repository root in a POSIX shell. `SOURCE` points to the Parquet directory. Git records the current commit in the development ledger.

```sh
MULTI=experiments/search/multilingual
WORK=$(mktemp -d)
python "$MULTI/prepare_inputs.py" "$SOURCE" "$WORK/data" --split train
python "$MULTI/run_loop.py" "$WORK/data" "$WORK/dev" "$WORK/results.tsv"
python "$MULTI/freeze_recipe.py" "$WORK/data" "$WORK/dev" "$WORK/results.tsv"
python "$MULTI/prepare_inputs.py" "$SOURCE" "$WORK/data" --split test
python "$MULTI/rank_benchmark.py" run "$WORK/data" "$WORK/local" \
  --split test --batches 100 --workers 4 --run-id mlesci-261208-test-v1
python "$MULTI/rank_benchmark.py" verify "$WORK/data" "$WORK/local" \
  --split test --batches 100 --workers 4 --run-id mlesci-261208-test-v1
python "$MULTI/archil_replay.py" "$WORK/data" "$WORK/local" "$WORK/cloud" \
  --batches 100 --run-id mlesci-261208-test-v1
```

The canonical ordered rows are written to `$WORK/local/queries.jsonl`. Their historic SHA-256 is `b1f5f450eec4e039eceb3a2aa999d2ad17bef3b182728484480317e71fd15ed4`. The freeze includes the hash of the US reference receipt. New freezes use the [portable extract](../evidence/scale-1000/receipt.json), which preserves the original receipt digest and row digests. This changes the receipt reference in the freeze. It preserves the selected scoring rules and the ordered-row comparison.

The last command prints a plan. For a fresh cloud replay, set `ARCHIL_API_KEY`, add `--live --disk-id YOUR_DISK_ID --region YOUR_REGION`, and use a new output directory. The runner compares complete row digests before accepting the remote result. The checkout contains aggregate trial results. Each replay generates its own per-case rows and resource receipts.

For the optional independent check, run the same 100-batch local command in a second output directory and dispatch a live attempt. Call `check_fresh.py SECOND_LOCAL --local FIRST_LOCAL --cloud CLOUD --data DATA --us-rows US_QUERIES` with Python. `US_QUERIES` is the US verifier's regenerated `queries.jsonl` file. The check enforces exact agreement between the independent local run, accepted cloud receipt, US projection and the fresh US rows.
