# Which files should CI select?

The proposed selector picks five files, exactly the requested count. It drops
two leak probes and admits two harness fixtures. Inspect **Missing** and
**Extra** together. Hold the change unless both are zero with full coverage.

This example uses nine invented paths. It compares filenames only. It never
imports or runs the named tests. The policies are examples, independent of
CPython's own CI. Use Python 3.11+ and review scripts before running them.

## Walk through the comparison

1. Open this folder's `comparison.json` in Compare implementations. Run locally.
   The legacy glob treats `**` as one component. The direct selector accepts
   every matching basename. The first proposal, `swapped`, skips the wrong folder.
2. Under `standard`, include files under `test/` with a case-sensitive
   `test_*.py` basename at any depth, except under `test/regrtestdata/`.
   Pin `root`, a gain over legacy. Inspect the loss `probe1`.
3. Regrade under `no-leaks`. This also excludes `test/leakers/`. The saved
   proposal now misses nothing but still admits two fixtures.
4. Return to `standard` before saving the pair. Drop the standalone
   [revised.py](revised.py) into the revision prompt as a plain Python file.
   Leave the project and original selector in place. Inspect the diff, then
   confirm the revision. The pair should pass and the child should pass all
   nine cases. Check the parent still shows the original four disagreements.
5. Regrade the child under `no-leaks`. Its two probes now count as extras.
   The supplied revision targets only the original policy.

For the CLI, run from the repository root in a shell with a fresh local library.
Replace the uppercase placeholders with the returned values. Use a distinct
32-character lowercase hex key for each run (e.g. `python3 -c 'import uuid; print(uuid.uuid4().hex)'`).
Wait for each run to complete before using its results.

```sh
export SIDEWORK_DATA_DIR="$(mktemp -d)"
ci="$PWD/examples/compare/ci"
compare_ci() { python3 -IB runtime/compare.py "$@"; }
compare_ci preview "$ci/comparison.json"
compare_ci run "$ci/comparison.json" --digest PREVIEW_DIGEST --key FIRST_KEY
compare_ci show PARENT
compare_ci regrade PARENT --rule no-leaks
compare_ci show PARENT --rule no-leaks
compare_ci pair PARENT --candidate swapped --rule standard --loss probe1 --pin root
compare_ci pair PARENT --candidate swapped --rule standard --loss probe1 --pin root --save PAIR_DIGEST
compare_ci revise PARENT "$ci/revised.py" --pair PAIR_DIGEST
compare_ci revise PARENT "$ci/revised.py" --pair PAIR_DIGEST --digest REVISION_DIGEST --key SECOND_KEY
compare_ci show CHILD
compare_ci show PARENT --rule standard
compare_ci regrade CHILD --rule no-leaks
compare_ci show CHILD --rule no-leaks
```

## Use a private filename list

Run the standalone tests and optionally convert a list outside the checkout.
The converter requires a fresh destination. It reads only the supplied list.

```sh
python3 -IB examples/compare/ci/test_ci.py
python3 -IB examples/compare/ci/prepare.py "$LIST" "$PRIVATE_DIR/ci-project"
```

Supply unique UTF-8 lines like `test/demo/test_card.py`, using ASCII letters,
digits, underscores, dots, hyphens and POSIX separators, up to 96 characters.
The full path is the case title. IDs replace each slash with a colon. Use
the generated manifest and choose a lost probe and a gained top-level test
from that run in place of the synthetic IDs. Keep source and generated data private.

Observed controls on two previously examined installed filename lists follow.
Neither list is bundled or a blind holdout.

| Python | Paths | Legacy | Direct | Required | Swapped | Missing | Extra | Required without probes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3.13.7 | 1056 | 279 | 710 | 708 | 708 | 2 | 2 | 706 |
| 3.11.13 | 854 | 152 | 583 | 581 | 581 | 2 | 2 | 579 |

Missing and extra refer to the swapped proposal under the standard policy.
The revised selector matches that policy on both lists. Other installations
may contain different files.
