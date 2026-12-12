# Run an evaluation from YAML

Two saved answers disagree about how much Treasury issued in refunds on June 12, 2024. Check both against the statement on your Mac. This example costs $0 and works offline once the desktop dependencies are installed.

From the repository root, install the desktop dependencies with `npm ci --prefix desktop` and start SideWork with `node desktop/main.mjs`. Use Node 22 or later and Python 3.10 or later. The Projects menu needs the matching desktop navigation changes. On the experiment branch alone, use the [controller commands](#use-the-controller-directly).

1. Keep [sidework-experiment.yaml.example](sidework-experiment.yaml.example) beside [refunds.jsonl](refunds.jsonl). Leave the filename as it is. A writable folder with spaces in its name works.
2. In **Projects → Run experiment**, press **Enter** on **Choose YAML**, paste the file path and press **Enter** for a preview. Press **e** on Choose YAML to open the bundled example directly.
3. Look for **Local · Recorded answers**, **2 jobs**, **0 model calls** and **$0.00**. Press **d** to see the exact input files and destination. **Esc** goes back. Cancel the preview with **Esc** to leave the folder untouched.
4. At the preview, press **Enter** on **Run locally**. You can switch to Explore with **Tab** or quit with **q**. Keep the Mac awake. A separate process runs this check and writes a receipt under `results/<run ID>/`.
5. Look for **2 of 2 graded · 0 matched**. Both jobs finished. Both submitted answers missed. **Enter** compares the pair, **s** shows the source and **a** shows each attempt. **Esc** returns to the same pair. Open **d** on the result for the run ID, local times and file hashes.
6. Reopen SideWork with the same data library. Choose **Run experiment**, move down to the saved run and press **Enter**. This checks the receipt and outputs again. **r** opens a new preview of the current files. Only a fresh confirmation creates another run.

## Check the arithmetic

In the [Daily Treasury Statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20240612.pdf), use the Today column. The two electronic transfer amounts in Table II on page 1 reappear in Table V on page 3. Count them once. Add the two checks in Table V.

| USD millions | Recalculated | Documents | With the analyst note |
| --- | ---: | ---: | ---: |
| Electronic transfers | 224 + 1,066 = 1,290 | 32,062 | 3,206 |
| Checks | 29 + 37 = 66 | 54,253 | 54 |
| Issued | **1,356** | 82,265 | 3,260 |

The inputs are [saved submissions from an earlier development run](https://github.com/tpremrud/sidework/blob/f1b6e00619327d9a7f6a36ea2777e1895652da14/experiments/treasury-development/case.md). This local grade checks all three submitted integers. It makes no claim about the quality of the explanations, the citations or when checks cleared.

## Try another task

Open [customs.yml](customs.yml) beside [customs.jsonl](customs.jsonl) to compare daily and month-to-date gross deposits on two dates. All four saved answers match those fields. Gross deposits include some excise taxes. Those rows cannot establish net tariff revenue. [words.yaml](words.yaml) and [words.jsonl](words.jsonl) are a separate synthetic control with one match and one miss.

## Use the controller directly

From the repository root, use Node 22 or later, Python 3.10 or later and the dependencies from `npm ci --prefix desktop`. During standalone development this CLI also works before the Projects navigation change is installed.

```sh
file=examples/experiments/sidework-experiment.yaml.example
python3 -B runtime/sidework.py experiment preview "$file"
```

Review the files, job count, cost and digest. To confirm this local definition, replace `DIGEST` with the displayed digest and retain the same key for any repeated delivery.

```sh
key=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
python3 -B runtime/sidework.py experiment confirm "$file" --digest DIGEST --key "$key"
python3 -B runtime/sidework.py experiment list
python3 -B runtime/sidework.py experiment show RUN_ID
```

The controller uses the existing SideWork library. Keep `SIDEWORK_DATA_DIR` unchanged between sessions if you set it. The folder alongside the YAML holds the immutable job outputs and receipt. Keep both locations available. A missing or modified receipt removes the verdict. To recover, restore the original bytes before reopening. A digest checks consistency. Anyone who controls the whole library can replace both the stored hashes and the files.

## Make your own offline case

Copy the pair into a new folder. Choose a short name, two distinct variant IDs and a local JSONL file. Supply one line per case and make the `saved_answers` keys match those IDs. Adjust the case count and maximum jobs together. The local runner accepts up to ten cases, two variants per case and at most four concurrent jobs. Relative paths stay inside the definition folder. YAML cannot install a runner, execute a script or initiate sign-in. Editing the dataset marks the result as custom data.

To check a known success, change all three submitted fields for one answer to the recalculated values. Changing only the issued total leaves the grade at zero. If the definition changes after preview, press **r** to refresh and review the new settings before confirming. If the reply to a submission is missing, check saved runs before considering another launch.

## Review a completed cloud comparison

[Inspect the two misses and replay the grading rules offline](checked-pair.md). Both workers finished on Archil while the reader was open. The worker with an analyst note cited every required cell and still made an addition error.

## Preview a model comparison

Keep the entire example folder together. Both model definitions read the checked-in [development catalog](treasury/development.json), one statement and an analyst note. For a portable copy, move those inputs to a fresh directory and leave old results in place. Moving a definition changes its preview digest.

| File | What runs | How to use it |
| --- | --- | --- |
| [refunds-archil.yaml](refunds-archil.yaml) | Qwen 2.5 7B on two Archil workers | Preview locally. A [separate reservation and staging step](archil.md) unlocks the live confirmation. |
| [refunds-luna.yaml](refunds-luna.yaml) | Local preview of two OpenAI Responses requests | Inspect the controller request hashes and independent OpenAI limit. Sending is disabled. |

The Qwen pair checks both the three amounts and six distinct Today citations. Wrong amounts and unsupported evidence are separate misses. A broken or missing output can leave coverage incomplete. Press **Enter** on a result to see what each worker got right. Press **a** for the attempt history and **s** for the source cells. Use **↑** and **↓** to scroll.

The [Luna request builder](../../runtime/experiment_responses.py) selects `gpt-6-luna`, high reasoning effort and `store: false`. It caps each request at 8,192 output tokens and hashes the request locally. It has no network transport or credential lookup. The example reserves no money. Its hypothetical $0.10 limit is independent of Archil. A future hosted run needs its own approval, access and price check. See the [model reference](https://developers.openai.com/api/docs/models/gpt-6-luna).
