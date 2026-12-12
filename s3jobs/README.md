# Return to SideWork

Start the terminal UI with `npm ci --prefix desktop` and `npm --prefix desktop start` in this checkout. The Projects and Explore tabs share local data at `$SIDEWORK_DATA_DIR` or the existing SideWork data directory.

## Follow and read

Press Tab for Explore, then **t** for interests. Choose a topic with the arrow keys, choose an hourly, daily or weekly cadence with **c**, and press **Enter** to follow. **a** accepts a custom topic and **e** edits a suggested name before following. Press **u** to pause a topic. Suggestions are optional. Following writes an immediate due occurrence and wakes one worker. Duplicate wakeups for the same slot share the durable claim. Later slots are measured from that first collection. Several missed slots coalesce into one bounded collection when the controller returns.

Use **t** to return to the inbox. **Enter** opens a story and records that it was read. **o** opens the publisher. **s** saves it, **d** dismisses or restores it, and **x** switches between Inbox, Saved, Read and Dismissed. **a** opens the reading-list importer. Paste one URL per line, optionally followed by a tab and a title. Topic suggestions use the imported titles and links. Existing S1 saved links and the illustrated sample are still available.

A new brief can arrive while an article stays open. The line below the article shows what changed. Press **Esc** to return to the list with the current article selected. A dated count records what that check added. Already known links and an empty result have separate labels. A failed or interrupted check keeps the previous good brief and its original time available. See the [open-reader replay and measured timings](../docs/ux/proactive-briefs/README.md).

The awake Mac controller invokes `python3 s3jobs/feed.py tick` independently of a project check. With the S3 branch alone, run this command manually or from an existing scheduler. One tick claims one eligible topic. Each collection searches for up to three attributable source links. Set `SIDEWORK_FEED_BACKEND=archil`, `SIDEWORK_PYTHON` to a Python with `archil==0.26.0`, `ARCHIL_REGION`, and `SIDEWORK_ARCHIL_DISK_ID` to run the collection in an Archil execution and verify its saved artifact from a fresh read-only worker. Keep credentials on the Mac. By default the written collector runs locally using the public hosted Exa endpoint. Publisher dates are shown when the provider supplies them. The brief date is the collection date.

The recorded live run in [archil-reading-brief.json](evidence/archil-reading-brief.json) used a synthetic follow for Storage systems. It shows three deduplicated public sources and the artifact reference. Buttons in your own reading list operate on your own stored records.

## Reopen a project

The daily brief shows task changes since the last time their rows were visible. A recovery links the failed run and successful revision. The newest unresolved failure remains visible even when it predates the last visit. Once S2 runtime is present, the component reads its verified run records. Press **Enter** to inspect a task and **g** for a project with a bound Codex or Claude chat. To add a local binding, use `node desktop/session-link.mjs bind PROJECT --cwd /absolute/project 'codex UUID'` or `'claude UUID'`. Use **v** to visit the separately labeled recorded desktop walkthrough.

On Projects, press **c**, then **Enter** to collect two dated Django sources. Press **r** for a preview of the rule; **Enter** replays it against the same snapshot. A second replay changes the rule from Python 3.11 and 3.12 to Python 3.12. Inspect the exact source passages and coverage in the Django result row. **p** opens an earlier complete comparison if current evidence is partial. Reopening the display makes no discovery call. Use the same Python/region/disk settings with `SIDEWORK_RESEARCH_BACKEND=archil` for cloud-backed collection and replay.

## Verify locally

```sh
npm --prefix desktop test
python3 -B -m unittest discover -s s3jobs
python3 -B desktop/test/walkthrough.py
python3 -B desktop/test/proactive-brief.py
```

The POSIX PTY walkthrough uses an isolated data directory, an S1 saved link and synthetic S3 URLs. It exercises tab switching, topic navigation, reading-list paste, detail opening and quitting through the installed terminal UI.
