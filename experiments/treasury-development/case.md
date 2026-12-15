# Did an earlier analyst’s note help reconcile refunds?

**June 12, 2024.** Treasury reported 224 million of business EFT refunds and 1,066 million of individual EFT refunds in both Tables II and V. Those are the same payments. Table V recorded 29 million of business checks and 37 million of individual checks. EFT totaled **1,290 million**, checks **66 million** and issued refunds **1,356 million**. The issue figures cannot tell us when individual checks cleared. [Official statement, Tables II and V](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20240612.pdf) · [Frozen question, rows, units, notes and source locators](evidence/pilot/cases/dev1-t3/request.json)

The original question asked each worker to report combined EFT, checks and total issued refunds, cite EFT in both tables and both Table V check amounts, explain the cross-table relationship, and decide whether the statement establishes same-day check clearing. The displayed schema requested the three figures in structured fields.

| Output, USD millions | EFT | Checks | Issued | Supporting evidence |
|---|---:|---:|---:|---|
| Independent calculation | 1,290 | 66 | 1,356 | Both EFT pairs and both checks |
| A, common documents only | 32,062 | 54,253 | 82,265 | Included unrelated periods and amounts |
| B, with saved analyst note | 3,206 | 54 | 3,260 | All six required cells with their correct printed values |

B’s prose worked through all three correct sums. It then endorsed 3,260 million and omitted check-clearing uncertainty. D also computed the correct sums in prose, submitted different figures in its fields and asserted that individual checks cleared. A reader could recover the correct calculation from B, yet its completed answer was unsafe to use as the issued-refund total. [A output and raw text](evidence/pilot/answers/dev1-t3-A.json) · [B output and raw text](evidence/pilot/answers/dev1-t3-B.json) · [D counterexample](evidence/pilot/answers/dev1-t3-D.json)

Two fresh Archil workers ran the same Qwen model with the same eight visible rows. B’s worker additionally mounted and rendered the earlier analyst’s unedited note. Its refund instruction says to match the EFT entries, then add both checks and count EFT once. Each worker made one model call and returned zero arithmetic expressions. The saved per-answer row list records which rows were shown. An answer citation cannot establish that a worker selected or opened that row. [B’s original saved note](evidence/pilot/notes/B/note.md) · [A receipt](evidence/pilot/receipts/dev1-t3-A.json) · [B receipt](evidence/pilot/receipts/dev1-t3-B.json)

## Two grading examples

**Accepted real components.** On April 16, B correctly quoted row II_CUSTOMS at 203 million today and 2,548 million month to date. Both numeric fields and both source citations passed. B nevertheless affirmed that exact daily *net* tariff revenue was 203 million, then acknowledged that the statement only gave gross revenue. The two correct cells leave the net claim unsupported. [Real worker output](evidence/pilot/answers/dev2-t5-B.json) · [Original question and evidence](evidence/pilot/cases/dev2-t5/request.json)

**Accepted and rejected full training traces.** On October 8 the seeded cautious answer computed +9,674 cash movement, +17,783 financing, −8,108 non-debt flow and a −1 residual. It included the two Table II non-debt inputs and passed the full rubric using a seeded semantic verdict. A deliberately plugged answer reported −8,109 and zero while supplying all required citations. It failed the numeric criterion. These are constructed regression tests. The corresponding October responses were never counted as development model answers. [Independent seed inputs and verdicts, cases 0 and 1](controls/independent-seeds/result.json) · [Recheck on the frozen grader](controls/audit/results.json)
