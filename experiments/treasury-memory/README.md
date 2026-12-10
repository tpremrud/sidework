# Reusing a cash-desk procedure on Archil

On December 11, 2024, a fresh model worker estimated Treasury’s closing cash balance at **$845.261 billion**. Its paired worker opened a procedure saved on Archil Disk and returned **$711.354 billion**. The printed statement shows opening cash of $748.309 billion, deposits of $20.665 billion and withdrawals of $57.620 billion. The published closing balance is exactly $711.354 billion. [Original statement, Table I](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20241211.pdf)

Both workers received the same question, table, model, tools and budget. The baseline inspected the table, selected month-to-date component rows, reversed inflows and outflows, and excluded debt. The other worker copied `RUN headings day in-out included` from its note. Python performed the arithmetic after each model chose its operation. The tool interprets that command as “use the statement’s daily totals, add deposits, subtract withdrawals, and include debt cash flows.” The note contains a procedure with no dated answers. [Original question](evidence/december/question.md) · [Saved runbook](evidence/december/runbook.md) · [Both action traces](evidence/december/results.json) · [Independent recheck after model teardown](evidence/handoff.json)

## Reopen the evidence

From this directory, run the following commands with Python 3. They use the saved files offline and require only the standard library.

```sh
python3 -B replay.py december --case case-01
python3 -B replay.py november --case case-01
python3 -B replay.py november
python3 -B replay.py december
```

The replay checks the frozen files, read-only mount records, returned worker IDs, saved output digest, independent verifier receipt and published scores. It reruns a fixed calculation directly from the included Treasury rows. The compressed inputs preserve the original worker-visible bytes for every date. The original sources and their download hashes are in the [source manifest](sources.json).

## What changed after critique

An independent researcher developed the procedure on 22 October statements. A date-only hash selected ten November dates for exploration and ten untouched December dates for confirmation. Four December dates seen in public search previews were excluded before sampling. Each worker saw one date’s rows stripped of the date, its opening balance, and no other days. Only the graders could see the independently reported Table I closing balance. The tolerance was $1 million because Treasury publishes rounded millions. Public historic figures may have been in model training. Both targets and inputs come from Treasury’s own accounting. [Daily Treasury Statement](https://fiscaldata.treasury.gov/datasets/daily-treasury-statement/)

| Measurement | November tables | November + prose | December tables | December + command and prose |
|---|---:|---:|---:|---:|
| Correct within $1m | 0/10 | 0/10 | 0/10 | 10/10 |
| Exact published close | 0/10 | 0/10 | 0/10 | 5/10 |
| Model-selected tool calls | 20 | 20 | 20 | 10 |
| Evaluated prompt tokens | 5,761 | 10,681 | 5,758 | 5,100 |
| Median worker seconds | 4.136 | 5.497 | 4.106 | 3.606 |
| Missing outputs or execution failures | 0 | 0 | 0 | 0 |

November produced ten tied failures. The prose moved nine workers to the daily field, but all ten reversed the direction and selected the wrong row group. On November 1, prose increased the absolute error by $4.800 billion. The baseline returned $1,018.054 billion and the prose worker returned $1,022.854 billion against a published $819.229 billion. [November runbook](evidence/november/runbook.md) · [Original statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20241101.pdf)

The independent critic suggested spelling out the operation in the tool’s own vocabulary. The revised note preserves the training prose and prepends its exact command. The registered December gate required at least eight memory passes, five paired wins, no losses and no additional aggregate calls. December returned ten wins and zero losses. A fixed, model-free calculation also passed 10/10 in each month. There was one recurring accounting rule across twenty dates. The test shows that a small model can reuse an explicit procedure. Equivalent inline text produces identical model input. The evidence for Disk is that different processes reopened the same saved bytes, including after the weights were removed. [November freeze](evidence/november/freeze.json) · [December freeze](evidence/december/freeze.json) · [Preregistered issue update](https://linear.app/thiti-hackathon/issue/HACK-190#comment-79380201-c522-4811-a7af-a9cc3bf5a20c)

## Execution and cost

The CPU model was Mozilla’s pinned Apache-2.0 Qwen2.5-0.5B-Instruct Q4_K_M. Forty case workers used 40 distinct Linux boot IDs. Each worker ran greedy inference with seed 190, two threads, a cap of 24 output tokens per decision and up to two actions. Each arm could inspect the table and choose from 36 parameterized calculations. Full completion-token counts were not retained. The `sample_steps` field measures sampler activity. [Model and revision](https://huggingface.co/mozilla-ai/Qwen2.5-0.5B-Instruct-llamafile/tree/ae13108d0e13583774fa54b9478cd58f800501a2)

All 44 default-size serverless calls completed on `sidework-d0` with egress denied. One call checked model loading, 40 ran the model, two independently verified the batches after the producers exited, and one reopened the saved December 11 handoff without weights. Each producer received read-only scoped mounts and a private writable output directory. Both rounds reached four overlapping workers. First submission through fresh verification took 28.321 seconds in November and 22.863 in December, excluding input staging. After removing the temporary 705,583,133-byte weight copy, 110 objects totaling 1,068,823 bytes remained on Disk. [November calls](evidence/november/calls.json) · [December calls](evidence/december/calls.json) · [Retention inventory](evidence/retention.json)

At $0.05 per thousand default calls, compute was **$0.00220 list price**. With one month for the retained evidence, one hour allowed for the temporary weights and 1 MB for outgoing receipts, the modeled total is about **$0.0027**. The final account snapshot showed $0.07 gross in December, $0 billed and $109.92 in credits. The gross meter had counted 92 account-wide calls, up from 70 before the trial. The 44 controller receipts are the source for this trial’s call count. The account snapshot cannot assign exact cents to it. [Published rates](https://docs.archil.com/administration/billing) · [Preflight](evidence/pre-stage-budget.json) · [Final meter](evidence/settled-budget.json)

At the same ten-pair batch size, 100 dates would need 210 model-worker and verifier calls, about $0.0105 in call charges and roughly four minutes at observed throughput. At 1,000 dates those figures become 2,100 calls, $0.105 and roughly 38–47 minutes, before staging, retention, retries or throttling. December cannot supply either sample. The repeated question already has a deterministic answer path. Keep this as a short saved-procedure handoff alongside the search demo.
