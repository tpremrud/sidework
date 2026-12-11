# Treasury development result verifier

After both production groups close and the explanation readers resolve every disagreement, run the following from the SideWork host. The controller expects a new output directory. The producer and verifier use the same conservative cumulative budget check. The command runs a local integrity check before contacting Archil and makes one verifier execution request. The provider adapter captures the receipt before teardown.

```sh
/private/tmp/treasury191-venv/bin/python -B /private/tmp/treasury191-verifier/controller.py archil --output /private/tmp/treasury191-evidence/verifier
```

Use `local` in place of `archil` and choose a separate output directory for an offline check. `--evidence`, `--ratings`, `--blind` and `--provider-code` override the host paths. By default, the controller uses the producer groups and frozen grader in `/private/tmp/treasury191-evidence`, `records.json`, `r1.json`, `r2.json`, optional `adj.json` and resolved `scores.json` in `/private/tmp/treasury191-ratings`, its `blind` subfolder, and the adapter in `/private/tmp/treasury191-code`. Record IDs match the raw export basenames. Both freeze file SHA-256 values and the prevalidated grader digest are pinned in source.

The verifier runs Python in a fresh, egress-denied VM with five read-only Disk mounts. Two distinct output directories contain the original model-worker results. Two input directories contain the original frozen questions, PDF row selections, common producer code and notes. A fifth mount supplies the verifier and completed reviews. The controller stages the latter only after confirming both producer groups have terminal receipts and closed meters. The VM checks all staged object hashes before executing the verifier. Every observation is returned on stdout. The verifier runs zero model inference calls.

For each saved result, the worker compares Disk bytes to the local export SHA and the SHA in the producer’s stdout. It checks the producer’s nonreused boot ID, actual request and applicable note SHA, reconstructed prompt digest, displayed-row list, raw response and arithmetic actions for successful inferences. It checks both entire snapshots. For a genuine provider failure without a result, it requires missing local and cloud outputs and an explicit technical failure in the score record. Such cases count in the scheduled denominator and have no observed boot ID or verified model answer. A saved model error appears separately. A successful producer with a missing or corrupt export stops verification. Unresolved review decisions stop the local precheck.

To rescore, the worker reconstructs the source reference from the mounted packet, binds it to the blind rubric, question, note and cell package, and binds the blind answer to Disk. It independently computes reader factual agreements and selects the adjudication for each disagreement. It then calls the pinned grade function with the mounted result and resolved decision and checks every component, all pass flags, the invalid citation count, denominators, metadata and agreement totals. This reruns the common grader. It cannot independently establish the grader's accounting interpretation, reader expertise, PDF extraction accuracy or whether the model attended to individual displayed rows.

Inspect `receipt.json` for start, finish, command, isolation settings, VM status and captured output. `verification.json` records the fresh verifier boot ID, verified export counts, verified case counts, and each case’s disposition and full pass. Use `meter-before.json` and `meter-after.json` alongside the single experiment ledger. Shared account meters can lag. `local-precheck.json` is a host rehearsal and carries no provider execution evidence. `staging.json` identifies the exact uploaded review files and mounts. The host output subdirectory `mount-rehearsal` contains temporary local verification inputs and symlinks into the original evidence. For a portable copy preserve the original evidence directories and review inputs, then rerun the controller's local mode.

## Synthetic local check

```sh
/private/tmp/treasury191-venv/bin/python -B /private/tmp/treasury191-verifier/rehearse.py --output /private/tmp/treasury191-verifier/new-synthetic-check
```

The rehearsal makes synthetic answers, receipts and ratings for the 44 scheduled slots using only the frozen public input directories. It includes a provider failure, a saved inference error and one adjudication. The corruption checks alter score bits, exported raw bytes, a note and a verifier boot ID. The report in `rehearsal-final/rehearsal-report.json` records all four rejections. It has zero provider calls and supplies no pilot results.
