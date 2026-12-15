# Did a prior analyst's note improve Treasury reconciliation?

**Decision — revise before the 400-output holdout.** B and A fully passed 0 and 0 of the same ten cases. B supplied every required citation on 6/10 versus 3/10 for A. The three additional evidence passes were the first cash bridge and both refund cases. Both arms got every requested number right on 2/10, the two customs lookups. No arm got every number right on a calculation task. The note improved citation coverage on these packets. The pilot yielded no full-pass advantage for B.

| Group | Outputs | All numbers | All evidence | Explanation | Full | Correct numeric fields | Correct evidence groups | True explanation predicates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 10 | 2 | 3 | 0 | 0 | 7/34 | 18/36 | 1/20 |
| B | 10 | 2 | 6 | 0 | 0 | 5/34 | 25/36 | 5/20 |
| C | 10 | 2 | 6 | 0 | 0 | 7/34 | 27/36 | 4/20 |
| D | 10 | 2 | 6 | 0 | 0 | 7/34 | 28/36 | 3/20 |

Numbers and evidence use exact fields and source cells. Explanation counts are the two-reader adjudicated result. Per-field and per-predicate counts give partial credit. An output can contain true propositions and still fail explanation because it also contradicts the source. B vs A on full passes had 0 B-only, 0 A-only, 0 both-pass and 10 neither-pass pairs. These ten matched cases came from two date clusters. [Case-level scores and both reviewers’ reasons](review/scores.json) · [Grouped counts and timings](evidence/summary.json) · [Worked example with both answers](case.md)

## Where the failures occurred

| Group | Outputs | All numbers | All evidence | Explanation | Full | Correct numeric fields | Correct evidence groups | True explanation predicates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| dev1 | 20 | 4 | 10 | 0 | 0 | 13/68 | 46/72 | 7/40 |
| dev2 | 20 | 4 | 11 | 0 | 0 | 13/68 | 52/72 | 6/40 |
| t1 | 8 | 0 | 7 | 0 | 0 | 0/32 | 29/32 | 2/16 |
| t2 | 8 | 0 | 0 | 0 | 0 | 0/40 | 16/40 | 0/16 |
| t3 | 8 | 0 | 6 | 0 | 0 | 0/24 | 18/24 | 3/16 |
| t4 | 8 | 0 | 0 | 0 | 0 | 10/24 | 19/32 | 1/16 |
| t5 | 8 | 8 | 8 | 0 | 0 | 16/16 | 16/16 | 7/16 |

Tasks 1–5 were cash reconciliation, debt-to-cash reconstruction, refunds, debt-limit reconciliation and customs claim auditing. The date rows and task rows are two views of the same 40 outputs. Each case has four outputs. Across all eight debt responses the workers reported fiscal-year-to-date cash legs where the question requested the daily bridge. An independent inspection of every real response found no complete professionally defensible answer rejected solely for formatting, convention or wording. Two refund explanations contained all three correct calculations, then contradicted the submitted fields or conclusion. Both passed evidence. The full-pass rule hides that partial success. [Inspect the refund case](case.md)

Two independent blind Codex readers agreed on 123/132 factual flags and on every flag for 35/44 outputs before adjudication. Among the 40 real outputs the corresponding figures were 111/120 flags and 31/40 whole outputs. All 12 flags agreed on the four synthetic outputs. A third blind reader resolved 9 disputed outputs. There was no independent human analyst panel. [Blind material and original decisions](review/)

## Execution and cost

Forty real model calls used 559.7 seconds from first submission to last return, with peak measured worker overlap 4, a median worker duration of 51.9 seconds and 0 calculator attempts. They recorded 51,958 evaluated prompt tokens and 19,376 sampling steps. B’s first real debt-limit response used its full output budget and produced incomplete JSON. All 40 worker exports were retained and all 40 cases counted.

Four extra model calls answered the same explicitly synthetic masked-date question under all four arms in 106.1 seconds. A gave the right finite headroom, 435,083 million, and missed other required values. C and D returned null headroom. B produced incomplete JSON. Full passes were 0/4. All four model calls completed, with peak overlap 4 and 0 arithmetic attempts. [Synthetic scores by arm](evidence/summary.json) · [Raw diagnostics](evidence/diagnostic/answers/)

There were two further smoke calls, a pinned runtime/weight load and an October refund-format check. One final fresh, smaller read-only Archil worker reopened all 44 results, checked bytes and input/note bindings, and recomputed the saved scores using the resolved blind decisions. It ran zero inferences. No provider retry was made. Deterministic local controls and the remote verifier are separate from model answers. Reader judgments are external inputs to that computation. [Verifier result](evidence/verifier/verification.json) · [Verifier receipt](evidence/verifier/receipt.json) · [Registered schedules](evidence/pilot/freeze.json)

All 47 provider calls together used 93 default-size billing units, **$0.00465 list-price execution**. Including temporary weights, one month of retained data and a 10 MB outbound-transfer allowance gives an estimated **$0.0062**. The provider showed $0.00 billed account-wide and $0.08 gross at cleanup; its call meter advanced from 118 to 202. Account usage can lag and includes other work. The 4,990,749,587 temporary runtime/model bytes were removed; 971,912 bytes remain under this experiment prefix. Reviewers used the Codex subscription; no attributable dollar charge is available for their work. [Cost calculation](evidence/cost.json) · [Retention receipt](evidence/retention.json) · [Provider billing](https://docs.archil.com/administration/billing)

At four-way concurrency, scaling the observed real wall time tenfold gives roughly 93 minutes for 400 model outputs. At the same size, 800 compute units would cost $0.04 list price before smokes, verification, retries, retention, transfer and review. The forecast authorizes no dispatch. The holdout dates remain undrawn.

## What the comparison measured

The same Qwen2.5-7B-Instruct model answered ten questions under four conditions. Each question used one task-specific packet from a dated Daily Treasury Statement. A received the common packet, headers, schema, footnotes and question. B also received an unedited procedural note from a Codex analyst who had worked ten training questions across two different dates. C reorganized the same 24 sentences. D added five researched clarifications to C. The primary comparison was B versus A within the same date and task.

The writer knew the task families, rubric topics and an illustrative October 8 shortcut from its enclosing instructions. It consulted two training PDFs and their published controls. Development outcomes were unavailable to the note authors. B, C and D contained 249, 250 and 309 lexical words. C’s reorganization changes order, punctuation and formatting. D’s extra 59 words confound new guidance with added context length. The writer and the model assessed on transfer belonged to different model families. [Training attempts and exact B](notes/) · [B/C crosswalk](notes/crosswalk.md) · [C/D research additions and exposure](notes/D-delta.md)

The publishing unit was a PDF row and column in whole USD millions. Development used June 12, 2024 and April 16, 2025. The writer worked November 14, 2023 and March 11, 2025. October 8, 2024 was available for regression. All five statement PDFs, versions, checksums and line locators are preserved. Each arm saw every extracted row in its task-specific slice in one prompt. The original statement and private references were unavailable on the producer mount. Some cross-check totals deliberately remained visible. [Official development statement 1](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20240612.pdf) · [Official development statement 2](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20250416.pdf) · [Packet exclusions and source manifest](statement-packets/README.md)

Each fresh 4-vCPU, 8-GiB Archil worker ran one greedy, grammar-constrained completion with a 1,200-token output limit, an 8,192-token context and a fixed seed. Two pinned model shards and llamafile 0.9.2 were shared read-only. Only that worker’s result directory was writable. The renderer injected the assigned note. A neutral local calculator evaluated quoted addition/subtraction expressions after generation. Workers received no calculator feedback before finishing the explanation. Each trace saves the actual output, any attempted arithmetic, visible rows, runtime counters, boot ID and input hashes. [Pinned Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) · [llamafile release](https://github.com/mozilla-ai/llamafile/releases/tag/0.9.2) · [Archil serverless execution](https://docs.archil.com/compute/serverless-execution)

Numbers required every requested field. Evidence required every specified row group and zero incorrect citations. Explanation required two case-specific factual predicates and no material contradiction. A full pass required all three. Two treatment-blind Codex readers graded shuffled responses, with a third reader for disputes. All scheduled outputs stayed in the denominators. A separate deterministic worker could reproduce the readers' resolved decisions and recompute the grade. All four conditions share a Disk, so this design can test handoff content and verify persistence across worker exits. It cannot isolate an advantage of Archil over another delivery mechanism. [Scoring contract](grading.md)

## Checks the model results inherit

- The grader passed 33 seeded checks on five October reference tasks. An independent replay of 22 prior fixtures and three unit-scale challenges confirmed two valid monetary formats were accepted and a wrong unit scale was rejected. In the seeded cash shortcut, cash changed +9,674 and financing contributed +17,783. Subtraction produces −8,109. The required pre-debt inputs were 7,625 − 15,733 = −8,108, leaving a signed residual of −1. Correct numbers without the two source cells also failed evidence. Both development dates had zero residual, so this numerical shortcut can coincide with the right answer.
- On the real development dates a task-specific arithmetic script passed numbers and evidence on 10/10 cases. A script limited to copying visible values passed both components on 2/10, the two customs cases. The scripts received no blind explanation ratings. Their authors could see the development packets. [Deterministic control results](controls/audit/results.json)
- The synthetic debt-limit packet used a masked date, a consistent finite ceiling across four columns and a matching synthetic note. Its headroom of 435,083 million follows from the modified packet. The historical suspended-regime answer fails this diagnostic. Exact balances could still fingerprint the source to a model that remembered them.
- Every task declares its expected basis. In the debt bridge the B note says to use *published* cash legs for net cash, while the question asks for the net of *reconstructed* legs. Redemption totals differ by one million on both dates. On date 1 the reconstructed and published nets are −272 and −273 million. On date 2 they are +397 and +396 million. In the ceiling task, both real reconstructed closing exposures equal the displayed controls. Citing an input demonstrates that an answer can point to it. The run has no independent evidence of selective row reading or unaided calculation.
- The first date tested the supported gross customs-and-certain-excise deposit claim. Its daily and month-to-date cells are 124 and 934 million. The second date tested the unsupported exact daily net tariff claim. Its gross cells are 203 and 2,548 million. Both assertions used the gross daily figure. Claim polarity and date coincide.

## Offline replay

Use Python 3.10+ in this directory. Run the commands with unused temporary output filenames. They require no provider credentials or inference. The saved records contain the original caller-provided packet and scored answer for each scheduled output.

```sh
python3 -B prepare_reviews.py evidence /tmp/treasury-pilot-records.json
cmp /tmp/treasury-pilot-records.json review/records.json
python3 -B blind_review.py apply review/records.json review/blind review/r1.json review/r2.json --adjudication review/adj.json --output /tmp/treasury-pilot-scores.json
cmp /tmp/treasury-pilot-scores.json review/scores.json
python3 -B summarize.py evidence review/scores.json /tmp/treasury-pilot-summary.json
cmp /tmp/treasury-pilot-summary.json evidence/summary.json
python3 -B cost.py evidence /tmp/treasury-pilot-cost.json
cmp /tmp/treasury-pilot-cost.json evidence/cost.json
```

For PDF extraction and the 33 regression checks, follow [packet replay](statement-packets/README.md), then run `python3 -B validate_grader.py /tmp/treasury-development-packets/packets`. The [independent verifier](verifier/README.md) also accepts local exports. Production score inputs live in `review/`, separate from every producer mount.
