# First visit in Rex

A fresh library used to select the Django collector. Getting to the saved game took **↓ ↓ Enter**, then a reader had to scroll through the report in a split. Now **Enter** opens the result with the saved and restored move, the score and continued play together. Existing projects still take priority.

| Before | After |
| --- | --- |
| ![The empty brief selects Django and clips the action](before-34-brief.png) | ![Snake is selected and Enter says View restore result](after-34-brief.png) |
| ![The original restore report runs below the fold](before-34-snake.png) | ![Move 2 and score 1 appear twice, followed by move 3](after-34-snake.png) |

## Check the two answers

From the game, press **Enter** to compare the two recorded workers. Decide which answer to trust. Press **Enter** again to check both using the local daily totals. The difference is $133.907 billion. An earlier Archil worker checked the instruction and independently calculated the close. The calculation you run now happens on your Mac.

| Recorded submissions | Local calculation | Changed input on retry |
| --- | --- | --- |
| ![Two workers disagree](after-34-treasury.png) | ![The local arithmetic and both verdicts](after-34-checked.png) | ![Changed inputs remove the verdict and offer retry](changed-input.png) |

In a disposable checkout, change one total, retry, put back the original and retry again. Removing the worker receipt produces a [different error](missing-receipt.png). See [how to inspect the source and the limits of these checks](../../../desktop/receipts/README.md). A file digest can detect changes to the bundled bytes. The local check cannot certify the history of a cloud run.

## Compare full panes

| View | Before | After |
| --- | --- | --- |
| Projects | [95 × 28](before-95-brief.png) | [95 × 28](after-95-brief.png) |
| Snake | [95 × 28](before-95-snake.png) | [95 × 28](after-95-snake.png) · [Trace excerpt](trace.png) |
| Treasury | [34 × 18](before-34-treasury.png) · [95 × 28](before-95-treasury.png) | [95 × 28](after-95-treasury.png) · [Local result](after-95-checked.png) |
| Set up Archil | — | [Local checks only](local-setup.png) |
| Explore | [34 × 18](before-34-explore.png) | [34 × 18](after-34-explore.png) · [Long list](long-list.png) |

## How to reproduce

Follow the [no-account instructions](../../../README.md#try-sidework-without-an-account) for this draft. To compare the previous version, check out `a386438` in a second directory and use the same launch commands with a new library. For Treasury on the old version press **Esc ↓ Enter** after Snake. On the new version **Esc** returns from the local check to the selected Treasury row. **Tab** opens Explore.

These images show whole Rex panes on macOS with the same initial library contents, terminal dimensions and color settings. Rex exported the live terminal cells as HTML. They were rendered locally with the same dark background and Menlo type in both versions. The pictures omit desktop chrome and surrounding sessions. The long list adds twelve example links locally. Network access was denied for the SideWork process. Nobody signed in or started a new cloud job to make these screenshots.

The [terminal regression test](../../../desktop/test/first-minute.py) exercises both sizes, changed and missing files, recovery in the same process, registration completing after Escape and a longer reading list. Run it from the checkout with `python3 -B desktop/test/first-minute.py` after installing the desktop dependencies.
