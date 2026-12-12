# Saved Archil runs

## Snake on December 9, 2026

[snake-restore.txt](snake-restore.txt) is a saved excerpt from the [standalone verifier](https://github.com/tpremrud/sidework/blob/2e80e2b1f5f9a149a132a0bed9992715584dacb9/snake/archil.mjs#L88-L130). It starts when the preview opened and omits the earlier launch request. The three rounds saved different headings. Each time the verifier compared the browser state with the bytes on Archil Disk, stopped and restarted the same sandbox, opened a new browser context and compared the restored game before continuing. The output preserves the event sequence and the comparison result. It contains no board or per-save digest. Run `shasum -a 256 desktop/receipts/snake-restore.txt` to compare the **trace** digest with the one at the bottom of run history. To play, follow the separate live path in the [README](../../README.md).

## Treasury cash close on December 11, 2024

These are the original daily inputs and a **sanitized extract** of an earlier run. SideWork checks agreement among files in this checkout. A local digest can catch a damaged file. It cannot authenticate a remote run or a checkout whose code and digests were both replaced.

### What to check

Read the [December 11, 2024 Daily Treasury Statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20241211.pdf). In whole USD millions, Table I opens at 748,309. Table II reports 20,665 in deposits and 57,620 in withdrawals for the day. The calculated close of 711,354 matches Table I. In this case the agent without a procedure submitted 845,261. Its ledger command selected month-to-date detail, reversed the sign and excluded debt. The later procedure supplied an exact operation. A model worker used it. A different worker read the guide and verified the saved instruction and guide digest. It then calculated the close independently in Python from read-only files, with no model mounted. The verifier never executed the instruction as a command. This one example cannot establish a benefit from memory in general.

### Where the files came from

The [experiment snapshot](https://github.com/tpremrud/sidework/tree/040ec0edbc14677a3c00c834b6ab33aa2851c952/experiments/treasury-memory/evidence) is separate from this checkout. In that snapshot, under `evidence/december`:

- Decode `inputs.json.gz` as gzip and JSON. Write `case-01`'s UTF-8 string exactly as stored to [treasury-day.json](treasury-day.json). Its 50,117 bytes match the SHA-256 in the two submissions and in `gold.json`. Whitespace matters.
- Take `answer_millions` from `base/case-01` and `book/case-01` in [results.json](https://github.com/tpremrud/sidework/blob/040ec0edbc14677a3c00c834b6ab33aa2851c952/experiments/treasury-memory/evidence/december/results.json#L2-L47). The published close comes from `gold.json` → `cases` → `case-01` → `published_close`.
- Read the parent directory's [handoff.json](https://github.com/tpremrud/sidework/blob/040ec0edbc14677a3c00c834b6ab33aa2851c952/experiments/treasury-memory/evidence/handoff.json) as data. Its exit code is zero. Match the saved worker ID to the book submission, compare it with the verifier worker ID, and compare the runbook digest with both the submission and `runbook.md`. Only the comparison result, amounts, mount flags, operation text and digests go into [treasury-handoff.json](treasury-handoff.json). The original receipt hash covers the full historical file. The [reader](../treasury.mjs) pins a different hash for the smaller extract.

To check failure handling on a disposable copy, change the daily deposit total in `treasury-day.json` by one or move the handoff file out of the folder. Press Enter on the open Treasury card again. The previous verdict should disappear. Put back both original files and press Enter to retry. Run `node --test desktop/test/treasury.test.mjs` from the repo root for isolated examples.
