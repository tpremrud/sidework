# Run an evaluation from YAML

Two saved answers disagree about how much Treasury issued in refunds on June 12, 2024. Check both against the statement on your Mac. This example costs $0 and works offline once the desktop dependencies are installed.

Use [the root setup](../../README.md#try-sidework-without-an-account) to install the desktop dependencies and create the private library. We recommend Node 24 and Python 3.11 or later. From the root of `sidework-try`, set the library in **every Bash or Zsh session** before starting SideWork or using the CLI. From Fish, start `bash` first.

```bash
export SIDEWORK_DATA_DIR="$PWD/../sidework-try-data"
```

Use the [launch command](../../README.md#start-sidework) in that folder. A setting scoped to `npm` alone does not carry over to a separate CLI.

1. Keep [sidework-experiment.yaml.example](sidework-experiment.yaml.example) beside [refunds.jsonl](refunds.jsonl). Leave the filename as it is. A writable folder with spaces in its name works.
2. In **Projects → Run experiment**, press **Enter** on **Choose YAML**, paste the file path and press **Enter** for a preview. Press **e** on Choose YAML to open the bundled example directly.
3. Look for **Local · Numeric replay**, **2 jobs**, **0 model calls** and **$0.00**. Press **d** to see the exact input files and destination. **Esc** goes back. Cancel the preview with **Esc** to leave the folder untouched.
4. At the preview, press **Enter** on **Run locally**. You can switch to Explore with **Tab** or quit with **q**. Keep the Mac awake. A separate process runs this check and writes a receipt under `results/<run ID>/`.
5. Look for **2 of 2 graded · 0 matched**. Both jobs finished. Both submitted answers missed. **Enter** compares the pair, **s** shows the source and **a** shows each attempt. **Esc** returns to the same pair. Open **d** on the result for the run ID, local times and file hashes.
6. Reopen SideWork with the same data library. Choose **Run experiment**, move down to the saved run and press **Enter**. This checks the receipt and outputs again. **r** opens a new preview of the current files. Only a fresh confirmation creates another run.

## Check the arithmetic

In the [Daily Treasury Statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20240612.pdf), use the Today column. The two electronic transfer amounts in Table II on page 1 reappear in Table V on page 3. Count them once. Add the two checks in Table V.

| USD millions | Recalculated | Documents | With the analyst note |
| --- | ---: | ---: | ---: |
| Electronic transfers | 224 + 1,066 = 1,290 | 1,330 | 1,300 |
| Checks | 29 + 37 = 66 | 66 | 66 |
| Issued | **1,356** | 1,396 | 1,366 |

These are the three numbers each worker submitted in [the saved Archil comparison](checked-pair.md). The local replay checks the amounts only. It does not score citations or rerun either worker. For the earlier 82,265 and 3,260 submissions, open [the earlier YAML](earlier/sidework-experiment.yaml.example) with its own adjacent dataset.

## Bring your own agent

Press **x** on the preview to [export a task](exchange.md), then **i** to review an agent’s answers. Press **g** on a completed result to try a different grading rule with no new model calls. The example calculator needs only Python. The task omits the recorded answers. An imported result is labeled user-supplied.

For a separate example with saved citations, [replay two Luna answers offline](../agents/README.md#replay-two-saved-luna-answers). Both cite the same six values. The original check rejected a capital letter in the column name. [Compare both spellings](exchange.md#check-both-spellings-of-the-daily-column) while keeping the original grade.

## Try another task

Open [customs.yml](customs.yml) beside [customs.jsonl](customs.jsonl) to compare daily and month-to-date gross deposits on two dates. All four saved answers match those fields. Gross deposits include some excise taxes. Those rows cannot establish net tariff revenue. [words.yaml](words.yaml) and [words.jsonl](words.jsonl) are a separate synthetic control with one match and one miss.

## Use the controller directly

Use the same **Bash or Zsh** session for the commands below. From Fish, start `bash` first.

From the root of `sidework-try`, use the same private library as Projects.

```bash
export SIDEWORK_DATA_DIR="$PWD/../sidework-try-data"
file=examples/experiments/sidework-experiment.yaml.example
python3 -B runtime/sidework.py experiment preview "$file"
```

Review the files, job count, cost and digest. To confirm this local definition, replace `DIGEST` with the displayed digest and retain the same key for any repeated delivery.

```bash
key=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
python3 -B runtime/sidework.py experiment confirm "$file" --digest DIGEST --key "$key"
python3 -B runtime/sidework.py experiment list
python3 -B runtime/sidework.py experiment show RUN_ID
```

The controller uses the existing SideWork library. Use the same `SIDEWORK_DATA_DIR` when reopening. Compare the full ID under **d Details** with the ID from `experiment show`. The folder alongside the YAML holds the immutable job outputs and receipt. Keep both locations available. A missing or modified receipt removes the verdict. To recover, restore the original bytes before reopening. A digest checks consistency. Anyone who controls the whole library can replace both the stored hashes and the files.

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
| [refunds-luna.yaml](refunds-luna.yaml) | Inspect the two Responses requests or simulate both locally | Follow the [two-shell guide](responses.md). Paid use requires a separate foreground controller and fresh approval. |

The Qwen pair checks both the three amounts and six distinct Today citations. Wrong amounts and unsupported evidence are separate misses. A broken or missing output can leave coverage incomplete. Press **Enter** on a result to see what each worker got right. Press **a** for the attempt history and **s** for the source cells. Use **↑** and **↓** to scroll.

Both definitions also accept [offline answers from an agent](exchange.md). Use **g** to check a different grading rule on saved work, even after removing a provider credential. The [Responses guide](responses.md) covers the exact prompts, the keyless simulation, failure recovery and optional paid authorization. The paid route is limited to the reviewed pair and has its own $0.10 cap. No OpenAI key belongs in Rex or the evaluation file.
