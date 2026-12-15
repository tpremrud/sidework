# SideWork

**What else did your agent’s fix change?** SideWork runs beside your coding agent in [Rex](https://www.superlogical.com/rex/docs/installation). Compare implementations on the same cases, pin a result worth keeping and send one failure to Codex. Review the proposed diff, then check both examples and the full suite before you ship.

In one Archil run, Codex fixed a search for an empty crochet hook case. The same change put a Dell laptop first for a Windows software search. [See why we held the fix](#what-happened-on-archil).

## Try SideWork without an account

Use macOS 15+, Git, Node.js 24 with npm, and Python 3.11+. Open a terminal or Rex pane at least 34 columns by 18 rows. The local example runs offline after installation, without an API key or a coding agent.

### Set up the checkout

Start in a folder with room for two new directories. If you already cloned the repository, start at `npm ci` from its root.

```sh
git clone --branch main https://github.com/tpremrud/sidework.git sidework-try
cd sidework-try
npm ci --prefix desktop --ignore-scripts --no-audit --no-fund
mkdir -m 700 ../sidework-try-data
```

The desktop install includes React and Ink. Run it once per checkout. Skip `mkdir` if your private library already exists.

### Start SideWork

Run this from the repository root each time you open the same library.

```sh
env -u ARCHIL_API_KEY -u ARCHIL_REGION -u ARCHIL_DISK_ID \
  -u SIDEWORK_ARCHIL_DISK_ID -u SIDEWORK_ARCHIL_KEY_FILE \
  SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" npm --prefix desktop start
```

1. In **Projects**, open **Compare implementations** and press **1** for Search. Check for **Local**, **8 cases** and **0 calls**. Press **d** to compare code, **Esc** to return and **Enter** to run. Only run [Python scripts](examples/compare/search/README.md) you trust. They run with your OS permissions.
2. **Keep brand** scores **6/8**. Press **↓** to select the sewing machine and **p** to pin it. Press **n** to find the shopper who asked for a case without hooks and got a hook set.
3. Press **t** to review **FIX** and **KEEP**. **Enter** saves the request locally. On this preview, **c** would send code and both labeled examples to [signed-in Codex](examples/compare/README.md#ask-codex-for-one-revision) and use quota.
4. To stay offline, press **v** and paste the absolute path to [examples/compare/search/repaired.py](examples/compare/search/repaired.py). Press **Enter** to inspect the diff and **Enter** again to run it. Both examples pass, but the revision ties Current at **7/8**. Press **n** to see the remaining loss.

These eight queries are invented. Try [your own comparison](examples/compare/README.md#use-your-project) or [a CI file selector](examples/compare/ci/README.md) next.

## What happened on Archil

We tested a different repair on **8,956 previously examined Amazon ESCI US queries**.

1. **Compare.** Three disposable Archil workers read one set of cases on Archil Disk and ran Current, A and B without access to the label mount. A separate grader checked their saved outputs.
2. **Repair.** We approved sending A and the two labeled examples to Codex. SideWork collected the reply automatically. We reviewed the diff and separately approved running it on the same Disk.
3. **Verify.** One worker ran the pair. The Mac checked both answers. Only revised A reran across all queries. A fresh grader reused Current and B. The SHA-256 of the returned code matched the staged and executed revision in our records (`35dbf8639b2b` prefix).

The five-word phrase bonus helped the empty case and the laptop. The software DVD listing said “Window” instead of “Windows”.

**HOLD.** Against Current, exact first results rose from 5,681 to 5,722 (210 gains, 169 losses, **+41** overall). Of those losses, **36** went from Exact to Irrelevant by the benchmark labels. Our rule allowed zero. SideWork flags the change for human review.

For [Archil account setup](WALKTHROUGH.md#connect-to-archil), run `npm ci --prefix apps` to install the pinned CLI. Cloud comparisons also require [operator setup](examples/compare/archil.md), an awake Mac, a budget and approval to upload code and data.

## More to try

- [Read saved articles in Explore](WALKTHROUGH.md#read-five-prepared-summaries-while-a-comparison-runs) and return to the same comparison.
- [Review historical search changes](WALKTHROUGH.md#inspect-the-original-search-change) or [check your own rankings](WALKTHROUGH.md#check-your-own-search-change).
- [Run a YAML experiment](WALKTHROUGH.md#try-a-separate-experiment) or [bring your own agent](examples/experiments/exchange.md).
- [Full walkthroughs](WALKTHROUGH.md) include setup, offline replays, Snake recovery and cleanup.
