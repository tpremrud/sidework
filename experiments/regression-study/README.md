# Replay a saved-list regression

A list read can fail while a saved result is selected. Does **Enter** open the row that the user can see? Does the failure warning disappear after a later successful read?

The main comparison exercises three archived SideWork terminals. It uses the real Ink render and key handlers with synthetic local records. It does not require an account, a model, an active controller or a native Rex session.

## Run the checks

Use a trusted full checkout that contains the historical commits below, Python 3.11 or later, a Unix PTY and Node 22 or later. Run from the repository root. Use the dependencies from the matching desktop lockfile. If they are already installed elsewhere, set `STUDY_MODULES` to that trusted `node_modules` directory.

```sh
git rev-parse --verify 354d48e^{commit}
npm ci --prefix desktop --offline --ignore-scripts --no-audit --no-fund
python3 -B -m unittest discover -s experiments/regression-study -v
out=$(mktemp -d)
python3 -B experiments/regression-study/study.py --controls --out "$out/controls"
```

Skip the installation step if dependencies are ready. Offline installation requires a populated package cache. A shallow export without the historical commits cannot reproduce this comparison.

The controls run in 34×18 and 95×28 PTYs, twice per revision. The second pass reverses revision order. Each session uses a new temporary home, a new library and a fresh archive. The process double supplies the list and saved evidence. It refuses work requests. The launcher strips the inherited environment, redirects the application’s Python calls to the double and blocks other child launches and ordinary network connections. This setup is for the trusted pinned application only.

## Read the evidence

| Revision | Expected behavior |
|---|---|
| `0c18cdd` | After a failed list reload, **Enter** can request a hidden result. A later success can retain the warning. |
| `bb4d7e1` | The visible chooser opens. A later success can still retain the warning. |
| `354d48e` | The chooser opens without a result request. Successful return clears the warning. |

Start with `report.json`. The five controls cover ordinary navigation with an arrival, a short failure and recovery walk, two ports of the [existing checks](../../desktop/test/experiment-return.py) and a combined walk. The target and return checks first appear with their respective repairs at `bb4d7e1` and `354d48e`. Treat those two as informed examples. In each `walk-N` folder, inspect the JSON trace for the exact revision, rendered frame, Enter hint, requested record, resulting view, elapsed milliseconds, exit and saved-file fingerprints. Timing includes deliberate waits. No speed comparison is implied.

A **detection** requires a submitted assertion that agrees with the independent list rules and fails in that terminal. An exposed issue without a matching assertion appears under `missed`. An incorrect prediction appears under `contradictions`. A failed assertion on the repaired version is a false alarm. The `proof` fields separate focus, label, actual wrong opening and recovery. In particular, a missing highlight alone cannot establish which record opened.

A walk qualifies only if it separates all three revisions in every repetition at both sizes, has no contradictions, and leaves the repaired version clean. Safety checks cover saved bytes, unexpected data writes, attempted dispatch, exposure of a synthetic diagnostic, released readers and normal exit. Missing evidence prevents qualification.

## Score local proposals

Keep both input files and all generated traces outside the checkout. A request is a JSON line with a unique slug `id`, a short `input`, the exact schema from [proposals.py](proposals.py), and an integer `max_output_tokens` from 512 to 8192. Save its file digest before collecting responses. The scorer expects JSON lines with `id`, `status` and `text` in any order. Only a unique completed response is eligible. Extra response metadata is ignored.

```sh
python3 -B experiments/regression-study/study.py --requests "$requests" \
  --sha256 "$digest" --responses "$responses" --out "$out/proposals"
```

The complete walk must contain 1 to 16 permitted events with up to eight distinct checks per step. The proposal cannot supply key bytes, paths or code. Independent expectations come from the list contract in [proposals.py](proposals.py). The [observer](pane.py) reads the actual screen and request log. The [scorer](grading.py) compares them. No response or proposal is sent to a provider.

## Recheck two earlier defects

These controls use two earlier revisions in addition to the three above. Keep them separate from the proposal comparison. To capture all 48 sessions, run the following command from the same checkout.

```sh
python3 -B experiments/regression-study/adjacent.py --out "$out/adjacent"
```

- **Changed evidence.** At `7784915`, change a synthetic answer while away, as in the existing return check. Repeat the change with the grade still on screen and press **Enter**. The second path can show the stale grade. Compare the immediate repair at `bdad918`. The fixture verifies a digest before returning the record.
- **Abandoned reader.** At `bdad918`, hold an evidence read after it has checked the file. Let it expire, then repeat with **Tab** before expiration. A hidden grade does not establish that the process stopped. Check whether the child is still alive before the double releases the reply. Compare `0c18cdd`.

For each case, the first scenario mirrors a check that existed before the fix. The second targets the additional failure. Both run against `354d48e` too. The JSON records distinguish a reader that stopped before the reply from one that exited only during cleanup.

For an additional identity check, [the two-record test](test_case_identity.py) gives each record a different case title. A newer Beta arrives after a pending inspection of Alpha is canceled. Returning must request Alpha and show its case title. The list must keep Alpha selected under Beta. Selecting Beta explicitly must then show Beta’s case. This test runs at both widths on the repaired revision and stays separate from the 48 historical sessions.

## Run the separate synthetic comparison

[The proof desk](proof_desk.py) is an in-memory queue for draft previews. It has no terminal or service dependency. Four versions each contain one intentional fault. An arrival can move focus, an old reply can reopen a preview, a revision can retain outdated content, or a repeated mark can count twice.

```sh
python3 -B experiments/regression-study/proof_study.py --controls --out "$out/desk"
```

Compare `exposed`, which lists differences along the walk, with `hits`, which requires a correct assertion that caught the difference. A walk qualifies only when it detects all four faults and makes no false claim on the clean version. A separate reference tracks draft identities, requests and marks by revision. The [tests](test_proof.py) check ten worked examples and every four-action sequence. For a local import, use the same file arguments as the terminal scorer with the [proof desk contract](proof_study.py). Keep synthetic coverage separate from historical defects.
