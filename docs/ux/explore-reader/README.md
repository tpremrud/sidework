# Returning to an article in Explore

**Tab away, come back, then quit and reopen.** The [starting version](https://github.com/tpremrud/sidework/commit/72f20e7471d6c037df122d2c3b3393c3f5f7f5af) returned to the top of Earthrise. The [reader](https://github.com/tpremrud/sidework/commit/e112c1b78aadfed79fdde4c70109174dfe950488) showed the same closing passage and original address each time.

![The same restart in two 34-column terminals. The left shows the opening. The right shows the final passage and original link.](restart.png)

## Clips

| Watch | What to check |
| --- | --- |
| [Narrow, 34 × 18](narrow.mp4) · 15.2 s | Matched automated terminals, side by side. Compare the last paragraph before leaving with the two returns. |
| [Wide, 95 × 28](wide.mp4) · 24.8 s | The same keys and complete bottom controls, before then after. |
| [Rex, 80 × 24](return.mp4) · 24.8 s | The full native terminal cells, before then after. The reading position survives a new process. |
| [An arrival while reading](arrival.mp4) · 16.4 s | A local test publication changes only the reserved line at 2 s. Tab back at 5.8 s. The other title has a link only. Return to Earthrise at 14.2 s. |
| [Read a newly saved NASA page](article.mp4) · 30 s | Save a link. Press **f** for the recorded Exa reply, **m** for a local extract, then **Enter** to read. Check photo credit at 11.8 s and the original with its anchor at 15 s. Reopening at 27.7 s restores lines 43–61. |

The arrival uses the [feed implementation](https://github.com/tpremrud/sidework/commit/8e37dead998b5fb2d172e4efa6520a62f488d4d6) with a controlled local collector. The new article clip uses the recorded [NASA response](../../../desktop/articles/source-check.md) and the [reviewed image description and credit](../../../desktop/articles/mutnovsky-rights.md). The harness intercepted **o** and compared the exact destination. It counted one recorded reply and one local extraction across two processes. The recording itself cannot prove those counts.

## Recheck locally

From the repository root with the locked desktop dependencies installed, run the following checks. They create temporary libraries. The article check uses an authored fixture in place of the recorded reply.

```sh
python3 -B desktop/test/reader-return.py
python3 -B desktop/test/reader-contents.py
python3 -B desktop/test/reader-briefs.py
```

For a manual comparison, use a disposable library. In Explore press **Enter** on Earthrise, then **End**. Press **Tab** twice. Quit, relaunch against the same library, return to Explore and press **Enter**. Compare the passage itself. The starting version’s Read marker varied across runs.

## Recording method

These text-mode captures were made on December 12, 2026. They use all visible terminal rows from automated PTYs or native Rex HTML cells. The videos typeset the cells with a consistent palette and add labels and reading time. They do not measure service latency or show native bitmap rendering. The test sessions had networking disabled. Actual browser launch and owner device checks remain open.

An independent review checked the five files, 1,112 decoded frames, 57 timed views and 64 source text digests. The [manifest](checks.json) records each file hash, frame count and hold time. Each view lists the SHA-256 of the underlying terminal text and a sampled RGB difference between the prepared view and decoded midpoint. Early recordings with partial controls or incorrect durations were discarded.
