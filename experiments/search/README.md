# Shopping search ranking

The experiment reorders the products Amazon judged for each shopping query. The baseline scores product titles with BM25. A second ranker also reads the brand and color. On the published US test split, mean nDCG@10 increased from 0.695076 to 0.698633 across 8,956 queries and 181,701 judged pairs. The score measures how highly the ranker places relevant products among those candidates. The experiment does not measure whole-catalog recall or purchases. [Historical US results](evidence/scale-1000/summary.json)

The Mac and fresh Archil workers produced the same ordered results at 10, 100 and 1,000 logical batches. Each configuration used four workers. The largest run produced a canonical SHA-256 of `cda2f4c55ec4c6077eb0c305dbf766c73b3d90b407676ab8ac39a41517e133b9`. [Mac summary](evidence/scale-1000/local-summary.json) · [Archil receipt extract](evidence/scale-1000/receipt.json)

## Reproduce the US benchmark

Use Python 3.11+ in a virtual environment. Install the pinned dependencies with `python -m pip install -r experiments/search/requirements.txt`. Download both original Git LFS Parquet objects from the pinned Amazon revision. Name them `examples.parquet` and `products.parquet` in the source directory. Preparation checks their SHA-256 digests. The repository contains source URLs, aggregate results and checksums. Raw product records and per-query outputs are rebuilt locally. The upstream Shopping Queries Dataset by Reddy et al. is licensed under Apache 2.0. [Source files at revision 7916cdf](https://github.com/amazon-science/esci-data/tree/7916cdf6ab75a462e77f20ab40428a10923998d5/shopping_queries_dataset) · [Upstream license](https://github.com/amazon-science/esci-data/blob/7916cdf6ab75a462e77f20ab40428a10923998d5/LICENSE) · [Paper](https://arxiv.org/abs/2206.06588)

From the repository root in a POSIX shell, set `SOURCE` to the local directory containing the two files. Use a fresh output directory for each attempt.

```sh
SEARCH=experiments/search
WORK=$(mktemp -d)
python "$SEARCH/prepare.py" "$SOURCE" "$WORK/data"
python "$SEARCH/benchmark.py" run "$WORK/data" "$WORK/us" --split test \
  --variants baseline,attributes --run-id esci-us-heldout-20261208 --batches 10 --workers 4
python "$SEARCH/benchmark.py" verify "$WORK/data" "$WORK/us" --split test \
  --variants baseline,attributes --run-id esci-us-heldout-20261208 --batches 10 --workers 4
python "$SEARCH/archil_runner.py" "$WORK/data" "$WORK/us" "$WORK/cloud" \
  --batches 10 --workers 4 --run-id esci-us-heldout-20261208
```

The verifier writes `queries.jsonl` and `summary.json`. The final command prints the cloud execution plan locally. A live run additionally requires `--live`, a caller-owned Archil disk selected with `--disk-id`, a matching `--region`, and `ARCHIL_API_KEY`. It stages the inputs, dispatches four workers and sends a fifth, independent verifier to read their saved batches.

The [multilingual experiment](multilingual/README.md) adds Spanish and Japanese, selects a recipe on training data, and repeats the local and remote comparisons.
