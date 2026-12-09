# SideWork design rules

## Layout

**Lead a completed work card with the outcome.** At phone width, the title and the answer belong in the first viewport. Put the run ID, snapshot digest and other diagnostic details after the answer. Someone checking in while Codex works should see “Right-wall collision passed” without scrolling past identifiers. Use a 34-column terminal for the layout regression check.
<!-- 2026-12-08: “the strength would be in the returning” -->

## Copy

**When a check ends with partial coverage, show “Incomplete” and the checked and expected counts.** For example, “Incomplete — 1 of 2 sources checked.” Keep the evidence from the source that finished available. The reader needs to know how much of this result they can rely on. A previous result has its own date and coverage.
<!-- 2026-12-08: “so we know that it really did not finish, but not that it failed” -->

## Interaction

**Let people read an article inside Explore.** Show its permitted text and credited images. Keep the original one action away. For a citation with no permitted body, show “Link only” and offer the original. An Explore reader may have only this pane open.
<!-- 2026-12-08: “there will be friction to open the original, though we must always have that on hand” -->

**Enter opens the artifact identified by the card.** A completed check opens its saved evidence for that run. A UI prototype opens the exact preview for that run and variant, including the selected item when the card refers to one. If its sandbox has stopped, offer to resume that preview. Show its state when it is unavailable. Keep SSH as a secondary action for inspecting the machine. This lets someone review from Mac or phone and reach the hosting machine when they need it.
<!-- 2026-12-08: “Enter opening the saved evidence for a completed check and the exact preview for a UI prototype. Keep SSH as a secondary action.” -->
