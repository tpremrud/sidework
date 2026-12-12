# Returning to saved work

Open **Wall contact** in the [23-second comparison](mixed.mp4). While you read the result, another check fails and a new result arrives for this task. Press **l** to see which run is open. Press **Esc** twice to return. On the right, Wall contact stays selected. The next **Enter** opens the replacement result.

![The original chat label fills the pane. The revised view keeps the outcome and file visible.](result.png)

![The original cursor jumps to Backup. The revised cursor stays on the new Wall contact result.](return.png)

## What changed

| Check | Before | After |
| --- | --- | --- |
| [Saved after restart](saved.mp4) | Dismissing a saved article erased its star. | Saved and Read survive hiding, restoring and reopening. Hidden articles contribute no suggestions. |
| [History shortcuts](history.mp4) | Across 32 key presses, g requested eight splits and p requested four previews. | Enter, g, p and s triggered no new actions from history. After leaving history, all four control sequences still worked. |
| [Checking a result](mixed.mp4) | A 197-character chat name displaced the answer at 34 columns. A refresh selected a different task. | The answer and checked file appear before the chat name. The open run stays pinned. Returning to eleven tasks selects the latest result for the same task. |
| [Returning from a form](handoff.mp4) | A saved result could change during import while the list still reported ready. | Returning checks the saved result again. The third row changes from ready to invalid and back to ready as the fixture changes. |

![After a fresh start, the restored article still has its star and check.](saved.png)

## Reproduce the checks

Run from the repository root with Node 22 or later and Python 3.11 or later. The terminal tests create temporary libraries and replace external actions with local handlers.

```sh
npm ci --prefix desktop --ignore-scripts
npm --prefix desktop test
node --test apps/registry.test.mjs apps/test/lifecycle.test.mjs
python3 -B -m unittest discover -s runtime
python3 -B -m unittest discover -s s3jobs
python3 -B desktop/test/history.py
python3 -B desktop/test/return-brief.py
python3 -B desktop/test/handoff-focus.py
python3 -B desktop/test/result-navigation.py
python3 -B desktop/test/project-views.py
```

* In **Explore** with a disposable library, open Earthrise, press **Esc**, **s** and **d**. From Inbox, press **x** three times to reach Dismissed. Restore with **d**, then press **x** twice for Saved. Restart with the same library. **Tab**, then **x**, shows the restored star and read mark. An earlier version could erase a star permanently. Restoring an article never invents a saved choice.
* In **Projects**, use **l** from the list or detail. **Home** and **End** reach the first and last lines of long evidence. **Esc** returns to the entry point. A malformed file offers a way to relink without printing the rejected text.
* In **Handoffs**, a changed or missing project blocks Run and Sync until a fresh selection. The desktop passes the displayed configuration digest to the runtime. Older command-line calls that omit the digest still use the current registration.

## Evidence and limits

The [action log](actions.json) compares [the starting tree](https://github.com/tpremrud/sidework/commit/72f20e7471d6c037df122d2c3b3393c3f5f7f5af) with [the tested application](https://github.com/tpremrud/sidework/commit/cb99aec41939e998c0492cd1b53ed552301fde52). Both used native Rex panes at 34 × 18 and 95 × 28. The videos use complete captured panes, captions and edited reading time. The Handoffs clip shows the revised build only.

The order in each SQLite triple is saved, read, dismissed. Hiding changed the original row to `[0,1,1]` and the repaired row to `[1,1,1]`. Restoring produced `[0,1,0]` and `[1,1,0]` respectively. The [feed test](../../../s3jobs/test_feed.py) also checks never-saved and unread articles, repeated cycles, reimport and rediscovery.

History entries record additional calls after each key. The older build lacks a separate browser count just before the first registered-detail probe. The delayed-preview trial measures that race independently. Results, damaged data and chat labels are synthetic. SQLite and the UI are real. Preview, browser, worker and chat actions were intercepted. No live account, physical phone or owner acceptance is represented.

The target sizes are 34 × 18 and 95 × 28. At 30 × 9 the tab names remain separate and the Projects footer shows Tab. The standalone reader can lose the selected article title at that height. At 34 columns the dismissal hint can truncate. Use the view sequence above.
