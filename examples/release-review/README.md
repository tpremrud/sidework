# Would you release this search change?

Adding brand and color to a title-only ranker raised the top-ten score from 0.6951 to 0.6986 on 8,956 historical US queries. A search for pink lights started returning curtains. A rollback gets the lights back and puts a reference book ahead of a sewing machine. Can a smaller change keep both wins?

## Run the saved comparison

From the root of your trusted checkout with Python 3.11+, use the same private library as the [desktop](../../README.md#try-sidework-without-an-account). The following commands use Bash or Zsh. If you already chose another library, keep that absolute path.

```bash
export SIDEWORK_DATA_DIR="${SIDEWORK_DATA_DIR:-$PWD/../sidework-try-data}"
python3 -IB examples/release-review/replay.py
```

This loads one named check and two previously recorded sets of first results. It makes no API requests and needs no account or model. Run it twice to inspect the same saved checks. It stops on a changed example or conflicting stored result. An ordinary import stores the expected products privately. The [five-query example](../search-checks/README.md) shows how to run a new ranker on an export without those labels.

## Compare in Projects

Open **My search checks** below **Review search changes**. If the library has multiple sets, choose **Catalog replay · 7276737c**. The full ID is printed by the command above. In a fresh library you start on Q001.

1. Press **↓ p ↑** to pin the sewing machine and return to the lights.
2. Press **c** for V1. The rollback fixes the lights and loses the pinned machine. Press **c** again for V2. This time both examples pass.
3. Press **a** to switch to the accepted list on the same V2 answers. The count changes from 49 to 51.
4. Press **n** for the next lost win, or **↓** five times. Inspect **Q006** with **Enter**, then **Esc**. Quit with **q**, relaunch and return to this check. Look for Q006, V2 and your pin. Press **a** again. The loss survives both rules.

## If a saved answer is missing

If SideWork reports an incomplete saved reply, close the review and use the same library. Run `python3 -IB examples/release-review/replay.py --restore-missing`. This checks the bundled files and both original reply fingerprints before restoring a missing reply through the local checker. It cannot replace a changed answer or recover a missing fingerprint. Keep damaged files for inspection and try the original replay in a new library if needed.

## Read the decision

Each of the 100 rows has a specific target product. Some also have other acceptable products. Both rules use judgments that already existed before either additional result was inspected. Switching rules reads the same replies. The desktop entry for this library is **Projects → My search checks → Catalog replay**.

| Ranking inputs | Target first | Any accepted product first |
|---|---:|---:|
| Before · title only | 50/100 | 50/100 |
| After · title, brand and color | 50/100 | 50/100 |
| V1 · revert to title only | 50/100 | 50/100 |
| V2 · keep brand and remove color | 49/100 | 51/100 |

- **Q001 and Q002** both pass in V2. The LED strips are back and the sewing machine stays above its book.
- **Q006** asks for a crochet case without hooks. V2 drops the case for a hook kit. Both scoring rules flag the lost win.
- **Q035** had the expected braiding hair in both earlier versions. V2 replaces it with a wig.
- **Q037** gets a different acceptable scooter. The saved target counts a miss. The accepted list counts a recovery. **Q042** also changes to another acceptable result.

Hold the release for review. The extra hit in the last column vanishes when you remove the two opening examples. The remaining 98 have 49 accepted first results under both the proposed change and V2.

## What the recording contains

The [historical US search experiment](../../experiments/search/README.md) reranked previously judged items for 8,956 queries. From those, this exercise selected 25 lost targets, 25 gains, 25 stable matches and 25 cases where neither ranker matched. Those groups deliberately balance the panel. Use them for a regression check. They cannot estimate average quality or prove a fresh gain.

The new local comparison ran two fixed BM25 variants against the same candidate products using the original token and tie-breaking rules. It kept one target per query, plus every other product with the Amazon ESCI Exact label. V1 is a rollback control. The separate historical Disk receipt covers the earlier comparison. This replay runs entirely on the local machine.

[Targets](targets.jsonl), [rollback replies](rollback.json) and [brand replies](brand.json) preserve the matches, disagreements and row order. Five queries have short display descriptions, some close to the original wording. The rest have neutral labels. Product identifiers are aliases scoped to each case. The task hashes identify this display copy. The original ranking files and the identity of any external author require separate verification. The input order reflects the selected groups. Use the recording to test the review workflow, never as a blind task for an agent.

For a local integrity check run `python3 -IB examples/release-review/test_replay.py`. The tests use a disposable library.
