# Replay a Projects decision

Collect two public Django release notes and ask whether both support your project's Python versions. Run these commands from the repository root. Choose a new directory for each collection and a new file for each result.

```sh
python3 s3jobs/project.py collect --out /tmp/sidework-evidence-today
python3 s3jobs/project.py replay --snapshot /tmp/sidework-evidence-today --rule 3.11 --rule 3.12 --out /tmp/sidework-strict.json
python3 s3jobs/project.py replay --snapshot /tmp/sidework-evidence-today --rule 3.12 --out /tmp/sidework-revised.json
```

Each observation identifies the publisher's passage, URL, document digest and collection time. A failed lookup stays visible in the coverage count. For a new collection after a failure, choose another directory. The trusted comparison is the repo's `spikes/project-example/compare.py`. To supply a compatible owner-authored check, pass the same trusted `--script` path to both commands. A digest binds the check to its original snapshot. The `sourceCalls` count covers SideWork fetching the publishers.

For Archil, use the SDK interpreter from the [Archil runbook](../spikes/archil/README.md), set the region, existing disk ID and regional key, and add `--backend archil` to collection. Replay inherits the backend. Each live collection uses one default execution. Each live replay uses one execution to generate and save the result and one fresh read-only execution to verify it. [Observed live outcomes](live-project-evidence.json) · [Archil execution](https://docs.archil.com/compute/serverless-execution)

In Projects, select the Django release check and press **r**. The confirmation names the source date, snapshot ID prefix and next Python requirement. The selection stays fixed if another collection arrives before you press Enter. Open the result to read its passages. **[** and **]** choose a verified publisher link and **o** opens it. A partial run can show the previous complete decision with **p**.

A new result has a neighboring `.sha256` receipt. A reader checks the exact saved bytes and the embedded source snapshot before displaying an accepted outcome. An older built-in comparison without a receipt is labeled as recomputed from its saved inputs. An unreadable record appears as an integrity warning alongside the other Projects. To exercise the change of snapshots and the navigation in an interactive terminal fixture, run `python3 desktop/test/project-replay.py`.
