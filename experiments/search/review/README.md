# Review a saved search change

The compact US historical packet represents **8,956 queries and 1,455 changed first products**. It contains transition codes and three inspectable cases. The raw candidate lists stay with the source evidence. The digest pins the packet separately from the source's verified row digest.

From the repository root, use Python 3.11 or newer. The reader and scorer use the standard library.

```bash
packet=experiments/search/review/fixtures/historical-us-v1.json
pin=678fd9a96dc98fbe9fc7b1af3bd262787eefc9837adab168b683f436139c4fa0
python3 -IB runtime/search_review.py verify "$packet" --sha256 "$pin" \
  --rule priority --case us:80253 --pin us:91984
python3 -IB runtime/search_review.py verify "$packet" --sha256 "$pin" \
  --rule irrelevant --case us:80253 --pin us:91984
```

The first review reports 107 priority losses and 114 reverse gains. The narrower rule reports 80 and 75. The sewing machine remains pinned and its `in_filter` flag changes to false. A renewal is a fresh local process. A changed packet fails verification with exit 1 and a result containing only `status: "invalid"` and `error`. A client should clear the previous verdict on exit 1. The caller keeps the pin and packet digest across reentry.

The three public examples are `us:80253` (LED strips to blackout curtains), `us:91984` (reference book to sewing machine), and `us:31889` (requested season 5 to season 1). Counts describe judged candidates in the historical US run. They measure no conversion or sales.

## Prepare a small offline follow-up

```bash
examples=experiments/search/review/fixtures
python3 -IB runtime/search_review.py handoff "$packet" --sha256 "$pin" \
  --version 2 --case us:80253 --case us:91984
python3 -IB runtime/search_review.py grade "$packet" --sha256 "$pin" \
  --assignment "$examples/assignment-v2.json" --reply "$examples/reply-v2.json"
```

`handoff` supplies query text and two public product records for each requested case. The recipient sees neither ESCI labels nor before/after roles. The reply supplies `schema`, `run_id`, `assignment_sha256`, and `choices` keyed by case ID. The grader reconstructs the handoff from the pinned packet and rejects incomplete or mismatched replies. V2 sorts product IDs ascending and descending in alternating case positions. Either fixed-position choice gets 1 of 2 on these two cases. The reply's `assignment_sha256` hashes the exact exported UTF-8 JSON file including its final newline. The assignment's embedded digest covers its canonical body before the digest field is added. The supplied v2 reply and grade are scripted exchange and repair fixtures. They measure whether a returned answer survives the file handoff. Saved v1 assignments and replies still grade with their original binding. Export v1 explicitly with `handoff --version 1`.

## Separate prospective study

Prepare the frozen adjacent-pair assignment from the saved US **training** scoring rows. Keep the request and response streams and the private label-bearing manifest outside the repository. The format check uses the first ten pairs and reports coverage without grading. A full grade requires 200 complete pairs. Ranking uses the smaller risk value of the two reversed views and a fixed hash tiebreaker. The first 20 IDs and their digest are preserved for the narrower regrade. The scorer counts uncovered, duplicate, refused and malformed outcomes and withholds a verdict if coverage is incomplete.

```bash
study=experiments/search/review/score_study.py
python3 "$study" manifest.json format-check-20.jsonl pilot-responses.jsonl \
  --manifest-sha256 "$manifest_pin" --format-check
python3 "$study" manifest.json requests.jsonl responses.jsonl \
  --manifest-sha256 "$manifest_pin" > score.json
python3 "$study" manifest.json requests.jsonl responses.jsonl \
  --manifest-sha256 "$manifest_pin" --regrade-from score.json --score-sha256 "$score_pin"
```

A fresh verifier can mount the files read-only inside its execution environment. Keep the trusted manifest and score digests in the accepted run record. A mismatch in requests, responses, original grade or queue withholds the verdict. Export the compact regrade JSON. Provider dispatch is a separate, owner-approved operation.

For a fair Python control, give the reviewer the same packet pin, case IDs, two documented commands and plain-text result files. Ask them to find the pink-light regression, keep the sewing-machine gain, reopen in a new process and recompute the narrower counts. Measure time, manual actions, returned bytes and additional calls on the same task. This measures the local scripted comparison. An interactive product claim needs a matched SideWork run.

```bash
python3 -IB experiments/search/review/test_review.py
python3 -B experiments/search/review/test_study.py
```

Data attribution is in [the search experiment readme](../README.md).

## Exploratory multilingual draw

`prepare_household_draws.py` joins the two saved multilingual development runs with the pinned prepared training metadata. It samples Spanish and Japanese household cases independently, using only text to screen candidates and a fixed hash to draw pairs. Both product titles and the query must match the household vocabulary. Additional terms screen excluded product categories. Inspect selected records before any future dispatch.

The offline draw produced 12 cases per locale. The Spanish set has two priority losses. The Japanese set has zero. Use it to check coverage and product types. A comparative triage trial would need a larger, independent sample with positive cases in both locales. Any budget for later dispatch remains a separate decision.

## Reopen the saved study queue

After all responses settle, an independent file-only replay can build the compact inspection packet from the accepted grade:

```bash
python3 experiments/search/review/build_study_packet.py \
  manifest.json requests.jsonl responses.jsonl score.json study-packet.json \
  --manifest-sha256 "$manifest_pin" --grade-sha256 "$score_pin"
python3 -IB runtime/search_review.py study-verify study-packet.json \
  --sha256 "$study_packet_pin" --rule irrelevant
```

Pin the packet digest from the first command in the caller's saved run. The second command displays the original 20-case queue, exact coverage, and the second-trial recommendation under the original gate. Use the same `--case` and `--pin` flags with IDs from `case_ids` to inspect the products. The narrower rule recounts the saved order. It leaves the recommendation tied to the original gate. Keep the compact prospective artifact separate from the historical fixture. Rebuild it only from a complete grade that an independent replay reproduces.

## Inspect a withheld study

A separate diagnostic can preserve a failed run's inspection value. The recorded US study was withheld when a complete response contained a distribution that added to 102. Before looking up that case's relevance labels, the diagnostic charged the whole pair as a human review and used the original risk order for the next 19. It also bounded the intended top 20 over the unknown orientation. The candidate stays withheld. No call repeats and no response is adjusted.

Use `score_failure.py` with pinned original response and manifest digests to rebuild that diagnostic. `runtime/search_review.py study-verify` accepts its separate compact packet and returns `status: "withheld"` with `diagnostic_status: "verified"` only after an independent local recount. The original historical review and its counts continue to open from the historical packet.

## Discrete-label multilingual stress test

`prepare_discrete.py` draws balanced Spanish and Japanese development cases using the local classified data. Prompts carry only public query and product metadata. The separate manifest records strata and expected labels. `score_discrete.py` compares both product orientations and the label-blind token-coverage rule from the saved receipts. Results describe the selected cases. They provide no prevalence or release estimate.

The compact public-data inspection fixture is [study-us-v2.json](fixtures/study-us-v2.json), pinned at `8c5b2bb4a42d6e32c9ba1fad019ba143ca834e582352f39450596a8da7c43b36`. The 19 model-ranked slots included **11 with positive risk** and **8 selected by the SHA tiebreak from 188 tied at zero**. The Thomas the Train puzzle case was one of those eight and one of the three caught priority losses. The fixture carries only two product contexts, for `pair-117` and `pair-148`. A UI can use `inspectable_ids` to show which cases have full details. [ESCI data and attribution](../README.md)

`boundary_study.py` prepares a follow-up on disjoint screened development cases and compares two prompt versions with the same products and reversed views. One adds a stricter evidence requirement for Complement. Compare Irrelevant→Complement errors alongside Exact accuracy and priority catches. The scorer withholds arm comparisons if any view is missing or malformed.
