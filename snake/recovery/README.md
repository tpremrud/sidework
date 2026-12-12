# Did a new sandbox recover the same game?

Three Archil trials recovered the saved game in a **different sandbox** on December 12, 2026. The original browser was closed. Each new browser showed the same paused board before input. One more move wrote a new save that survived the final stop.

[Watch the uncut comparison](trial-3/uncut.mp4) · [Compare the boards](trial-3/verified.png) · [Inspect the recorded observations](trial-3/trace.json)

The silent video records a comparison page as the test ran. The images are captures from two independent Chrome processes. They stay on screen while the test checks Disk. At about 12 seconds compare the bent snake, the orange food and **Resume** on both sides. At 18 seconds the new save appears. At 22 seconds the comparison returns to the move 2 captures to test a damaged local copy.

## See the check in Rex

Use the [no-key walkthrough](../../README.md#try-sidework-without-an-account) **from this checkout**. Start with `npm ci --prefix desktop` in this repository so you stay on the revision that contains the recording. Use a fresh data directory as shown there.

1. Under **Recorded on Archil**, choose **Snake · Score 1 restored** and press **Enter**. The first result covers the December 9 restart.
2. Look for **Recorded on Archil · Dec 12**. At 95 × 28 both results fit. At 34 × 18 use **End** when the footer offers it, or scroll down with **↓**. The new result reports the board match in a different sandbox, move 3 and the rejected copy. Open [the comparison](trial-3/verified.png) to see both boards.
3. From the result, press lowercase **l** for the trace. Go to the bottom with **End** or **↓**. Compare the two sandbox fingerprints and the full SHA-256 values for the pre-launch save and move 3. **Home** or **↑** returns to the top. **Esc** returns to the result.

The combined Projects view supports **Home** and **End**. The standalone recovery branch uses arrows.

Rex reads the eight pinned files from trial 3. If any are missing or changed, it withholds the December 12 result. Reopen the result after restoring the original files. The December 9 sample has its own evidence. Opening either recording reads local files only.

## Verify the recordings offline

Use Node 24 from the repository root. No installation, credentials or cloud access are needed for this check.

```sh
node snake/verify-recovery.mjs
node --test snake/verify-recovery.test.mjs
```

The first command checks all three recordings. Pass a single folder such as `snake/recovery/trial-3` to inspect one. The verifier checks the eight original input files per trial against pinned SHA-256 digests, then reports results only when the full batch passes. A failed check or a repeated trial exits with code 1. A copy of an original trial works in a temporary folder. A new run needs its own review and pins.

The tests use disposable copies. They cover a different board at the same score, a missing save check, a reused browser, a missing Stop confirmation, an edited stop time or source revision and a recording filed under the wrong trial.

| Recorded run | Stop to verified pause | Unchanged before input | Food cell | Save → next save, bytes |
| --- | ---: | ---: | ---: | ---: |
| [1](trial-1/trace.json) | 9,634 ms | 963 ms | 242 | 105 → 108 |
| [2](trial-2/trace.json) | 4,457 ms | 847 ms | 6 | 103 → 106 |
| [3](trial-3/trace.json) | 4,346 ms | 844 ms | 52 | 104 → 107 |

The timer starts at the Stop request and includes confirmed shutdown, removal of the test sandbox, creation of the replacement, a fresh browser, an independent Disk read and a pause check. Elapsed time uses a monotonic clock. UTC timestamps have millisecond precision and can differ by 1 ms. These are the three attempts with the bundled app at [41d7414](https://github.com/tpremrud/sidework/commit/41d7414edfa28b5f71ad7946cef5e1990db8a5f4).

## What to look for

1. In [the operation log](trial-3/operations.ndjson) an empty browser opens a fresh registration. A new directory and writer reservation precede the first sandbox. Right eats food, then Up turns the snake. **Save progress** pauses it on move 2. Its body occupies cells 148, 166, 165 and 164, counting from zero in row order on an 18 × 18 board.
2. Compare [the original bytes](trial-3/saved.json) with [the restored bytes](trial-3/restored.json). The test reads the file independently with Disk GetObject before and after the first stop, then again in the replacement before input. The second mounted-file SHA-256 matches **before** its game command runs and again after startup. The two sandbox IDs differ. The same Disk path is used throughout the trial. IDs are shortened SHA-256 fingerprints. Each trial uses a separate directory.
3. Compare [the saved browser](trial-3/before.png) and [the new browser](trial-3/after.png). Both say **Score 1** and **Resume**. The board stays still and the new browser sends zero writes. The server stores the phase as `playing` so the next move is legal. Pausing is visible in the browser. The checker derives the expected 360 × 360 canvas from the saved cells and compares both recorded RGBA hashes, the game fields and the visible controls.
4. [Move 3](trial-3/next.png) advances the head to 149. The [new file](trial-3/next.json) has revision 4. Its hash matches the independent read after shutdown. Both stopped test sandboxes and their exact game directory were removed.
5. [One changed byte](trial-3/rejected-copy.json) changes revision 3 to 2 on a **local copy**. The [rejection](trial-3/rejection.json) identifies the byte offset and digest. The intact file verifies again. The checker tests consistency of these recorded observations. It does not contact Archil or authenticate the origin of a recording.

## Live use and ordinary restart

[Open a trusted prepared app](../../apps/README.md) to play on your account. In Projects, use **s** to stop and **l** to inspect run history. Open normally restarts the registered sandbox if it still exists. The [December 9 sample](../../desktop/receipts/snake-restore.txt) in Rex also covers a restart. Neither path deletes a sandbox.

For these trials the test operator retired **only** a disposable, confirmed stopped sandbox and verified its absence before using Open again. The launcher then created a different sandbox on the same save directory. There is no automatic replacement button. Keep personal sandboxes and saves intact.

The [app history](trial-3/history.json) establishes a save match and whether the sandbox changed. The browser comparison separately establishes the board and paused state. A later save has its own hash. If a stop or save check is uncertain, keep the original library and retry **Stop app** there. If the on-Disk file differs from the last verified save, preserve both copies and investigate the mismatch before opening.

For the separate local interruption experiment, run `node --test snake/server.test.mjs`. It uses loopback and temporary files. A forced exit on either side of the save rename followed by a retry must leave exactly the same bytes as a healthy move.
