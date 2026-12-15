# Compare on a shared Archil Disk

Start with [a local comparison](README.md). This optional route lets several implementations work on the same staged input and lets a fresh verifier revisit results after those implementations have exited. The operator controls which snapshots can run. **Use trusted, reviewed code and data you are allowed to upload.**

## What leaves the machine

- The controller writes one compressed case file, the reference map, the grader, two SideWork worker scripts and the approved implementation files to a fresh, private prefix on your existing Disk. It checks the readback. Each output directory begins with a small marker.
- Each candidate gets the shared input, worker scripts and its own source read-only, plus a separate conditional writable output path. Its mounts exclude references, the grader, other candidates and their outputs. The controller requests denied outbound egress. Treat all mounted contents as visible to the script.
- After successful exits, a new worker reads the staged cases, references, grader and saved results. All its mounts are read-only. SideWork also grades the retrieved bytes locally and compares the entire grade hash for each candidate. An incomplete stream, duplicate boot identity or disagreeing grade prevents a verified result.
- An optional second rule gets its own worker. No candidates run again. A revision uploads the changed script and two small markers. One worker checks the selected cases. The controller checks their answers. Only if both pass does the full revision run, followed by a separate verifier over the new and reused outputs. Filtering happens in the worker, so it still has the whole public input.
- The private local library retains the snapshots and grades. Removing the temporary Disk files ends remote reuse. You can still reopen the saved grades offline. This requires an awake controller during dispatch and verification.

## Operator setup

Use a private Unix account, Node 24, and a separate Python 3.11+ environment with the [streaming job SDK](../experiments/archil.md#for-the-operator) `archil==0.26.1` and `httpx`. The job key belongs in the controller account's existing private `~/.config/sidework/archil-api-key` file. Leave Archil key, profile and endpoint overrides unset. Never put credentials in the recipe, terminal commands, worker environment or Git. The reviewed deployment uses `aws-us-east-1` only.

The controller needs a private destination JSON outside the project. Use your approved region, Disk ID and exact Disk name. This file contains no API key.

```json
{"region":"aws-us-east-1","disk":"dsk-REPLACE_WITH_16_HEX_DIGITS","name":"REPLACE_WITH_DISK_NAME"}
```

One reservation covers one initial run, one optional regrade of the original and one optional revision of the original. It lasts three hours. Three candidates use four calls initially, one on regrade and at most three for the repair. Six candidates raise the series maximum to eleven calls. Each execution requests four vCPUs, 8 GiB, 285 seconds and a separate command watchdog. Limits include 64 MiB of staged uploads, 32 MiB per returned result and 2 GiB of budgeted controller readback. The **$1 reservation** is an operator allowance based on these limits. It is neither a provider billing guarantee nor a settled charge. Check [Archil billing](https://docs.archil.com/administration/billing) and your account terms before approving.

## Review and launch

These optional commands use Bash or zsh from the repository root. Replace all paths and identifiers. Use the same environment in both terminals and a new, absent release folder. Keep it in place. The ledger checks the original directory's identity. Initialization, preview, status and arming are local operations.

```sh
umask 077
export SIDEWORK_PYTHON=/absolute/path/to/venv/bin/python3
export SIDEWORK_DATA_DIR=/absolute/path/to/private-library
export SIDEWORK_COMPARISON_RELEASE=/absolute/path/to/new-release
recipe="$PWD/examples/compare/search/comparison.json"
operator() { "$SIDEWORK_PYTHON" -IB runtime/comparison_archil.py "$@"; }
comparison() { "$SIDEWORK_PYTHON" -IB runtime/compare.py "$@"; }
operator init /absolute/path/to/destination.json --reserve-usd 1
comparison preview "$recipe" --archil
```

Read the preview. Check the candidate sources, destination, data and compressed inputs' decoded hashes. The approval covers the exact plan including its local path, library, controller version, worker files and target fingerprint. Use the returned `digest`. A new folder, different file contents or changed interpreter can require a new preview.

```sh
plan=REVIEWED_DIGEST
operator arm compare "$plan"
```

Start the desktop from the same environment. Open the same comparison, choose **a Archil** in the preview and check it again. Only then press **Enter** to launch. Alternatively use the CLI below for the launch. Keep the same key if checking a submission whose acknowledgment you missed.

```sh
approval=$("$SIDEWORK_PYTHON" -IB -c 'import uuid; print(uuid.uuid4().hex)')
comparison run "$recipe" --archil --digest "$plan" --key "$approval"
comparison list
operator status
```

Use your original run ID after the comparison completes. To opt into the other rule, arm exactly that rule on the **original** digest. Confirm in the desktop or run the last command below.

```sh
run=ORIGINAL_RUN_ID
operator arm regrade "$plan" --rule acceptable
comparison regrade "$run" --rule acceptable --approve "$run"
```

Save a reviewed repair request from the original grade. The following preview takes the digest of that local JSON file and the returned Python file. Inspect the proposed diff, case IDs and source fingerprints before authorizing. Approve the **revision** preview digest, then confirm in the desktop or submit through the CLI.

```sh
pair=REPAIR_FILE_DIGEST
revision=/absolute/path/to/revised.py
comparison revise "$run" "$revision" --pair "$pair"
updated=REVIEWED_REVISION_DIGEST
operator arm revise "$updated"
second=$("$SIDEWORK_PYTHON" -IB -c 'import uuid; print(uuid.uuid4().hex)')
comparison revise "$run" "$revision" --pair "$pair" --digest "$updated" --key "$second"
```

## Reconcile and clean up

A consumed grant cannot send the same remote operation again. On interruption, read `operator status`, compare the attempt and exit records with the service, and inspect the approved prefix. Never assume that a missing reply means nothing ran. Unknown or still-running jobs block automatic cleanup. Retain the ledger and investigate discrepancies before undertaking any further action.

After all writers have exited, reopen every needed local grade. Verify your own scope from the original initialization and compare it to the status output. Keep the prefix exclusive. Only the following cleanup command deletes objects.

```sh
operator status
scope=ORIGINAL_SCOPE_HASH
operator cleanup --scope "$scope"
```

Cleanup closes the release to new jobs. It checks the inventory and content digests, then checks each object again immediately before deletion by key. It requires two empty listings including pending multipart uploads. A concurrent writer could change an object between the final check and deletion. **Do not share the prefix or run cleanup with another writer active.** Inspect unexpected files manually. Retain the private receipt and check the provider's delayed usage report separately.
