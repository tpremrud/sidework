# Two-worker publication experiment

A producer writes three integers and a per-run nonce in an attempt directory. It flushes the data with `fsync`, writes and flushes a manifest, then renames the manifest into place. The controller dispatches a reader after the producer exits successfully. The reader gets only the exact attempt path. It opens the files, verifies the attempt name, size and SHA-256, then computes the record count and sum. The controller independently checks the digest of the submitted bytes and the expected count and sum. Every run has its own directory.

## Checks on December 6, 2026

| Check | Observation |
| --- | --- |
| Local processes, macOS arm64, Python 3.13.7 | An interrupted producer exited 41 after flushing the payload. A verification read rejected it with `no manifest`. A fresh attempt produced three records with sum 42 and the controller's expected digest. A one-byte, equal-length change made the reader reject the result with `manifest mismatch`. [Captured output](local-run.json) |
| Installed Python SDK 0.26.0 | An in-memory HTTP transport observed two `POST /api/exec` requests. The producer requested a conditional mount and the reader a read-only mount. The test executed their serialized commands in local subprocesses and decoded the results through the real SDK. [Repeat the check](check_sdk.py) |
| Live disk, AWS Northern Virginia, SDK 0.26.0 | Two successful sequential SDK executions on the owner-created disk. The fresh read-only worker returned 3 records totaling 42 and the independently expected digest. [Two-call raw trace](live-run.jsonl) |

Run from the repository root. The local check requires only Python. Changing run IDs and digests are expected because each invocation generates a nonce.

```sh
python3 spikes/archil/handoff.py local
```

The following setup creates a temporary virtual environment for the SDK check and the subsequent live run. Use Python 3.10 or later.

```sh
SIDEWORK_SDK_DIR="$(mktemp -d)"
python3 -m venv "$SIDEWORK_SDK_DIR"
"$SIDEWORK_SDK_DIR/bin/python" -m pip install 'archil==0.26.0'
"$SIDEWORK_SDK_DIR/bin/python" -B spikes/archil/check_sdk.py
```

## Prepare the regional disk once

In the console's API keys page, create a key in the same AWS region as the hackathon disk. Keep it in the controller's environment. The worker only gets its command, payload or path, and mounted disk. The block below is for zsh and reads the key with terminal echo disabled. Select the region where the key was issued. `aws-us-east-1` is the example for N. Virginia. The service also documents `aws-us-west-2` and `aws-eu-west-1`. [Console](https://console.archil.com/) · [Quickstart](https://docs.archil.com/getting-started/quickstart) · [SDK configuration](https://docs.archil.com/sdks/overview)

```zsh
export ARCHIL_REGION=aws-us-east-1
read -rs 'ARCHIL_API_KEY?Paste the regional Archil API key and press Return: '
echo
export ARCHIL_API_KEY
```

For a new dedicated Archil-managed disk, run this **once**. The command reserves a disk named `sidework-d0` in that region. Its only printed value is the disk ID. The probe can reuse the same disk for subsequent runs.

```sh
"$SIDEWORK_SDK_DIR/bin/python" -c 'import archil; print(archil.create_disk(name="sidework-d0").disk.id)'
```

For an existing disk, copy its `dsk-...` ID from the console or query the name with the same key and region. If creation returned an uncertain response, use this read-only lookup before issuing another create.

```sh
"$SIDEWORK_SDK_DIR/bin/python" -c 'import archil; print(*(disk.id for disk in archil.list_disks(name="sidework-d0")), sep="\n")'
```

## Run the live check

Set the disk ID from setup and run the probe in the same shell. The live path requests one default-size serverless execution for each role, creates one directory and retains its two files for inspection. The `submitting` line records the run directory before the requests. A `verified` line requires both successful exits and the independent comparison. A failed run may leave a partial attempt on the dedicated disk.

```sh
export SIDEWORK_ARCHIL_DISK_ID='dsk-replace-with-your-disk-id'
"$SIDEWORK_SDK_DIR/bin/python" spikes/archil/handoff.py live
```

The multi-disk execution API maps the alias `workspace` to `/mnt/archil/workspace`. The conditional producer mount allows it to create its unique directory and rename the manifest. The reader uses a fresh invocation with a read-only mount and a known path. The dedicated disk contains only trusted experiment data. Archil documents commit-before-response for a successful command. Its consistency model distinguishes a fresh open from a cached directory listing or `stat`. [Sharing disks](https://docs.archil.com/concepts/sharing-disks) · [Consistency](https://docs.archil.com/details/consistency) · [Serverless execution](https://docs.archil.com/compute/serverless-execution)

## What still needs a live trial

The two-call trial demonstrates sequential cross-execution visibility for this fixture. The separate five-call trial below checks overlapping client requests to disjoint directories, a fresh fan-in read, and an explicit process exit before a manifest was written. Abrupt infrastructure loss, warm-reader visibility under contention, and an independent controller dispatching after the real client disconnects remain open. The local retry used a fresh directory. A coordinator must still fence stale attempts before it accepts a result.

The pinned SDK's blocking call expects an inline result with `exitCode`. In a separate offline check, a synthetic HTTP 202 carrying only `execId` raised `KeyError('exitCode')`. The implementation of `completed_exec` identifies this limit. The behavior of a long live request remains unmeasured. Treat an ambiguous acknowledgment as unresolved until the controller reconciles the attempt. A streamed handle's explicit `disconnect()` stops its command and VM. [Published SDK 0.26.0](https://pypi.org/project/archil/0.26.0/) · [Streaming behavior](https://docs.archil.com/compute/serverless-execution)

## Five-call composition probe

The companion probe combines the [frozen Django observations and comparison script](../project-example/) with an independent Explore query. A local rehearsal runs distinct Python processes with a labeled synthetic Exa response. It makes zero network requests.

```sh
python3 -B spikes/archil/composition.py local
```

The live command uses the same SDK environment, three variables and dedicated test disk as the two-worker experiment. Run once per authorized trial. Capture stdout even if the program exits 1. Each trial leaves three small directories whose names begin with the recorded run ID.

```sh
"$SIDEWORK_SDK_DIR/bin/python" -B spikes/archil/composition.py live > composition-result.json
```

| Execution | Check |
| --- | --- |
| Project producer and Explore producer | Two concurrent requests get disjoint writable directories. One publishes the frozen observations and actual comparison script. The other attempts one bounded Exa MCP search for December skywatching articles. It persists observed titles and HTTPS URLs, or a failure status. |
| Project reader | After the first writer succeeds, a fresh read-only worker verifies the controller's two expected digests. It runs the same trusted script with changed arguments and checks which of the two releases qualify. A Python audit hook rejects socket connections and subprocess starts during the replays. |
| Interrupted writer | It flushes an unfinished file and exits 41 before publishing its manifest. |
| Verification reader | A fresh read-only invocation must see both producers' saved outputs and the expected uncommitted bytes. It withholds the partial result because its manifest is absent. |

The controller issues at most five SDK execution calls. It makes no application-level retry. It records client-side request intervals and available service duration fields. Overlap of client requests shows parallel dispatch. The provider does not supply independent VM overlap measurements in this response. Each failed check remains visible. A blocked Explore query can coexist with successful project replay. This exercise uses your development machine to dispatch calls. It does not test an unattended remote controller, scheduled refresh, provider indexing quality or release compatibility beyond the two pinned observations.

**Observed live trial, December 6.** Both producers returned successfully. The Django replay on one fresh worker used two argument sets, the same pinned script and the same evidence. It produced the two expected eligibility lists. The Explore worker made a public Exa query and saved three source links. A forced producer exit returned 41. A subsequent read-only verifier found its unfinished bytes and missing manifest alongside the successful Project and Explore outputs. All five probe checks passed. This harness is an experiment driven from the development machine. [Raw five-call trace](live-composition.json)
