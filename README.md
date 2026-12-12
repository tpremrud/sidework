# SideWork

In Rex, use **Projects** to inspect a restored game or check two answers against the same data. Switch to **Explore** to read while work finishes.

## Try SideWork without an account

This is a private review build. Use a Mac with macOS 15 or later, [Rex](https://www.superlogical.com/rex/docs/installation), Git, [Node.js 24](https://nodejs.org/en/download) with npm and Python 3.10 or later. Open a local pane at least 34 columns by 18 rows.

Start at the root of the supplied Git checkout on `codex/sidework-dec12-review`. Use two new sibling folders, `sidework-try` and `sidework-try-data`. The clone reads local commits only. Check that the two commit IDs match.

```sh
git branch --show-current
git rev-parse HEAD
git clone --no-hardlinks --single-branch --branch codex/sidework-dec12-review . ../sidework-try
cd ../sidework-try
git rev-parse HEAD
```

Install the desktop dependencies and create a private library outside the checkout. Keep this library to reopen results.

```sh
npm ci --prefix desktop
mkdir -m 700 ../sidework-try-data
```

### Start SideWork

From `sidework-try`, run this command to open or return to your library.

```sh
env -u ARCHIL_API_KEY -u ARCHIL_REGION -u ARCHIL_DISK_ID \
  -u SIDEWORK_ARCHIL_DISK_ID -u SIDEWORK_ARCHIL_KEY_FILE \
  SIDEWORK_DATA_DIR="$PWD/../sidework-try-data" npm --prefix desktop start
```

### Three things to try offline

Use **↑↓** to select, **Esc** to go back and **q** to quit outside a text field.

| Try | Press | Look for |
| --- | --- | --- |
| 1. Check a restored game | **Snake · Score 1 restored → Enter**. Press **End** at 34×18. Both fit at 95×28. | December 9 shows the same sandbox restarting. On December 12 a **new sandbox** recovered the paused board and saved move 3. |
| 2. Preview an experiment | **Esc** to Projects. Select **Run experiment → Enter**. Press **e** on **Choose YAML**. | **Local · Recorded answers**, two jobs, **$0.00**, zero model calls. **Esc** cancels. **Enter** grades locally. |
| 3. Read Earthrise | **Tab** to Explore. Open **Apollo 8’s Iconic Earthrise** with **Enter**. Scroll and press **Tab** twice. | The summary and NASA text open inside the reader. You return to the same passage. **Home** returns to the top. |

**Check the evidence.** From the Snake result press lowercase **l**, then **End** for both sandbox fingerprints and the save hashes before launch and after move 3. **Home** returns to the top. Arrows also scroll. **Esc** returns from history to the Snake result. **Enter** then compares two Treasury answers. Press **Enter** again to [check the daily rows](desktop/receipts/README.md) on this Mac. Look for **$711.354B** and **Exact match**.

**Recorded replacement vs. Resume.** Run `node snake/verify-recovery.mjs` offline to check all three recordings. **Resume** can reuse the original sandbox. Reproducing a replacement requires a [separate disposable trial](snake/recovery/README.md#live-use-and-ordinary-restart). The operator confirmed the first sandbox had stopped and was gone, then verified the same save in a different sandbox and a fresh browser before input.

### Which experiment runs?

For a file in [examples/experiments/](examples/experiments/README.md), press **Enter** on **Choose YAML**, paste its absolute path and press **Enter** to preview. **d** shows details. **Esc** returns or cancels.

| File | What the preview permits |
| --- | --- |
| [Local template](examples/experiments/sidework-experiment.yaml.example) · **e** | **Enter Run locally** grades saved refund answers without uploads. **2 of 2 graded · 0 matched** means both missed. **Enter** compares them. **s** shows the source. Keep your library and the `results/` folder beside the YAML. |
| [Archil](examples/experiments/refunds-archil.yaml) | **Needs reservation** blocks two paid Qwen jobs. The **$1.20** cap includes setup, jobs and checks. With a separately approved, staged reservation and configured job runner, **Enter** opens live review. **y** there authorizes uploads and the paid run. **Esc** cancels. |
| [Luna High](examples/experiments/refunds-luna.yaml) | **OpenAI · Preview only** shows two proposed requests and an estimate. No run action, model calls or uploads. |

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
