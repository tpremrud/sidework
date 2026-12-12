# A brief arrives while you read

[Watch the 26-second Rex replay](while-reading.mp4). An article arrives while Earthrise is open at its last paragraph. **Esc** returns to the Inbox with Earthrise selected and the new citation underneath. A single timer Project runs through the arrival.

![The original reader has no notice after 7.3 seconds. The updated reader shows one new article and an Esc hint within 2.6 seconds.](before-after.png)

Both trials saved the link. In the original reader, two more polls left the screen unchanged at each size. In the updated reader only the status row changed, row 16 of 18 or 26 of 28. The two builds lay out the final passage a line apart. Each trial compares its own before and after text.

## What ran

The Mac was awake. Each trial used a new local library, the ordinary controller, an actual timed Project and a source reply simulated at the HTTP boundary. The controller claimed a scheduled slot after the reader reached the last paragraph. No key was pressed between scheduling and the first visible notice. The ready Project result was checked against its worker output. Existing entries marked Recorded on Archil were left alone.

The videos show full captured terminal grids with edited holds. The measured times come from process and SQLite events and terminal observations. There was no live provider call, cloud job, sleep test or physical phone test.

## Timing in native Rex

The table uses milliseconds, rounded to the nearest millisecond except for dispatch. Publication is the return from committing the receipt and the articles. The final column ends at the first complete pane observed with the new status. Sampling and terminal capture overhead are included. A failed attempt publishes a failure receipt.

| Result | Pane | Due to claim | Claim to dispatch | Source | Reply to commit | Commit to status |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| One new | 34 × 18 | 2,109 | 0.303 | 453 | 6 | 2,548 |
| One new | 95 × 28 | 2,774 | 0.371 | 452 | 2 | 2,348 |
| Delayed | 34 × 18 | 2,520 | 0.290 | 3,403 | 2 | 2,835 |
| Delayed | 95 × 28 | 3,057 | 0.385 | 3,405 | 2 | 2,940 |
| Failure | 34 × 18 | 2,901 | 0.469 | 452 | 1 | 2,347 |
| Failure | 95 × 28 | 2,561 | 0.358 | 454 | 1 | 2,378 |

The normal arrivals took **5.116 s and 5.576 s from due time**. Collection and the wait for the first scheduled tick are separate from reader latency. All six statuses appeared within two healthy 3.5-second polls. The original reader had no badge at the ends of its 7.490 s and 7.521 s post-commit observation windows.

- [Failure in Rex](last-good.mp4) shows the previous link, date and time next to the new failure. Opening the earlier citation and reopening the app both worked. Its original receipt is unchanged.
- [Arrival from Saved](from-saved.mp4) is a separate automated terminal run. Esc keeps the Saved filter. **i** selects the delivered citation in the Inbox. The second configured Project stayed idle with unchanged settings. The badge appeared 2.458 s after publication at 34 × 18 and 2.548 s at 95 × 28.
- [Stage times and build revisions](timings.json) identify each trial. [Saved receipts](receipts.json) contain the exact synthetic article keys. Each trial made one scheduled request. After reopening, the list still showed the same dated count and the reader had no second alert.

## Reproduction

With the desktop dependencies installed from the lockfile, run these checks from the repository root.

```sh
python3 -B -m unittest discover -s s3jobs
node --test desktop/test/brief-delivery.test.mjs
python3 -B desktop/test/proactive-brief.py
```

The [terminal test](../../../desktop/test/proactive-brief.py) uses disposable data and an offline reply. It checks the real controller, a running timer Project, the first alert, focus, one dispatch, the exact new row, a clean reopen and the verified Project output. Its printed time starts at dispatch. The separate instrumented traces above also measure the earlier due time and the commit boundary.

The captures use disposable combinations of pinned revisions. The original is `72f20e7`. Native Rex uses feed `cce60e5`, reader `243612c` and Projects `43609bf`. The filtered terminal run uses `eae4468`, `93bda50` and `8d74496`, respectively. The integrated reader provides the persisted paragraph, the filtered shortcut and the return across tabs. The standalone feed branch carries a small reader hook for testing the open-article path independently. The [storage tests](../../../s3jobs/test_delivery.py) also exercise failures, competing claims, missed schedules, duplicate links and an interrupted transaction.
