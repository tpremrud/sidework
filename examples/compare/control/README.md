# Independent CI comparison

Use Python 3.11+ and the reviewed nine-path CI recipe. This directory can also
run against an external checkout containing that example. Set `ci` to its
absolute directory if the sibling example is absent. Review each selector and
the proposed repair before running. The temporary directory and empty inherited
environment reduce accidental sharing. Trusted scripts still have host access.

From this directory, start with a fresh output location.

```sh
ci=../ci
saved="$(mktemp -d)/comparison"
python3 -IB test_control.py "$ci"
python3 -IB ci_control.py "$ci" "$saved"
cat "$saved/handoff.json"
```

The control runs the three selectors once each on the same cases. It uses
set differences against the private labels independently of the recipe grader.
Under standard, regular files and probes are required. Under no-leaks only
regular files are required. Hold on any missing or extra file. The first
proposal selects five of nine paths yet misses two probes and adds two
fixtures. Open `decision.json` after an interruption to see both policies,
every output, input hashes and the selected case IDs. Look up IDs in
`cases.json` for the exact paths.

The default handoff asks for a repair to swapped under standard, fixing
probe1 while protecting root. Review the local JSON and the matching
source before manually sharing. Nothing is sent. Keep the original files
intact and pass a separate, reviewed replacement. For the supplied example
inspect the change first.

```sh
diff -u "$ci/swapped.py" "$ci/revised.py"
python3 -IB ci_control.py "$ci" "$saved" --revision "$ci/revised.py"
```

The child records the source diff, parent digest and pair policy. Only
the replacement runs, first on the two cases, then on all nine if both
pass. Inspect `revision-*.json` to reopen without execution. The example
passes standard and still admits two probes under no-leaks. For other
selections pass the same `--candidate`, `--rule`, `--loss` and `--pin`
on both commands. Use one writer per folder. Local hashes detect accidental
edits, without providing authentication. This is a scripted control for
comparing decisions and steps. Measure human time separately.
