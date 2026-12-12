# Run a reviewed pair on Archil

[Start offline](README.md) to try the screens with recorded answers. To request new answers, open [refunds-archil.yaml](refunds-archil.yaml). Previewing this file reads local inputs and checks whether an operator has prepared this exact experiment. A preview by itself spends nothing.

## For the person running the comparison

1. In **Projects → Run experiment**, paste the absolute path and press **Enter** after the filename is visible. Check the date, two jobs, the model, the limit and zero retries. Press **d** for the prompt, paths and Disk alias. **Esc** returns to preview. If the preview says **Needs reservation**, the operator steps below are still required.
2. On **Review live**, press **Enter**. Read the separate confirmation. Press **Esc** to leave or **y** to run the two paid jobs. Switching tabs leaves confirmation. Only a fresh confirmation starts work.
3. Watch the actual states in the grid. On a narrow screen, read the two status labels for the selected case. **Saved** means the answer was stored. **Done** and **Miss** together mean a completed job with an incorrect answer. **Failed** means the job itself failed. **x** lets you cancel outstanding work. A worker already running can still finish and cost money.
4. Press **Tab** for Explore. Open an article. A dot next to Projects signals a change. Return with **Tab**. Keep the controller Mac awake with its network available. The separate controller can continue if you quit the terminal.
5. If the operator enabled a stop after saving, look for **Interrupted**, **2 saved** and **u Verify saved**. Quit and reopen the same library. Use **↓** to select the run by its six-character prefix and **Enter** to open it. Press **u** to check the existing files on a fresh machine. This resumes verification. It does not reproduce either answer or resume token generation.
6. At the result, open **d** for the full run ID, time and hashes. Inspect the pair with **Enter**, then **a** for attempts and **s** for sources, returning to the pair with **Esc**. Compare submitted fields, six daily source cells and the independent calculation. After cleanup, reopening the result only requires the local library and saved files. A new run needs its own reservation.

## For the operator

**Staging is billable even if the person cancels later.** Use an existing verified Disk, an approved empty prefix and a single-use reservation outside both the repository and the input folder. Review the exact public statement, prompt and note before staging. The controller must be trusted. The reservation and its append-only dispatch markers protect against accidental reuse on this Mac. They do not authenticate the operator or enforce an account-wide billing limit.

Use Node 22 or later, the desktop dependencies, a Unix controller with Python 3.11 or later and `archil==0.26.1`. Run these commands at the repository root with that interpreter on the path. Set `SIDEWORK_PYTHON` to its absolute path for the desktop. Keep the same `SIDEWORK_DATA_DIR` when reopening. Use the existing private job credential at `~/.config/sidework/archil-api-key` under the controller account. Leave `ARCHIL_API_KEY`, profile and endpoint overrides unset. Never put keys in YAML, command arguments, evidence or worker environments.

### Inspect the local plan

```sh
file=examples/experiments/refunds-archil.yaml
python3 -B runtime/sidework.py experiment preview "$file"
```

Review the printed digest, dates, variants, hashes and cap. The digest binds absolute paths. Prepare the reviewed [Qwen GGUF shards](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) and [llamafile 0.9.2](https://github.com/mozilla-ai/llamafile/releases/tag/0.9.2) in one absolute directory without symlinks. The binary must be named `llamafile`. The exact shard names and all three SHA-256 digests are in [the catalog](../../runtime/experiment_catalog.py). No automatic download occurs.

### Bind the approval

The operator supplies `ARCHIL_REGION` and `SIDEWORK_ARCHIL_DISK_ID` through local configuration. Set `SIDEWORK_EXPERIMENT_RELEASE` to the absolute path of an owner-only `release.json` in a new owner-only directory. Use regular files, no links. Keep the directory, release, ledger and dispatch markers private through cleanup. The app never makes a reservation from YAML.

The release is a JSON object. Generate it through your approval process using these [validated fields](../../runtime/experiment_release.py). The [offline fixture](../../runtime/test_experiment_live.py) shows how to construct a local example.

| Fields | Required value |
| --- | --- |
| `version`, `plan`, `alias` | Integer 1, reviewed plan digest, and `demo` for this file |
| `prefix` | Unique authorized lowercase prefix, 12–80 letters, digits or hyphens, starting with a letter |
| `disk_name`, `region`, `target` | Assigned Disk name and region, and the [target_digest](../../runtime/experiment_release.py) computed on the operator Mac from the approved region and Disk ID |
| `expires_at`, `max_cost_usd` | ISO timestamp with timezone, and the approved dollar string with two decimals |
| `limits` | Exact reviewed limits from the preview. The example includes a hard cap of eight executions and 16 compute units. |
| `checkpoint_after_save` | JSON boolean. Use true for the planned interruption above. |

The example uses a $1.20 limit. Its conservative $1.08 estimate allows a month of hot and archive storage for 5.05 GB, 100 MB of outgoing data and 16 units. Verify current [pricing](https://archil.com/pricing), your account limits and [execution terms](https://docs.archil.com/compute/serverless-execution) before approving. This estimate is separate from a provider invoice. Reconcile any retained storage.

### Check, then stage once

Use the approved digest and absolute asset directory for the following local check.

```sh
python3 -B runtime/experiment_operator.py check "$file" --assets "$assets" --digest "$digest"
```

Expect 4,990,749,587 asset bytes and two jobs for this example. Only an authorized operator should then run the following paid step once.

```sh
python3 -B runtime/experiment_operator.py stage "$file" --assets "$assets" --digest "$digest"
python3 -B runtime/experiment_operator.py status --digest "$digest"
```

Look for `ready` and a completed staging check. Reopen the preview. A normal one-pair run uses five executions, one for staging, two for inference, one for grading and one to confirm the receipt. Each has 4 vCPUs, 8 GiB of memory and a 285-second limit. The command watchdog is 275 seconds and generation is limited to 252 seconds. Producers mount just their request, code, weights, optional note and individual output folder. Network egress is denied. The grader runs on a distinct machine with read-only mounts. The controller also recalculates the reference.

### Recover, inspect and clean up

After a lost confirmation reply, reopen saved runs in the original library. The controller stores the queue before claiming the grant. The same run can recover the original claim only with the same library, confirmation and reservation. If the run is still queued, **u Review live** shows the original run and cost ceiling. Press **y** only if you intend to start the remaining billable work. **Esc** backs out. Cancel the queued run to prevent dispatch. Never issue a new submission to recover an old one.

When a verification command or the final receipt check returns an error or disagrees with the saved evidence, the run ends **Incomplete**. Inspect the failed pair for the reason. Both saved outputs remain available. Resume cannot repeat the failed check. A missing reply has its own recovery rules below.

`status` reads the local ledger. `inventory` checks files and unfinished uploads in the assigned prefix. Inspect the original ledger and account before resolving uncertainty. Never start a second stage, replace the ledger or resubmit a producer. Allow at least 310 seconds from the latest recorded attempt before reconciliation. A timeout alone cannot establish completion. Recovery of an uncertain producer requires its matching output and final seal. If proof is missing, leave the run unresolved and report it.

For a single pair, a separately reviewed lost read-only response can use `authorize-readback` with the exact `--operation`, `--reviewed-event` incident digest from status, and original `--digest`. It only records approval. It requires a confirmed start and elapsed deadline. Resume the original run afterward. Each additional read uses two units. Two lost reads would bring the total to seven executions. Keep capacity for verification and cleanup.

After confirming that all work stopped, inspect the local outputs and both receipts. Use the original approval, even after expiry, to remove temporary assets and outputs.

```sh
python3 -B runtime/experiment_operator.py inventory --digest "$digest"
python3 -B runtime/experiment_operator.py clean --digest "$digest"
python3 -B runtime/experiment_operator.py inventory --digest "$digest"
```

Expect zero files and zero pending uploads. If retention was explicitly approved, add `--keep-receipt` to **clean** to keep only the verified manifest and grades at `receipt/verified.json` (at most 100 KiB). Check the retained byte count. Keep the prefix exclusive until the final inventory. The controller checks object identities before cleanup and again before each deletion. It hashes small files, including the verified worker answer and its final seal. A changed file, unverified output, unexpected object, outstanding execution or unrecognized upload blocks cleanup. A local lock prevents competing sessions on this Mac. The SDK deletes by key, so it cannot prevent a concurrent external replacement after the final check. Resolve ownership and status before touching anything else. The local library, job outputs, `receipt.json` and `archil-receipt.json` remain available for inspection.
