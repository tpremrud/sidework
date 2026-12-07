# Hand off an existing Snake check

From the repository root, run `python3 -I -S -B spikes/snake-project/rehearse.py` with Python 3.9 or later. It uses only the standard library and a temporary directory.

The handoff names one check. Moving right from the last column must end the game. Each worker reads the selected handoff, test and game logic from one local snapshot. Version 1 reports the out-of-bounds position `(4, 1)`. Fixing the right-wall check in the working copy lets version 2 pass. Rerunning version 1 reproduces the original failure.

The driver expects exit codes 1, 0 and 1. It checks the copied filenames and records which existing fixture files each process opens. An unselected file stays in the working project. This rehearsal models project selection and pinning on a local filesystem. The driver launches the workers explicitly. The worker runs the supplied check, and the fixture supplies the one-line fix.

## Three live Archil executions on December 7

The first execution wrote the handoff, game logic and test for two revisions to Archil Disk. The second reopened the pinned files, tested each revision and saved both outcomes. A fresh execution mounted the disk read-only, checked the result against its receipt and returned the failure for v1 and pass for v2. The host independently checked both outcomes. The service reported 653, 244 and 156 ms respectively in this single trial. The test used zero search or model calls. [Recorded run](live-2026-12-07.json)

To replay the three roles locally, run `python3 -B spikes/snake-project/cloud.py`. The live entry point uses the region and disk settings in the [Archil runbook](../archil/README.md), the pinned SDK, and an explicit `--live` flag. The experiment driver on the Mac dispatched all three steps. A running SideWork controller still has to demonstrate dispatch after its submitting Rex session closes.
