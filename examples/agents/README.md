# Bring a local model

[Export a numeric refund task](../experiments/exchange.md#try-the-local-calculator) to try a second producer. The [calculator](../experiments/answer.py) and [local Qwen example](qwen.py) use the same assignment format and the same grader. They run outside SideWork. Each import consumes one assignment, so export again with a new confirmation ID before comparing producers.

## What you need

This optional example takes the June numeric task from `sidework-experiment.yaml.example`. It expects one date and the two variants `documents` and `with-note`. It checks three integer fields. Use the calculator for the other sample tasks, including citations.

Use Python 3.11 or newer, local copies of `llama-tokenize` and `llama-completion`, and a trusted Qwen2.5 Instruct GGUF already on your machine. The script does not install tools or fetch weights. Only use binaries and model files you trust. It runs them locally with the offline flag and a small environment. They still have the file permissions of your account. SideWork never takes credentials for this path.

## Run a pair

From the repository root in Bash or Zsh, follow the [exchange instructions](../experiments/exchange.md) through **export**. Set `task` to the exported path. Review the two prompts and copy the digest. Preview reads the file without opening the model.

```bash
python3 -IB examples/agents/qwen.py "$task"
```

Set `model` to the first local shard or single GGUF, and `tools` to the directory containing both programs. Replace `REVIEWED_SHA256` below with the displayed task digest. Give the result its own directory outside the exported task.

```bash
model='/absolute/path/to/qwen2.5-7b-instruct-q4_k_m.gguf'
tools='/absolute/path/to/llama.cpp/bin'
out="$(mktemp -d)/answers.json"
python3 -IB examples/agents/qwen.py "$task" --run REVIEWED_SHA256 \
  --model "$model" --bin-dir "$tools" --output "$out" &&
python3 -B runtime/sidework.py experiment preview-import "$file" "$out"
```

Check the preview before [importing](../experiments/exchange.md#try-the-local-calculator). In the app open **Projects → Run experiment**, select the saved run and press **Enter** to compare the pair. **g** offers the issued-total-only check against the saved answers. **o** returns to the original grade.

A fresh invocation can start two local generations. SideWork's **0 model calls** during import counts only the work performed by the importer. The model ran separately. The label `local-qwen` is supplied by the example. Imports cannot prove the identity of another program.

## Failure and replay

- This example makes at most one generation attempt per item, up to 64 output tokens. It uses the Qwen2.5 turn marker to choose between two batch sizes before generation. On a tested local build a turn ending at a batch boundary could yield empty text. If neither size works or tokenization fails, the example declines the item.
- A timeout or nonzero completion exit leaves the attempt uncertain. A blank or malformed answer is invalid. A wrong but well-formed number stays in the result for grading. No failed item is retried automatically.
- The output file is created exclusively with owner-only permissions. An interruption or disk fault can leave it empty or partial. Inspect what was saved before deciding to run again. Use a fresh filename for an intentional new run.
- To check the interface with no model installed, run `python3 -IB examples/agents/test_qwen.py`. These tests use simulated executables.

In a local test with Qwen2.5-7B-Instruct Q4_K_M and llama.cpp build 12774, the no-note answer was 1,298 and the with-note answer was 1,356 million dollars. The reference was 1,356. Each gave 66 for checks but the first understated EFT by 58. A second fresh export reproduced both answers. These runs used a numeric prompt with local constrained decoding. The [recorded Archil pair](../experiments/checked-pair.md) used a different task with citations. One question cannot establish a general benefit from an analyst note.

## Replay two saved Luna answers

The [saved answer contents](luna-pair.json) come from one pair of GPT-6 Luna High Responses requests. Both answers returned 1,290 by EFT, 66 by check and 1,356 issued, in USD millions. They cite the same six rows and values. One spells the column `today`, the other `Today`. The prompt asks for “the Today column”. The original strict check requires the lower-case value, so only one passes. This example demonstrates the effect of the rule on one exposed question. It provides no evidence that adding an analyst note improves the model.

To check those answers without an account, use the [export instructions](../experiments/exchange.md#use-projects) with **examples/experiments/refunds-luna.yaml**. Leave the paid controller off. In Projects open **Run experiment**, enter the path, press **x** at the preview, review it and press **Enter** to save a fresh task. Keep the original folder. In a second Bash or Zsh shell at the same checkout, replace the placeholder with that task's path.

```bash
task='PATH TO task.json'
out="$(mktemp -d)/saved-replies.json"
python3 -IB examples/agents/recorded.py "$task" "$out" && printf '%s\n' "$out"
```

In the experiment view press **i**, paste the printed reply path and press **Enter** to preview. Confirm **recorded-replay** and both replies before pressing **Enter** to import. The original grade is **1/2**. Press **Enter** to inspect the pair and look for **Today vs today**. Press **Esc** to return to the result.

- Press **g**, then **→**. Check that the preview still requires all six cells and all three amounts. Press **Enter** separately to save the grade. Both answers pass. Press **Enter** to see **6/6** twice, then **Esc** and **o** to return to the original **1/2**.
- To compare amounts alone, press **g**, then **Enter**. This also gives **2/2**, but drops the citation requirement entirely. Press **o** for the original.

The [three rules](../experiments/exchange.md#check-both-spellings-of-the-daily-column) use the same answers. The second check was added after seeing the mismatch. It accepts only `today` and `Today` for the daily column.

The helper verifies the exact question, schemas, displayed data, note, order and new per-run hashes. It creates a new answer file with the recorded values and the current local replay time. This is an imported run. It carries no original provider identity, API usage, private paths or billing information. It does not contact the provider or load a key.
