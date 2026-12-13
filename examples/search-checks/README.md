# Check your own search release

Keep one known correct first result per query. Import it once with the top result from each release. SideWork counts results that were lost, gained, stayed right, or stayed wrong. Open a loss to compare the expected item with the two actual items. The desktop can save the gain you pin while you review a loss.

The check measures exact target ID matches. Another relevant product can count as a miss when it has a different ID. Use the row details when deciding what a miss means for search quality.

Save one UTF-8 JSON object per line with five fields. Result IDs match case exactly. Query IDs must also be distinct when ignoring case.

```json
{"id":"lamp","query":"blue desk lamp","expected":"lamp-blue","before":"lamp-blue","after":"lamp-red"}
```

The command accepts 1–100 rows. Use short printable query text and identifiers. Keep paths, URLs and credential-like text out of the file. Duplicate IDs, duplicate JSON keys, malformed rows and unexpected fields reject the full import.

## Try a local search process

From the repository root in Bash with Python 3.11 or newer, run this in a disposable collection. Projects uses the desktop's own library, so this example stays out of it. To see this exact run and both candidates in Projects, set a shared `SIDEWORK_DATA_DIR` when launching the desktop and replace the example's `export SIDEWORK_DATA_DIR=...` line with that same directory. If the desktop uses its default library, omit the export and run with `SIDEWORK_DATA_DIR` unset. The `collection` directory still holds the task and reply files.

```bash
(
  set -e
  collection=$(mktemp -d)
  export SIDEWORK_DATA_DIR="$collection/data"
  python3 -IB runtime/search_checks.py import examples/search-checks/golden.jsonl --name "Catalog sample" > "$collection/run.json"
  run=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["run_id"])' < "$collection/run.json")
  python3 -IB runtime/search_checks.py export "$run" > "$collection/task.json"
  python3 -IB examples/search-checks/rank_catalog.py "$collection/task.json" --ranker rollback > "$collection/rollback.json"
  python3 -IB runtime/search_checks.py check "$run" "$collection/rollback.json"
  python3 -IB examples/search-checks/rank_catalog.py "$collection/task.json" --ranker title > "$collection/title.json"
  python3 -IB runtime/search_checks.py check "$run" "$collection/title.json" --version 2
  python3 -IB runtime/search_checks.py show "$run"
)
```

Both rankers score shared words in a small synthetic catalog. The rollback uses titles and catalog tags and reproduces the sample's `before` results. It repairs the desk lamp and thermos, but gives up the steel kettle gain. **3/5 match this set** with complete coverage. The title-only candidate repairs the desk lamp and finds the white mug. It loses the steel kettle and breaks the oak chair match. Ties favor the lower product ID. It leaves the thermos missing because its title says “vacuum flask.” **2/5 match this set** with incomplete coverage. Open each grade to see the expected and actual IDs.

Use your own local search process with the exported JSON when testing a different release. The task exposes each query ID and text, plus an assignment digest. Produce a reply like the following and copy the assignment digest from the task.

```json
{"schema":"sidework.search-checks.reply.v1","assignment_sha256":"<digest from task>","results":[{"id":"lamp","actual":"lamp-blue"}]}
```

Omitted IDs appear as missing. Unknown or duplicate IDs and a digest from a different task reject the reply. Version 1 is preserved after checking it. Use `check RUN_ID REPLY --version 2` for a second candidate. An exact retry can restore a candidate whose write stopped after its slot was reserved. When both bodies are missing and their pins are intact, check both original replies. The first restore still reports invalid until the second is restored.

Run `list` to recover the run ID and `show RUN_ID --candidate CANDIDATE_ID` to open a selected grade. Ordinary `show RUN_ID` shows the historical comparison and the available candidate IDs. Each process checks the saved bytes before returning results. The import and reply files can be removed after a successful check. The saved evidence stays in `$SIDEWORK_DATA_DIR/search-checks/`, or the standard SideWork data directory when the override is absent.

## Compare with approved alternatives

If several first results satisfy a query, add an optional `alternatives` array to that row before import. Use at most 100 distinct safe result IDs, excluding `expected`. The JSONL file must be at most 1 MiB.

```json
{"id":"kettle","query":"steel kettle","expected":"kettle-steel","alternatives":["kettle-glass"],"before":"kettle-glass","after":"kettle-steel"}
```

Run `show RUN_ID --candidate CANDIDATE_ID --rule accepted` to recount the same before, after and candidate IDs against the target plus its approved alternatives. Use `--rule target` to return to the original rule. This example treats a glass kettle as an approved substitution. A candidate returning it now matches this query, and the newer baseline's switch to the steel kettle stops counting as a gain. Both rules use the same denominator and keep missing results visible. The export still contains just query IDs, query text and the assignment digest. The immutable snapshot and candidate bytes stay the same when you switch rules.

## Make two regression examples

Select a lost win or new regression from a saved candidate and a different saved gain to protect. The protected result must still match under the rule you choose. Use the two query IDs with the same run and candidate you inspected.

```bash
python3 -IB runtime/search_checks.py pair RUN_ID --candidate CANDIDATE_ID --rule accepted --case=REGRESSION_ID --pin=PROTECTED_ID
```

The command prints just two examples, the regression first and the protected gain second. Both deliberately disclose the expected and observed product IDs for use in local regression tests. With the accepted rule, the pair also gives every approved alternative for those two queries. With the target rule, the alternatives arrays are empty. Keep using `export` for a label-free assignment.

The command verifies the saved evidence and prints the exact snapshot, candidate and assignment fingerprints. The same verified inputs produce identical UTF-8 bytes. The command only reads the library. Review the two examples before using them in another process.
