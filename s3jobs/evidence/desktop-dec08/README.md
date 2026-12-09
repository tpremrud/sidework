# December 8 S3 desktop walkthrough

## Try it in Rex

From the S3 checkout, run these commands in a terminal pane. The helper creates a new temporary library, uses the dated Django observations from the December 7 trace, runs the original Python rule locally, and adds the recorded MQSim citation. Each invocation prints the path of its own library. The same path can be used again after quitting.

```sh
npm ci --prefix desktop
demo_dir="$(python3 -B desktop/test/seed-owner-walkthrough.py)"
SIDEWORK_DATA_DIR="$demo_dir" npm --prefix desktop start
```

**Django prediction.** Enter the Django row and find the replay shortcut. Press **r**. Before confirming, predict the eligible releases, whether the source date will change, and how many calls the publishers will receive. Try **n**, inspect the existing result, then press **r** and **Enter**. Compare both rules against the same source passage. [Owner walkthrough issue](https://linear.app/thiti-hackathon/issue/HACK-148)

**Article prediction.** Switch to Explore and open **Apollo 8’s Iconic Earthrise**. Compare the summary with the NASA text, find the image credit, and use **o** for the original. **End** reaches the end of the mission caption. Predict what survives without inline graphics and what the MQSim entry can show from its citation. Reopen the same library with `SIDEWORK_GRAPHICS=text SIDEWORK_DATA_DIR="$demo_dir" npm --prefix desktop start` to check. [Owner reading issue](https://linear.app/thiti-hackathon/issue/HACK-151)

## Django verification

The attached Rex for Mac 1.0.0 client displayed the replay shortcut at 95 × 63 and 34 × 63 cells. The narrow preview showed the saved date and snapshot prefix, both Python rules, **Enter run** and **n cancel**. Cancel left one result. Confirm created a second result with the same full snapshot digest and identical source records. The existing Rex pane retained focus. [Wide detail](replay-wide.txt) · [Narrow detail](replay-narrow.txt) · [Narrow preview](replay-preview-narrow.txt)

| Required Python | Eligible Django releases | New publisher requests during verified replay |
| --- | --- | --- |
| 3.11 and 3.12 | 5.2.8 | Baseline seeded locally |
| 3.12 | 5.2.8 and 6.0 | 0 |

The replay receipt reported zero source calls. A Python audit hook in the local job host separately observed zero URL requests and zero socket connects. The selected comparison script ran on the saved JSON inputs. The displayed result distinguished the December 7 source observation from the December 8 replay and showed the earlier decision. [Run IDs and snapshot](replay.json) · [Wide result](replay-result-wide.txt) · [Narrow result](replay-result-narrow.txt) · [Original collection](../../live-project-evidence.json)

## Article verification

The 95-column Rex pane rendered the archived Apollo 8 photograph, its NASA/Bill Anders and NSSDCA credit, the prepared SideWork summary, and both paragraphs of NASA text. The rights record covers the publisher text and photograph separately, including each host’s access rules and the retained digests. [Native Rex screenshot](earthrise-rex.png) · [Text and image rights](../../../desktop/articles/earthrise-rights.md)

At 34 columns in text mode, the alt text, credit, original URL and keyboard actions remained available, and End scrolled to the final sentence. Pressing **o** handed the canonical NASA URL to macOS. MQSim opened as **Link only** with its DOI. The Ink PTY regression also exercised a missing PNG, compared the transmitted image bytes with the NASA asset, reopened a pasted and saved article, and retained the original SideWork field note. [Text mode](earthrise-text.txt) · [End of caption](earthrise-text-end.txt) · [Original action](earthrise-original.txt) · [MQSim](mqsim-detail.txt)

## Repeat the local checks

```sh
npm --prefix desktop test
python3 -B -m unittest discover -s s3jobs
python3 -B desktop/test/project-replay.py
python3 -B desktop/test/article-reader.py
python3 -B desktop/test/walkthrough.py
python3 -B desktop/test/topic_edit.py
```

Seven desktop tests, ten Python job tests and all four Ink PTY walkthroughs passed on the S3 working tree based on `a4bbdc7`. This verification used local execution with zero Archil jobs. The saved-source prediction and the owner's comparison of reading in Rex with opening NASA remain unchecked. The later short-lived summary worker has its own issue. [HACK-182](https://linear.app/thiti-hackathon/issue/HACK-182)
