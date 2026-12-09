# Projects and Explore design walkthrough

December 8. Code checked at `d1cd6a8`. The [startup instructions and Rex captures](README.md) reopen the Django and Earthrise walkthroughs. The [Snake frames](snake-card.txt) show the selected row and its detail in 34 × 18 and 95 × 18 local PTYs. The test uses the [recorded December 7 Snake receipt](../combined-rex-2026-12-07.json) behind a two-command fixture and runs the actual Ink entry point. No provider call is needed.

## The return to Projects

Thiti chose to see the finding before pressing Enter. On a narrow pane the selected check now reads:

```text
› Confirm the right wall
Right wall collision passed on
this revision
Snake · Dec 7
```

At 95 columns the title includes the ready state and the entire finding fits on the next line. Enter opens the saved evidence, led by that same finding. At 34 columns, it moved from row 12 of the old detail to rows 4–5. Other run rows use metadata. The selected completed check reads its accepted local result. Its preview gets up to two lines. A change of selection or attempt invalidates a pending response.

The Django coverage example previously ended at `1 of …` on the selected narrow row. The selected row now reads `Django · Incomplete` with `1 of 2 sources checked` underneath. Enter shows the usable Django 5.2 passage and separately identifies the unavailable 6.0 source. In the dated local exercise, **p** switched from December 8 with one of two sources to December 7 with two of two, then back again. [Replay regression](../../../desktop/test/project-replay.py)

## What a returning reader sees

| Before | After | Why |
| --- | --- | --- |
| A completed Snake row showed its task and date. Opening it placed two identifiers before the finding. | Implemented. Read the finding on selection, then open the full result and its identifiers. | Someone checking in beside Codex can make a decision before leaving the brief. |
| A partial Django row lost its denominator beside an empty-state message. | Implemented for loaded evidence. The selected row gives both counts. | One checked source is usable, and the other source may change the decision. |
| The first paint briefly says “No project checks yet” while saved evidence loads. | Proposed. Reserve the empty state for a confirmed empty response. | On return with a populated library, a blank or loading row is more accurate. |
| Recorded Projects highlights the whole row. Daily Projects and Explore highlight the marker and text. | Compare a subdued full-row selection with the current text-width highlight in the owner's Rex theme. Keep the selection arrow in both. | Alto's selected row is easy to follow into its detail. A full band of bright mint can dominate an adjacent coding pane. |
| At 95 columns the original URL splits the summary and photo from the NASA text. At 34 × 18 the reader can spend a viewport on introductory material. | Compare opening on NASA's first paragraph with the current summary-first entry. Keep the original one key away and the credit adjacent to the image. | Both are plausible reading experiences. The order decides what Enter means for an actual reader. |
| The wide body uses almost the entire available line. Some narrow action hints end in an ellipsis, including the combined S2/S3 footer. | Try a 60–65-cell measure for publisher paragraphs and reserve narrow help space for the current primary action and Back. | A paragraph benefits from a shorter return sweep. A clipped shortcut cannot teach its key. |

The Alto reference uses one highlighted list row and a detail area below. The SideWork choice to expand the selected finding borrows that relationship while allowing a narrow terminal its full width for evidence. The existing image and source surfaces give two different reading cases to compare. [Native Earthrise reader](earthrise-rex.png) · [34-column fallback](earthrise-text.txt) · [Citation-only MQSim](mqsim-detail.txt)

## Design system inventory

The approved [SideWork design rules](https://github.com/tpremrud/sidework/blob/ab32138/DESIGN.md) specify behavior. S3 implements its visual treatment in Ink. The course's third group covers building the interface. This inventory uses its system-setup exercise on the existing app. [AI for UI skills](https://aiforui.dev/learn/skills)

| In the four Ink rendering modules | Current use |
| --- | --- |
| Mint `#89c7b6` | Three declarations across the shell, Projects and Explore. Three foreground uses and three selection-background uses. Black is the selection foreground in three places. |
| Text | Eight bold declarations, six dim and one italic. The terminal supplies the font metrics. Projects calls dim metadata `muted`; Explore calls it `quiet`. Prose, attribution, date and navigation have distinct jobs even when their current styles match. |
| Space | Two cells of horizontal padding per side. Four rows of shell chrome leave 14 content rows at 34 × 18. The minimum pane is 30 × 9. The reader reserves 3–10 rows for an image when space allows. |
| Width rules | The shell changes its shortcut hints at 35 and 49 **content** columns. Projects changes shortcuts at 48. Explore's detail and list use 36 and 55. |
| Shared behavior | Both tabs already share text wrapping and truncation. The shell owns tabs and Back. The reader owns image placement and fallback. The two tabs define their row styles separately. |
| Enforcement | The S3 checkout has a Node test command and separate Python PTYs. It has no generated Ink theme, agreed reusable-component inventory, style validator or design CI baseline. |

[Shell](../../../desktop/main.mjs) · [Projects](../../../desktop/projects.mjs) · [Explore](../../../desktop/explore.mjs) · [Image rendering](../../../desktop/graphics.mjs) · [Text helpers](../../../desktop/text.mjs)

The first system decision is whether selection and information labels should share the same mint emphasis. Try both selection treatments with a dated result on screen. If they serve different roles, changing the selection later should leave article attribution and publisher text readable. The owner should settle that distinction before a theme or validator encodes it.

## Prototype card study

A stopped preview would open on this state. This is a design sketch.

```text
Blaine Loveseat · second view
Preview stopped
› Resume this preview
```

Resume would target the retained run `ui-abo-sofas-20261208-v1`, the same second view and item `B07HZ4NFSL`, through an awake, reachable Mac. If the Mac cannot be reached, show that state. Once the machine is running, SSH is a secondary inspection action. The separate sofa experiment proved a private tunnel on Mac and recovery of the selected product after a sandbox stop/start. The integrated card-to-preview action and physical iPhone walkthrough remain open.

## Verification and ownership

The local Snake regression failed on the old order and passed after the change at both widths, with no scrolling. A second regression caught the absence of the finding on selection. The article PTY verified the transmitted image bytes, NASA text and credit, text fallback, saved-link restart and citation-only detail. The native Mac evidence predates the selected-row change. The combined tree for S2 `b175531` and S3 `d1cd6a8` was `32179149`. Snake, Django replay and Earthrise PTYs passed on it. The Snake fixture substitutes the runtime's recorded replies in both trees.

The independent review of [draft PR #1](https://github.com/tpremrud/sidework/pull/1) found that a successful retry can disappear from the daily brief and an open evidence view can switch reports without input. The desktop/S3 owner is responsible for the list and selection regressions, with the main chat coordinating the combined check and PR description. The footer-anchor regression is fixed in `baeb29e`. The two review findings remain open. Owner acceptance still includes the Django prediction and the reading comparison. [Django exercise](https://linear.app/thiti-hackathon/issue/HACK-148) · [Reader exercise](https://linear.app/thiti-hackathon/issue/HACK-151)
