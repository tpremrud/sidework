# Hand off a project check

The Projects pane accepts selected files from an existing project. A Mac controller can keep running after you quit Rex. Each submission pins the selected bytes, the trusted Python or Bash check, its arguments and its promised output. The project brief can reopen a ready result by run ID.

## Try the local worker

Use Python 3.9 or later. From the repository root, open two terminal panes. Start the controller in the first one.

```sh
python3 -B runtime/sidework.py serve
```

In the second pane, register the deliberately broken Snake example and submit it.

```sh
python3 -B runtime/sidework.py configure Snake spikes/snake-project/example \
  --task 'Check the right wall' --file handoff.json --file snake.py \
  --file test_snake.py --file verify_wall.py --check verify_wall.py --auto
python3 -B runtime/sidework.py sync Snake
```

Quit the submitting pane. Run `python3 -B runtime/sidework.py runs` in a fresh one. Version one reports that the snake moved to (4, 1) on a four-column board. Change the right-wall comparison in your working copy from `x > width` to `x >= width` and sync again. The new run passes. The old result still identifies its original snapshot. Consecutive syncs of the same selected bytes and check configuration share a receipt. Restoring an older revision after syncing another version creates a new receipt for the restored revision. An explicit `run Snake` requests another check. Supplying `--key` makes a manual request idempotent.

## Use the desktop pane

Install the desktop dependencies with `npm ci --prefix desktop` and start `npm --prefix desktop start` in Rex. In Projects, `h` opens handoffs. Press `i` to choose the folder, list the selected paths, state the task and name a selected trusted script. Include handoff notes and prior results by path. The confirmation screen shows exactly which files will be sent. Choosing automatic checks enables a check whenever a sync changes the selected revision or configuration. Use `p` to cycle registered projects, `s` to sync, `r` to request a run, or `d` to start the independent controller. Escape returns to Projects. The foreground `serve` command is convenient for watching and stopping a trial. The detached `start` command prints its PID and log location. Keep the Mac awake.

## Run a cloud check

Install `archil==0.26.0` in a Python environment and point `SIDEWORK_PYTHON` at that interpreter for the desktop. Use that interpreter to run `serve`. Configure the actual disk and region with `SIDEWORK_ARCHIL_DISK_ID` and `ARCHIL_REGION`. Supply `ARCHIL_API_KEY` to the controller process or save the key in the owner-only file `~/.config/sidework/archil-api-key`. Register the project with `--backend archil` or choose archil in the pane.

The controller issues a short Archil execution to publish the selected bytes and their manifest. A fresh read-only mount verifies them. A check worker runs from a copy of that snapshot and publishes its output. A final read-only invocation validates the output before the controller accepts it. A sync-only import uses the first two steps. Reopening the cached result verifies its local checksum. To verify the cloud copy again, run `show RUN_ID --verify-source`, which uses another read-only execution. [Serverless execution](https://docs.archil.com/compute/serverless-execution) · [Mount semantics](https://docs.archil.com/disks/files-and-objects)

For this prototype, select up to 50 regular files totaling 48 KiB. Reference only trusted scripts. The local backend runs them with your OS permissions. Python or Bash gets the selected files in its working directory. It receives no controller credentials in its environment. By default, success requires exit zero and nonblank UTF-8 stdout up to 64 KiB. Declare `--output relative-file.txt` to read a text artifact that the check creates. Its path must be separate from all selected inputs. Use repeated `--arg` for script arguments. Each command is limited to 15 seconds.

## Recovery and evidence

`SIDEWORK_DATA_DIR` overrides the data root. The controller holds a process lock, stores receipts in SQLite and verifies the accepted cache before use. A superseded attempt cannot overwrite an accepted result. An unresolved dispatch becomes unknown after controller restart. Inspect external effects before `retry RUN_ID --reconciled`. A failed sync leaves the previous accepted project snapshot available. The selected backend retains completed and partial attempt files for inspection.

Run `python3 -B -m unittest discover -s runtime` for the local checks. [Live Rex evidence](evidence/rex-archil-2026-12-07.json) records a successful test against a synthetic fixed Snake revision, the submitting client exit time, the later independent dispatch, and the result reopened from a fresh Rex session and checked against Archil Disk.
