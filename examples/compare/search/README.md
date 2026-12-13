# Compare search rankings locally

The eight queries and 24 products here are invented. The current release puts pink curtains first for “pink lights”. Removing color can recover the string lights while replacing a crochet case with a kit containing hooks. Check both changes before drawing conclusions.

## Try a repair in Rex

[Start SideWork](../../../README.md#start-sidework), open **Projects → Compare implementations** and press **1**. The three scripts use the same invented queries. Review [Current](current.py), [Keep brand](a.py) and [Type then color](b.py) before running. Use trusted Python only. Local code runs with your OS permissions.

1. Check **Local**, **8 cases** and **0 calls**. Use **d** to review the changes, **Esc** to return and **Enter** to run.
2. **Keep brand** passes 6/8. On the lights, press **↓** to reach the sewing machine. Press **p** to keep it pinned. Press **n** to see the crochet case, then **Enter** to compare the hook kit with the requested case.
3. Press **t**, read both examples and press **Enter** to save a local repair request. You control whether to share it. An agent can return one revised Python file.
4. Try [the supplied repair](repaired.py). Press **v**, paste the absolute path to that file and press **Enter**. Read the diff, then press **Enter** again. Only the revision runs, first on the selected pair and then on all eight cases if both pass.
5. The supplied revision passes 7/8. **n** shows the remaining backpack loss. The release and the repair tie on totals but miss different queries. **i** shows the evidence. On a revision with new misses against its parent, **x** visits those misses separately.

The example shows **Review** because these eight invented queries have no release policy. On a result, **a** opens the execution history and **a** again returns to the same case. The [recorded Archil run](run.md) used 8,956 previously examined queries. The same repair passed both selected cases there, but its full results require **Hold**.

For the [optional Codex route](../README.md#ask-codex-for-one-revision), start from the same pair. On the repair preview use **o** to read the outgoing request and **Esc** to return. **c** here sends the request using your Codex quota. On the result card **c** only switches candidates. Expect different answers or no proposal. The 7/8 result belongs to the supplied file.

## Check the small baseline

From this directory with Python 3.11+ and a POSIX shell, try the baseline without any other candidate files.

```sh
work=$(mktemp -d)
python3 -IB current.py cases.json > "$work/current.json"
python3 -IB grade.py cases.json labels.json "$work/current.json" exact
python3 -IB -m unittest discover -s . -p test_search.py
```

The fixture should give 7/8 Exact. The recipe includes standalone a.py and b.py beside current.py. Each takes one uncompressed JSON input and writes one JSON object mapping every supplied case ID to its best min(10, product count) distinct product IDs in order. Use only that query's products. Keep context unchanged for a filtered pair. Labels are a separate case ID → product ID → judgment map for grading only. Separation prevents accidental exposure in inputs. Run only trusted code.

## Reproduce the historical control

With the existing local Amazon ESCI Task 1 US snapshot, run from the repository root. The converter checks both compressed file hashes and creates a new directory. Keep that directory and any outputs private and outside Git. The original snapshot stays untouched.

```sh
search=examples/compare/search
work=$(mktemp -d)
python3 -IB "$search/prepare.py" experiments/search/data "$work/full"
gzip -dc "$work/full/cases.json.gz" > "$work/cases.json"
gzip -dc "$work/full/labels.json.gz" > "$work/labels.json"
python3 -IB "$work/full/current.py" "$work/cases.json" > "$work/current.json"
python3 -IB "$work/full/a.py" "$work/cases.json" > "$work/a.json"
python3 -IB "$work/full/grade.py" "$work/cases.json" "$work/labels.json" "$work/a.json" acceptable > "$work/grade.json"
python3 -IB "$search/compare.py" "$work/full/labels.json.gz" "$work/current.json" "$work/a.json"
```

For the controller, press **f** in Compare implementations and enter the absolute path to the generated full/comparison.json. The recipe uses compressed inputs directly. The separate case-map.json maps q001 to US 80253 (lights), q002 to 91984 (machine), q006 to 30202 (case without hooks). Remaining slots take ascending numeric query IDs. Only these three positions correspond to the earlier release walkthrough.

Current uses title, brand and color with context.stats.attributes. A uses title and brand with context.stats.brand. B starts from A, using color as a tie-breaker only when a simple product-type check succeeds. Both use the matching frozen [document count, average length, document frequencies] across the corpus. Tokenize by casefolding and extracting alphanumeric runs, score sorted distinct query terms with BM25 (k1 1.2, b 0.75), sort by descending score rounded to ten decimals then ascending product ID. Never recompute statistics on the selected pair.

## Read the result

This is a previously examined benchmark of 8,956 queries and 181,701 judged query/product pairs. Each ranking uses a fixed candidate list. It measures reranking only. Exact counts first-place E under both rules. The pass count under exact requires E, while acceptable allows E or S (Substitute). One query has only S judgments and stays in both denominators. Expected shows one illustrative best ID when available. Any qualifying ID passes.

Mean nDCG@10 uses gains E 1, S 0.1, C (Complement) 0.01 and I (Irrelevant) 0, divided by log2(rank + 1), normalized against each query's ideal top ten. The grader rounds per query to 12 decimals. compare.py independently recounts full saved rankings with scaled integer gains and unrounded scores. It advises holding if any featured query misses Exact, any new E → I occurs, or Exact count or mean nDCG falls.

The local title-plus-brand control raised Exact from 5,681 to 5,688 (143 gains, 136 losses) and E or S from 7,642 to 7,643. **Hold.** There were 30 new E → I drops including q006. Mean nDCG@10 fell from 0.698633 to 0.698259. Passing two disclosed examples cannot settle a release decision.
