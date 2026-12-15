# Why we held the search repair

The repair put an empty crochet case back on top and kept the sewing machine first. It also replaced beads without holes with beads advertised with a 5 mm hole. **Hold the change.** It introduced 36 drops from Exact to Irrelevant against the current release. The release rule allowed none.

In the saved comparison, **n** finds a loss and **Enter** shows the actual product. For “beads without holes” the previous result explicitly says “Without Holes”. Its replacement advertises a 5 mm hole. A different example labeled Exact actually says “with Holes”. The detail keeps that conflicting label visible. We kept the original benchmark grades. **i** explains the rule and **a** shows the recorded Archil history. The private benchmark and library are separate from the eight-query example.

## What ran

On December 13, 2026, we used [the historical US shopping benchmark](README.md#reproduce-the-historical-control) with 8,956 queries, 181,701 judged query and product pairs and fixed candidate lists. These data had been examined previously. The [eight invented queries](README.md#try-a-repair-in-rex) are a separate exercise.

| Implementation | Exact first | Gains vs current | Losses vs current | Exact to Irrelevant | Mean nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current, title + brand + color | 5,681 | — | — | — | 0.698633 |
| A, title + brand | 5,688 | 143 | 136 | 30 | 0.698259 |
| B, A with conditional color tie-break | 5,689 | 143 | 135 | 30 | 0.698292 |
| Revised A, prefer explicit exclusions | 5,738 | 227 | 170 | 36 | 0.702837 |

[How the scores work](README.md#read-the-result) · [Independent recount](compare.py) · [Operator instructions](../archil.md)

Current put curtains first for pink lights. Both alternatives fixed that and retained a sewing machine for a brand query. Both put a hook kit first for a request for a case without hooks. We inspected A and pinned the machine. SideWork saved that pair as a local request. The operator manually relayed the reviewed examples to the coding chat that wrote A, reviewed [its revision](repaired.py) and confirmed the check.

Relative to A alone the patch gained 89 and lost 39, a net gain of 50. Eight of those losses went from Exact to Irrelevant. Against the release it gained 57 net. These comparisons answer different questions. The two requested examples passed. The broader release rule also required complete coverage, correct lights, no decline in Exact count or mean top-ten score, and zero new Exact to Irrelevant drops. The last condition failed.

On q1295 the *actual* parent title says without holes. The revision selected a different item described as large-hole beads without a core. One other item labeled Exact has a contradictory title. The labels are unchanged. Inspect the products on difficult cases before making a decision.

## What Archil did

1. We staged one 14,198,418-byte compressed case file on Disk. Initial staging totaled 15,565,429 bytes including the tools, implementations and audit inputs. The three rankers ran in separate workers with the same read-only cases, separate output locations and no label mounts. Closing the Rex pane left all three running. The Mac controller stayed awake.
2. After those workers exited, a fresh worker read their saved rankings and graded them. A second verifier applied the more permissive Exact-or-Substitute rule to the same outputs. The counts were 7,642, 7,643 and 7,643. No candidate ran again for that grade.
3. The revision added 3,319 bytes of code and two five-byte directory markers. We reused the staged cases. Two workers ran the changed candidate on the pair and on the full suite respectively. One verifier checked the resulting comparison. Both unchanged rankings were reused.
4. All eight executions completed with distinct boot fingerprints. The operator checked local copies, removed the 19 temporary files and verified two empty listings. The run used a $1 series ceiling. Billing may settle later. Local results can still be inspected. A new remote comparison needs a new grant and upload.

The live build was `93b5eed`. The returned file's SHA-256 is `348fbc5a6327735752678a4bb515c72c3e21ae67f2ef36c6a2671f168e049b8d`. The **x** shortcut for reviewing parent losses was added after the run and tested on the saved data. No service credentials, raw corpus or private run library are included.

To recount a local reproduction after running the [historical control commands](README.md#reproduce-the-historical-control), continue in the same shell. Review the scripts before executing them.

```sh
python3 -IB "$search/repaired.py" "$work/cases.json" > "$work/repaired.json"
python3 -IB "$search/compare.py" "$work/full/labels.json.gz" "$work/current.json" "$work/repaired.json"
python3 -IB "$search/compare.py" "$work/full/labels.json.gz" "$work/a.json" "$work/repaired.json"
```
