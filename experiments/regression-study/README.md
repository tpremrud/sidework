# Replay a saved-list regression

A list read can fail while a saved result is selected. Does **Enter** open the row that the user can see? Does the failure warning disappear after a later successful read?

This directory exercises three archived SideWork terminals. It uses the real Ink render and key handlers with synthetic local records. It does not require an account, a model, an active controller or a native Rex session.

## Run the checks

Use a trusted full checkout that contains all three commits below, Python 3.11 or later, a Unix PTY and Node 22 or later. Run from the repository root. Use the dependencies from the matching desktop lockfile. If they are already installed elsewhere, set `STUDY_MODULES` to that trusted `node_modules` directory.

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

Start with `report.json`. The five controls cover ordinary navigation with an arrival, a short failure and recovery walk, two ports of the [existing checks](../../desktop/test/experiment-return.py) and a combined walk. In each `walk-N` folder, inspect the JSON trace for the exact revision, rendered frame, Enter hint, requested record, resulting view, elapsed milliseconds, exit and saved-file fingerprints. Timing includes deliberate waits. No speed comparison is implied.

A **detection** requires a submitted assertion that agrees with the independent list rules and fails in that terminal. An exposed issue without a matching assertion appears under `missed`. An incorrect prediction appears under `contradictions`. A failed assertion on the repaired version is a false alarm. The `proof` fields separate focus, label, actual wrong opening and recovery. In particular, a missing highlight alone cannot establish which record opened.

A walk qualifies only if it separates all three revisions in every repetition at both sizes, has no contradictions, and leaves the repaired version clean. Safety checks cover saved bytes, unexpected data writes, attempted dispatch, exposure of a synthetic diagnostic, released readers and normal exit. Missing evidence prevents qualification.

## Score local proposals

Keep both input files and all generated traces outside the checkout. A request is a JSON line with a unique slug `id`, a short `input`, the exact schema from [proposals.py](proposals.py), and an integer `max_output_tokens` from 512 to 8192. Save its file digest before collecting responses. The scorer expects JSON lines with `id`, `status` and `text` in any order. Only a unique completed response is eligible. Extra response metadata is ignored.

```sh
python3 -B experiments/regression-study/study.py --requests "$requests" \
  --sha256 "$digest" --responses "$responses" --out "$out/proposals"
```

The complete walk must contain 1 to 16 permitted events with up to eight distinct checks per step. The proposal cannot supply key bytes, paths or code. Independent expectations come from the list contract in [proposals.py](proposals.py). The [observer](pane.py) reads the actual screen and request log. The [scorer](grading.py) compares them. No response or proposal is sent to a provider.
