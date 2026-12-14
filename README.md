# SideWork

SideWork is an experimentation sidecar for coding agents in Rex. Keep your agent working in one pane while you compare implementations in another. Pin a result the fix must protect, then check the returned code against both examples and the full suite.

## What caught us by surprise

A signed-in Codex repair fixed a search for a crochet hook case without hooks and kept a sewing machine at number one. The same phrase bonus pushed a Dell laptop above a software DVD for “Windows 7 Professional 64 bit”. The DVD listing spelled it “Window”.

**SideWork recommended HOLD.** Across 8,956 previously examined Amazon ESCI US queries, Exact first results rose from 5,681 to 5,722 against the current release. We gained 210 and lost 169 for **+41** overall. The losses included **36** Exact-to-Irrelevant changes. Our rule allowed zero. Of those 36, 28 were already present in A and eight were new. This rule flags cases for human review. It does not deploy code.

### How we checked the repair on Archil

1. We staged one set of cases on Archil Disk. Three disposable workers ranked the same products with Current, A and B. They had no label mount. A fourth worker checked the saved outputs against the labels.
2. We chose the crochet failure and pinned the sewing machine. After approval, SideWork sent A’s source and those two labeled cases to the signed-in Codex CLI. SideWork collected the returned file automatically. We reviewed the diff and separately approved execution on the same Disk.
3. One worker ran the two examples. The Mac checked both answers. A sixth worker ran revised A across all queries. A fresh grader reused the saved Current and B results. The SHA-256 of the returned source, staged file and executed revision matched in our records (`35dbf8639b2b` prefix).

This is a recorded experiment. The [Archil operator guide](examples/compare/archil.md) covers grants, costs, an awake controller and cleanup. The [earlier +57 run](examples/compare/search/run.md) used a different patch passed to a coding chat by hand.

## Try SideWork without an account

[Set up the checkout](#set-up-the-checkout) once, then [start SideWork](#start-sidework). In **Projects**, select **Compare implementations** and press **Enter**.

### Which search fix would you keep?

Choose **1** to [run eight invented queries locally](examples/compare/search/README.md#try-a-repair-in-rex). Review the code and plan, then press **Enter**. On **Keep brand**, press **↓** to find the sewing machine and **p** to protect it. Press **n**. The shopper wants a case without hooks. The new result includes hooks.

- **FIX** and **KEEP** show what to change and what to protect. **t** previews both. **Enter** on that preview saves a local request. Try the [supplied repair](examples/compare/search/repaired.py) with **v**.
- **a** on a result shows what ran and what was reused. **i** explains the grade and any release checks. **Review** means you still need to decide. A passing pair alone cannot authorize a release.

**Optional Codex handoff** uses a separate ChatGPT sign-in and quota. [Review the scope and limitations](examples/compare/README.md#ask-codex-for-one-revision) before pressing **c**. On a result, **c** switches candidates. On the request preview, **c** sends the file and two labeled cases to Codex. If a proposal arrives, SideWork finds the diff for you. Running it requires separate confirmation.

### Can you trust a CI selector that picks the right number of files?

1. Press **2** for **CI file selection**. Check **Local**, **9 cases** and **0 calls**. Review the [example code](examples/compare/ci/README.md) before pressing **Enter** to run. The scripts compare invented filenames. They run with your OS permissions.
2. **Skip leak probes** picks five files, the right total, but misses two and adds two others. On `root`, press **p** to pin the win. Press **n** for the loss `probe1`, then **Enter** to see why it should have been included.
3. Press **t** to preview the repair request. It reveals both examples and their expected and actual results. Press **Enter** to save the JSON locally. Nothing is sent. You decide whether to share it with your agent.
4. Try the [supplied fix](examples/compare/ci/revised.py). Press **v**, paste the absolute path to `examples/compare/ci/revised.py` in this checkout and press **Enter**. Read the diff, then press **Enter** again. Both examples must pass before SideWork runs the revised selector on all nine paths. Expect **9/9** under `standard`.
5. On the revised result, press **r**, review `no-leaks` and press **Enter** to regrade the saved outputs. Now only **7/9** pass. Press **i** to see `probe1` flip from pass to fail while `root` still passes. The new policy excludes both leak probes. Which policy does your CI actually need?

Press **Esc** twice to return to **Compare implementations**. Try **1** for [eight synthetic search queries](examples/compare/search/README.md). Confirm the local plan, then press **c** to switch candidates. For your own project, press **f** from the comparison menu and paste the absolute path to a [trusted comparison.json](examples/compare/README.md). Review the plan before running.

After setup the supplied local examples work without an account, keys, network, SDK or agent. [Optional Archil runs](examples/compare/archil.md) upload code and data and require separate operator approval and a budget. The remote regrade applies to the original run only.

## Replay 100 saved search results

Would you ship a search change that puts a sewing machine ahead of a book but replaces LED strips with curtains? This walkthrough checks saved rankings without running either implementation.

[Your own data](examples/search-checks/README.md) · [Five-query walkthrough](#check-your-own-search-change) · [Original two cases](#inspect-the-original-search-change)

From `sidework-try`, load [two saved rankings for 100 selected queries](examples/release-review/README.md) into your local library. This replay costs **$0** and makes **0 model calls**.

```sh
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" \
  python3 -IB examples/release-review/replay.py
```

[Start SideWork](#start-sidework). In **Projects**, open **My search checks** below **Review search changes**. Use **↑↓** to select and **Enter** to open. Choose **Catalog replay · 7276737c** if several sets appear.

1. Start on **Pink lights**. Curtains replaced LED strips as the first result. Press **↓** to see the sewing machine. Wait for **p Pin win**, then press **p**. Once you see **Pinned #2**, press **↑** to return to the lights.
2. Press **c** for V1. Rolling back restores the lights but loses the machine. Press **c** again for V2. Both now match, yet only **49/100** first results match their target product IDs.
3. Press **a** to count approved alternatives. The same answers now match **51/100**. Press **n** to see a loss under both rules. A search for a crochet case without hooks returns a hook kit.
4. Press **Enter** on **6/100**, then **t** to preview the crochet case and the pinned sewing machine. These regression examples reveal both queries, expected and actual product IDs, and any approved alternatives. Press **End** for the hashes.
5. To save the JSON, press **Enter** separately. The file stays in `../sidework-try-data/search-checks-pairs/`. Nothing is sent. Press **Esc** twice to return to the card, with or without saving.
6. Quit with **q**, [start SideWork](#start-sidework) again and reopen the check. Look for **6/100**, **V2**, **Accepted IDs** and **Pinned #2**. Press **d**, then **Enter** to see why a four-wheel scooter counts under this rule.

These 100 queries were selected to show tradeoffs. The count tells you how often the first product matches a saved ID. It cannot establish whether your search is better overall.

If a saved reply is missing, close the review and [check the recovery instructions](examples/release-review/README.md#if-a-saved-answer-is-missing). Keep the same `SIDEWORK_DATA_DIR` line and add `--restore-missing` after `replay.py`. This can restore missing replies only when both original fingerprints are intact.

### Inspect the original search change

[Start SideWork](#start-sidework) without running the replay command, or press **Esc** until you return to **Projects**. The saved US comparison opens offline.

1. In **Projects**, open **Review search changes** just below **Run experiment**. The average score rose. Across 8,956 searches, 1,455 changed their first result.
2. Open **Loss · pink lights**. Compare the old LED strips with the new curtains. Press **Esc**, **↓**, then **Enter** to see the sewing machine replace a book.
3. Press **Esc**. Wait for **p Pin win**, then press **p** unless you already see **Pinned**. From **221 flagged**, press **r** for **Irrelevant only**. Now **155** changes qualify. The machine stays **Pinned** but sits **Outside filter**.
4. Press **i** for the December 8 search receipt. Press **d** for **Recorded Disk check**. Use **End** to see the hashes, then **Esc** twice to return to the overview. Press **q** to quit. [Start SideWork](#start-sidework) again and reopen **Review search changes**. The win stays pinned.

The narrower rule changes the review queue. The rankings stay the same.

### Verify the recorded recheck

Two Archil workers saved the results and exited. Two more workers read both snapshots through read-only Disk mounts. The last worker verified the earlier grade and applied the narrower rule with no new source uploads or model calls. The **939 bytes** cover only the returned JSON, excluding its final newline. See the [recording](experiments/review-disk/README.md) for the initial upload, readbacks and cleanup.

Run this local check from `sidework-try`. It recounts the changes and the 20 trial slots from the bundled summaries. Expect **107 losses and 114 gains** to become **80 losses and 75 gains**.

```sh
python3 -IB experiments/review-disk/verify.py --packets
```

From the search overview, press **s** to open a separate trial. The controller collected 400 replies before the Disk run. One totaled 102%, leaving 199 of 200 complete pairs. A tiebreak picked eight cases with zero predicted risk, including one loss. The trial verdict remains **withheld**. Press **Esc** to return to the search overview.

### Check an external answer

Press **t** on the search overview to inspect the two cases. **Enter** saves them locally without starting an agent. To try a saved reply without sharing anything, press **e**, then **Esc** to return.

1. Give your agent only a copy of `TASK.md` from `../sidework-try-data/search-review/agent-v2/`. A hosted agent may send the text to its provider and incur charges.
2. Keep the original files in place. Save the returned JSON beside them as `reply.json`. On the task screen, press **g** to check it. Look for **Imported reply**. SideWork checks the answer locally and cannot verify who wrote the file.

An external agent received only `TASK.md` in one handoff. SideWork imported its reply and showed **2 of 2 exact**. Simply alternating positions gives the same score on this [two-case task](experiments/search/review/README.md#prepare-a-small-offline-follow-up).

If you see **1 Prior task**, press **1** for the earlier task and **2** to return to v2.

### Check your own search change

Start with [five sample queries](examples/search-checks/golden.jsonl). From `sidework-try`, save them in the same local library as Projects.

```sh
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" \
  python3 -IB runtime/search_checks.py import examples/search-checks/golden.jsonl --name "Catalog sample"
```

[Start SideWork](#start-sidework). In **Projects → My search checks**, choose **Catalog sample** if several sets appear. The first result matched the target product ID on **3 of 5** queries before the change and **2 of 5** after. Press **w** to find the steel kettle. When **p Pin win** appears, press **p** to keep that gain in view. Press **↑** to return to the blue desk lamp.

In a second terminal at `sidework-try`, try the [two local rankers](examples/search-checks/README.md#try-a-local-search-process). In the Bash example, replace the library line with `export SIDEWORK_DATA_DIR="$PWD/../sidework-try-data"`. Back in **Catalog sample**, press **r**, then **c** for each candidate. Both restore the lamp and lose the kettle match. The second also misses the oak chair and returns no result for the thermos.

For your own comparison, change the filename and name in the import command. Use one JSON object per query with a unique `id`, the `query`, the target product ID in `expected` and the top product IDs in `before` and `after`. If multiple products are acceptable, [list the alternatives](examples/search-checks/README.md#compare-with-approved-alternatives) before import. An exported task includes query IDs and text. Keep private queries local.

### Try a separate experiment

Press **Esc** until the **Projects** list appears and open **Run experiment**. On **Choose YAML**, press **e**. Check for **Local · Numeric replay**, **$0.00**, **0 model calls**, and **No uploads**.

- **Enter** grades the [two saved answers](examples/experiments/checked-pair.md) from December 12 against the June 12, 2024 statement. Both **1,396** and **1,366** miss **1,356** million dollars. At **2 of 2 graded · 0 matched**, press **Enter**, then **s**. Count each transfer once to get **224 + 1,066 + 29 + 37 = 1,356**.
- **x** at the preview lets you review and export `task.json`. The [Python calculator](examples/experiments/exchange.md#use-projects) returns **1,356** for both inputs. Save the reply in a separate folder. Press **i** to review it before grading. On the result, press **g** to review a second rule, **Enter** to save it and **o** to return to the original grade.
- **Optional local model.** Export a fresh task to [try Qwen2.5](examples/agents/README.md) with your own model and llama.cpp tools. The model runs separately. **0 model calls** covers only SideWork’s grading step.
- **Saved Luna answers.** [Replay the pair offline](examples/agents/README.md#replay-two-saved-luna-answers) with a fresh `refunds-luna.yaml` export. Both replies cite the same six rows and values. The original grader accepts `today` and rejects `Today`, so it reports **1/2**. Press **g**, then **→**, then **Enter** for [Daily cells](examples/experiments/exchange.md#check-both-spellings-of-the-daily-column). You should see **2/2**. Both answers pass all six citation checks. Press **o** to return to the original grade. **g** then **Enter** checks numbers alone and skips citations.

### Reopen the same result

Leave `sidework-try-data` in place. Keep the output folder beside the YAML. The bundled experiment writes to `examples/experiments/results/`. In **Run experiment**, move down from **Choose YAML** to the saved run. Match its six characters to the result you want. **Enter** rechecks the receipt and outputs for **$0**. If you see **Evidence unavailable**, restore the original receipt and outputs before reopening.

## Set up the checkout

On macOS 15 or later, use a local terminal or [Rex](https://www.superlogical.com/rex/docs/installation) pane at least 34 columns by 18 rows. Use Git, [Node.js 24](https://nodejs.org/en/download) with npm, and Python 3.11 or later for this walkthrough. Check which versions the pane uses.

```sh
node --version
npm --version
python3 --version
```

If `python3` is older, select Python 3.11 or later in your shell first. The desktop also accepts `SIDEWORK_PYTHON` as the full path to an interpreter. That setting leaves the shell’s `python3` unchanged.

From a directory with room for two new sibling folders, `sidework-try` and `sidework-try-data`, clone the repository. During draft review, add `--branch codex/sidework-submission` immediately after `git clone` to select this version. The default command is for the released main branch.

```sh
git clone https://github.com/tpremrud/sidework.git sidework-try
cd sidework-try
git rev-parse HEAD
```

If you already have the intended revision checked out, you can use `git clone --no-hardlinks --single-branch . ../sidework-try` from its root instead. Run `cd ../sidework-try` and check that the commit matches the source checkout.

Install the desktop dependencies. npm may contact the registry. With all packages cached, add `--offline` to the npm command. Create a private library outside the checkout.

```sh
npm ci --prefix desktop --ignore-scripts --no-audit --no-fund
mkdir -m 700 ../sidework-try-data
```

### Start SideWork

From `sidework-try`, run this command to open or return to your library. The offline walkthrough needs no sign-in.

```sh
env -u ARCHIL_API_KEY -u ARCHIL_REGION -u ARCHIL_DISK_ID \
  -u SIDEWORK_ARCHIL_DISK_ID -u SIDEWORK_ARCHIL_KEY_FILE \
  SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" npm --prefix desktop start
```

In **Projects**, open **Compare implementations** and [start with search](#which-search-fix-would-you-keep) or [try CI](#can-you-trust-a-ci-selector-that-picks-the-right-number-of-files). To [replay 100 saved search results](#replay-100-saved-search-results), load the sample before launching.

### Read five prepared summaries while a comparison runs

From `sidework-try`, use the same local library as the desktop. The following optional import saves five links as unread on a fresh profile. Importing existing links saves them again and restores dismissed entries.

```sh
node -e "for (const item of require('./desktop/articles/summaries.json')) console.log(item.url)" | env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" python3 -B s3jobs/feed.py import
```

Press **Tab** for Explore and **x** once from Inbox for Saved. Select a story and press **Enter**. **Tab** returns to Projects. Press **Tab** again to resume reading. **o** opens the publisher in your browser.

These five SideWork summaries were prepared in advance from public pages fetched through Exa. They work offline. No scheduler or live model call is needed.

- [One rule, 27 minutes down](https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/) · Cloudflare
- [43 seconds, a day to fix](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/) · GitHub
- [When should agents stop?](https://www.anthropic.com/engineering/building-effective-agents) · Anthropic
- [Ship this search change?](https://www.google.com/search/howsearchworks/how-search-works/rigorous-testing/) · Google Search
- [Patching Voyager 1](https://www.jpl.nasa.gov/news/nasas-voyager-1-resumes-sending-engineering-updates-to-earth/) · NASA JPL

### Read an article or check a restored game

- Press **Tab** for **Explore**. Open **Apollo 8’s Iconic Earthrise** with **Enter**. Scroll and press **Tab** twice. You return to the same passage. **Home** returns to the top.
- Press **Tab** in the reader to return to **Projects**. Press **Esc** until you reach the project list. Select **Snake · Score 1 restored** and press **Enter**. December 9 shows the same sandbox restarting. Press **End** at 34×18 to see December 12. A new sandbox recovered the paused board and saved move 3. Both records fit at 95×28.

**Check the evidence.** From the Snake result press lowercase **l**, then **End** for both sandbox fingerprints and the save hashes before launch and after move 3. **Home** returns to the top. Arrows also scroll. **Esc** returns from history to the Snake result. **Enter** then compares two Treasury answers. Press **Enter** again to [check the daily rows](desktop/receipts/README.md) on this Mac. Look for **$711.354B** and **Exact match**.

**Check the recorded replacement.** Run `node snake/verify-recovery.mjs` offline to check all three recordings. **Resume** can reuse the original sandbox. Reproducing a replacement requires a [separate disposable trial](snake/recovery/README.md#live-use-and-ordinary-restart). The operator confirmed the first sandbox had stopped and was gone, then verified the same save in a different sandbox and a fresh browser before input.

### Use the same library in another shell

The launch command sets the library for the app alone. Before you run [controller commands](examples/experiments/README.md#use-the-controller-directly), start in the same `sidework-try` folder. In every shell, run the block for that shell.

**Bash or zsh**

```bash
export SIDEWORK_DATA_DIR="$PWD/../sidework-try-data"
```

**fish**

```fish
set -gx SIDEWORK_DATA_DIR "$PWD/../sidework-try-data"
```

After your first local run, list the saved results.

```sh
python3 -B runtime/sidework.py experiment list
```

On the experiment result in **Projects**, press **d** and scroll with **↓** until you see the full **Run ID**. At 34×18, read both lines as one ID. Match it to `id` in the list. If the ID is missing, check the library and checkout before you run anything again. Keep the same YAML path when you export and import a task. Look for **Imported** in the result name to distinguish a returned answer from a replay.

### Which experiment runs?

For a file in [examples/experiments/](examples/experiments/README.md), press **Enter** on **Choose YAML**, paste its absolute path and press **Enter** to preview. **d** shows details. **Esc** returns or cancels.

| File | What the preview permits |
| --- | --- |
| [Local template](examples/experiments/sidework-experiment.yaml.example) · **e** | **Enter Run locally** checks the saved refund amounts for **$0.00**. Keep the YAML and `refunds.jsonl` together. The [earlier pair](examples/experiments/earlier/sidework-experiment.yaml.example) has its own folder. |
| [Archil](examples/experiments/refunds-archil.yaml) | **Needs reservation** blocks two paid Qwen jobs. The **$1.20** cap includes setup, jobs, and checks. [Staging](examples/experiments/archil.md#for-the-operator) can cost money even if you cancel later. With an approved reservation and configured runner, **Enter** opens live review. **y** there authorizes uploads and the paid run. **Esc** cancels. |
| [Luna High](examples/experiments/refunds-luna.yaml) | At **OpenAI · Preview only**, press **d** to inspect both requests for **$0**. [Rehearse without a key](examples/experiments/responses.md) in two shells. Look for **Simulated · No API**. Paid requests require a separate one-use foreground controller and fresh approval. The preview estimates **$0.02** for the pair with a **$0.10** limit. |

## Connect to Archil

For live use, quit SideWork, run `npm ci --prefix apps` from `sidework-try`, then [start SideWork](#start-sidework) again. Select **Projects → Connect to Archil → Enter**. The first screen says **Account unchecked**. **Stay local** leaves without signing in.

**Browser approval creates a regional API key for your account or organization and makes the new profile your CLI default on this Mac.** Check the account and region before approving.

- **Use existing profile** lists saved profiles. **Enter** on a profile checks the account and lists its Disks. Your CLI default stays the same.
- **Sign in with browser** shows the consent screen. Only **b** starts sign-in. **Esc** stops waiting. If you already approved, check your profiles and console keys before retrying.
- **Use private key** shows the configured key source, region and Disk suffix. See [app setup](#play-and-resume-snake-on-your-archil-account). Never paste credentials into Projects.

The launcher preserves `ARCHIL_PROFILE`, `ARCHIL_BASE_URL`, `ARCHIL_CONSOLE_URL` and `ARCHIL_DISK_CONFIG_DIR`. If setup warns about one, review your account and endpoint before changing it.

**Check each runner separately.** Choose the Disk, press **Enter** to review the full ID and region, then **v** to read Disk metadata. A CLI profile can see a Disk while **App** or **Job** still needs setup. Look for **Visible** beside the runner you want. **1** shows app setup. **2** shows [job setup](runtime/README.md#run-a-cloud-check). A saved selection remembers the ID and region. Existing projects keep their Disk. **Compute untested** means no workload ran. Disk access alone cannot authorize a live experiment.

**Choose the right Python environment.** The regular project **Job** runner uses `archil==0.26.0`. A live [Run experiment on Archil](examples/experiments/archil.md#for-the-operator) requires Python 3.11+, `archil==0.26.1` and a separate, approved reservation. Set `SIDEWORK_PYTHON` to the matching interpreter before starting SideWork. **Visible** confirms Disk metadata access only. It does not prove the experiment is ready.

## Play and resume Snake on your Archil account

Opening a prepared app uploads its listed files, runs its command on Archil and opens a private preview on this Mac. [Check pricing](https://docs.archil.com/administration/billing) before starting. Only register an app whose image, files and command you trust.

<details>
<summary>Configure the app runner with a private regional key and get the Snake folder path</summary>

Choose a demo Disk in a [supported region](https://docs.archil.com/reference/regions) in the [Archil console](https://console.archil.com/). Copy its ID and region. Use a [regional key](https://docs.archil.com/concepts/authorization) for the same account or organization. Create one under **API Keys** if needed.

Quit SideWork. From `sidework-try`, run this once. Paste the key only at the hidden terminal prompt. The command creates an owner-only file outside the checkout and refuses to overwrite an existing file.

```sh
/bin/bash -c '
  set -C
  umask 077
  test -t 0 || exit 1
  IFS= read -rs -p "Paste the regional app key and press Return " key || exit 1
  printf "\n"
  test -n "$key" && printf "%s\n" "$key" > ../sidework-try-data/archil-key
'
```

Replace the region and Disk ID below. Copy the printed path ending in `/snake`. Use this command for each live reopen. `ARCHIL_API_KEY` would override key files, so this launch clears it.

```sh
printf "%s/snake\n" "$PWD"
test -s ../sidework-try-data/archil-key && env -u ARCHIL_API_KEY \
  -u SIDEWORK_ARCHIL_MODULES -u SNAKE_ARCHIL_MODULES \
  SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" \
  SIDEWORK_ARCHIL_KEY_FILE="$PWD/../sidework-try-data/archil-key" \
  ARCHIL_REGION="aws-us-east-1" ARCHIL_DISK_ID="dsk-your-id" \
  npm --prefix desktop start
```

Choose **Connect to Archil → Use private key → App**. Check the full Disk ID, press **v** and look for **App Visible**. If settings are missing, quit, correct the launch command and restart. Press **Esc** until you return to Projects.

</details>

1. In Projects press **a** for **Add a prepared app**, paste the printed path ending in `/snake` and press **Enter** to register it locally. Check the selected app and the **Open app** action. A separate **Enter** starts the live preview.
2. In a fresh game choose **Right** once, wait for **Score 1**, then **Up** once. At **Moves 2**, choose **Save progress** and wait for **Saved · moves 2**. Note the board.
3. Return to the open app card. Press **s** and wait for **Sandbox stopped**. Press **l** to note the last save SHA-256, then **Esc** and **q**.
4. Relaunch with the same settings. Select the registered app and press **Enter** to resume. Open its new preview address in a fresh private window. Compare the paused board and score before input. Choose **Right** once for move 3. Press **s** on the card, confirm the stop, then press **l** to compare the restore hash with the earlier save.

### If the registration changes

Registration snapshots the manifest and listed files. Register again to include edits. **Open app** requests the selected version. If you see **App changed** or **Selection unavailable**, a launch already in progress can still use the older snapshot. Stop any old preview with **s**, confirm the stop, press **Esc** and reselect the reviewed app.

<details>
<summary>Compare the registered Snake version with the recorded preview version</summary>

From `sidework-try`, compare the registered version with the preview recorded in this library. Different IDs identify a changed registration. **unconfirmed** means no ready preview version could be read. This local check cannot confirm that compute is still running.

```sh
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" node --input-type=module -e '
import {readFile, realpath} from "node:fs/promises"
import {getApp} from "./apps/registry.mjs"
const app = await getApp(await realpath("snake"))
console.log("Registered", app.version)
let state
try { state = JSON.parse(await readFile(app.dir + "/state.json", "utf8")) } catch {}
const active = state?.status === "running" && state.writer?.ready && state.writer.version
console.log("Recorded preview", /^[0-9a-f]{64}$/.test(active) ? active : "unconfirmed")
'
```

</details>

### Stop and cleanup

- **Stop first.** The preview requests a stop after five minutes. Confirm **Sandbox stopped** before quitting. For **Stop unconfirmed** or an uncertain save check, leave history and retry **s** from the original library. If still running, match the exact sandbox name in the trace and stop it in the console.
- **Keep one writer per save.** Retain the library, Disk and saves. Preserve both copies on a mismatch. If a reservation remains unresolved, leave its marker intact and have the Disk operator check for an active writer. Remove only disposable, confirmed stopped sandboxes.
- **Review access.** Restore the previous CLI default if needed. Revoke only unused demo keys and remove their private files and temporary profiles after cleanup.

[Prepared apps and recovery](apps/README.md) · [Sandbox lifecycle](https://docs.archil.com/compute/sandboxes/introduction#starting-and-stopping-sandboxes)

## Optional network actions in Explore

**o** opens the publisher in a browser. **a** in the reading list saves links locally. Where **f text via Exa** appears, **f** sends the selected URL to Exa. Unverified pages remain **Link only**. Under **t** for topics, **Enter** follows a suggestion and requests a first collection. The default collector sends the topic to Exa. An awake controller handles later checks. A configured Archil collector can spend credits. **u** pauses future checks. Use public topics and URLs. [Reading list, schedule and cloud settings](s3jobs/README.md)

## Reopen your coding conversation alongside SideWork

<details>
<summary>Link, resume or remove a private chat</summary>

Use a signed-in CLI in Rex and keep links and transcripts private. Check `codex --version` or `claude --version`. For a Codex conversation in the registered folder, close history and press **g** on the open app card. Check the title before **Enter** saves the link. **m** lets you paste a Codex chat link. Press **g** again to resume in a split. Check the resumed conversation before sending anything.

If the picker has no match, confirm the exact project folder and CLI. For manual binding, stop the app, quit and run **one** command from `sidework-try`. Replace `UUID` with the Codex thread ID or the filename stem of the local Claude Code transcript. Signed-in Claude Code resume was outside this rehearsal.

```sh
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" node desktop/session-link.mjs bind-app "$PWD/snake" 'codex UUID'
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" node desktop/session-link.mjs bind-app "$PWD/snake" 'claude UUID'
```

To clear a wrong link, quit and run the following command.

```sh
env SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" node desktop/session-link.mjs unbind-app "$PWD/snake"
```

</details>

To test missing or damaged receipts on disposable copies, run `python3 -B desktop/test/first-minute.py` from the checkout root. For background checks and recovery, see the [project handoff guide](runtime/README.md).
