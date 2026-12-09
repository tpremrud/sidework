# Expanded holdout

The development loop freezes a policy for each suite before scoring the holdout. There are 7,760 holdout cases across three tasks. Results below are for the chosen slices. Each suite uses its own metric. [Policy freeze](evidence/dec8-expanded-v1/selection.json) · [Trial ledger](autoresearch/loop-261208-0234/results.tsv) · [Aggregate results](evidence/dec8-expanded-v1/complete-report.json)

| Suite | Cases | Metric | Prior policy | Selected policy |
| --- | ---: | --- | ---: | ---: |
| WDC Products | 3,936 | Pair F1 | 0.344227 | 0.415187 |
| SQuAD 2.0 | 3,688 | Token F1 | 0.816525 | 0.816689 |
| Berkeley BFCL | 136 | Call accuracy | 0.095588 | 0.132353 |

The omission run removes one SQuAD baseline response. The expected count remains 3,688 and the scored count becomes 3,687. [Omission results](evidence/dec8-expanded-v1/omission-report.json)

## Reproduce the holdout

Continue with the `EVAL`, `CACHE` and `WORK` variables and the smoke bundle from the [initial evaluation](README.md). The prepare step rebuilds the pinned partitions from the upstream records. Historical aggregate reports can be inspected directly. To reproduce the predictions, run fresh model inference against the prepared holdout.

```sh
python -B "$EVAL/prepare_expanded.py" "$CACHE" "$WORK/smoke" "$WORK/expanded"
HOLDOUT="$WORK/expanded/holdout"
FREEZE="$EVAL/evidence/dec8-expanded-v1/selection.json"
python -B "$EVAL/infer_expanded.py" "$CACHE" "$HOLDOUT" "$WORK/holdout-inference.json"
python -B "$EVAL/expanded.py" run "$HOLDOUT" "$FREEZE" "$WORK/expanded-complete" "$WORK/holdout-inference.json"
python -B "$EVAL/expanded.py" verify "$HOLDOUT" "$FREEZE" "$WORK/expanded-complete"
python -B "$EVAL/expanded.py" run "$HOLDOUT" "$FREEZE" "$WORK/expanded-omission" "$WORK/holdout-inference.json" --omit
python -B "$EVAL/expanded.py" verify "$HOLDOUT" "$FREEZE" "$WORK/expanded-omission"
```

To repeat policy selection, first run `infer_expanded.py "$CACHE" "$WORK/expanded/development" "$WORK/expanded/dev-inference.json"`, then `autoresearch_expanded.py "$WORK/expanded" "$WORK/ledger" "$WORK/trial-git"` with the same interpreter. This produces a new local Git history and ledger. The statistical comparison uses suite metrics and coverage. Wall-clock timing stored with inference can give fresh receipts different hashes.
