# Review a pair of Responses requests

The bundled June 12 example works offline. You can inspect the exact request bodies, rehearse the entire flow with two synthetic replies or [bring your own agent](exchange.md). None of those paths needs provider access. Only the separate foreground controller described at the end can send requests.

## Two shells, one library

Follow the [root setup](../../README.md#try-sidework-without-an-account) to install desktop dependencies and create the private library. We recommend Node 24 and Python 3.11+. Use **Bash or Zsh**. From Fish, start `bash` first. Open two shells at the root of the same `sidework-try` checkout. Run this block in **both shells**. A variable scoped to a previous npm command will be missing in a new shell.

```bash
export SIDEWORK_DATA_DIR="$PWD/../sidework-try-data"
file="$PWD/examples/experiments/refunds-luna.yaml"
experiment() {
  env -i PATH="$PATH" HOME="$HOME" SIDEWORK_DATA_DIR="$SIDEWORK_DATA_DIR" \
    python3 -B runtime/sidework.py experiment "$@"
}
experiment preview "$file"
```

Use a trusted checkout and a library private to the same user. Keep the file, `treasury` directory and libraries in place. The YAML can name the reviewed task and local results folder. It cannot specify a key, destination or program.

## Inspect without sending

In shell one, replace `PLAN_DIGEST` with the preview's full `digest`. The following command prepares data only. It creates no run.

```bash
experiment requests "$file" --digest PLAN_DIGEST
```

Read both `json.input` values, the required answer schema and the two `body_sha256` values. The first prompt contains public statement rows. The second adds the analyst note. Each asks for three amounts under `numbers` and a list of `evidence` cells with `row`, `column` and `value`. The local grader checks the amounts separately from the six distinct Today cells. An unsupported layout stays ungraded. A valid wrong amount is a miss.

To use the application, print the full filename and start SideWork in shell one. Copy just the filename into **Projects → Run experiment → Choose YAML**. Press **Enter**. Look for **OpenAI · Preview only**, **0 model calls** and **$0.10**. Press **d** to inspect both prompts and the price source. **Esc** returns to the preview.

```bash
printf '%s\n' "$file"
env -i PATH="$PATH" HOME="$HOME" TERM="$TERM" SIDEWORK_DATA_DIR="$SIDEWORK_DATA_DIR" \
  npm --prefix desktop start
```

## Rehearse without a key

In shell two, replace `PLAN_DIGEST` with the same preview digest. Run this **test fixture** in the foreground. Leave it open while reviewing. A changed path or controller can change the digest. If the digests differ, stop and compare the two checkouts, libraries and inputs.

```bash
env -i PATH="$PATH" HOME="$HOME" SIDEWORK_DATA_DIR="$SIDEWORK_DATA_DIR" \
  python3 -IB runtime/test_experiment_provider.py "$file" --digest PLAN_DIGEST --wait-seconds 120
```

1. In shell one press **r**. Require **Simulated · No API**. Press **Enter** to review, then **Esc** to disarm. Shell two exits with zero intercepted requests. No run is created.
2. Repeat the shell two command. In shell one press **r**, **Enter**, then a fresh **y** on **Simulate this pair?**. The simulation uses the same reservation and save steps as the foreground adapter. It passes each body to a local function. It makes zero API calls and costs $0.
3. Expect **2 of 2 graded · 0 matched**. Press **Enter**. The first synthetic answer reports 1,356 and repeats a citation. The second cites the right cells and reports 1,357. Press **a** for simulated usage or **s** for source cells.
4. Return to the grid. Press **g** and inspect the numbers-only rule. **Enter** saves a linked result with one match. **o** restores the original two misses. Quit and reopen with the same library. The result's **d** view and shell two's JSON report must have the same full run ID.

For an entirely scripted offline rehearsal, run the following in a clean shell at the checkout root. The terminal test creates disposable libraries and sends the keystrokes to a pseudo-terminal. The controller suite uses fake replies and a mocked HTTP connection. Neither uses an existing key.

```bash
env -i PATH="$PATH" HOME="$HOME" python3 -B desktop/test/experiment-provider.py
env -i PATH="$PATH" HOME="$HOME" python3 -B -m unittest discover -s runtime -p test_experiment_provider.py
```

### CLI alternative to pressing y

Use this **instead of** confirming in the app. While the foreground process waits, run `experiment preview "$file"` again. Check the mode, expiry, file digest, destination, allowed fields, cancellation policy and limit. In the rehearsal the mode must be `intercepted`. Use the fresh `availability.approval` as `OFFER_ID`. The confirmation key below is a random operation ID. Never pass a provider key to a SideWork command.

```bash
confirmation=$(python3 -IB -c 'import uuid; print(uuid.uuid4().hex)')
experiment confirm "$file" --digest PLAN_DIGEST --key "$confirmation" --approve-openai OFFER_ID
```

To decline an unconfirmed offer instead, use `experiment disarm OFFER_ID --digest PLAN_DIGEST`. Each offer is good for one pair. Repeated delivery with the same confirmation ID can identify the existing run. Check saved runs before doing anything after a lost acknowledgement.

## After a failure or key removal

- Before confirmation, **Esc** on review disarms the offer. Quitting the app alone leaves the separate foreground process to expire. It cannot send without approval.
- If the foreground process exits before approval, check saved runs and refresh the preview. An unlocked offer can be replaced with a fresh reservation and a new approval. The old ID stays used. A waiting controller still owns its offer. If its lock cannot be verified, wait for expiry.
- After confirmation, **x** then **y** cancels queued work. Active requests can finish. Approval must still be current before each send. A reserved attempt consumes its allowance even if the reply is lost. No request is retried.
- Use `experiment list` and `experiment show RUN_ID` to inspect checked and expected counts, reservations, distinct replies and unresolved attempts. A response with unconfirmed identity, storage or usage stops the pair. A refusal, invalid layout or wrong answer stays distinct. A wrong answer in the required format can be graded and the pair can continue.
- If the controller died, **u Check saved** or `experiment resume RUN_ID` settles the existing hosted run locally. It can finish writing a saved answer or receipt. No further request is sent. Missing answers stay ungraded. A changed file hides the verdict until the exact bytes are restored.
- Once an answer is graded, use **g** or [the linked-grade commands](exchange.md#check-a-different-rule-on-saved-work) to recheck it without a key. This works after the provider credential has been revoked. For a strict miss marked **Today vs today**, use **g**, then **→** to [check all six daily cells](exchange.md#check-both-spellings-of-the-daily-column). Both the private library and the original run folder are needed. Keep the local receipt private. It records local paths. Share only `task.json` when asking another agent to answer.

## Optional paid controller for a trusted operator

This route uses the [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) at `https://api.openai.com/v1/responses`. The [model](https://developers.openai.com/api/docs/models/gpt-6-luna) is `gpt-6-luna` with high reasoning, standard service, strict JSON, no tools and `store: false`. The controller accepts only the two reviewed request bodies, in order. Changed prompts or limits cannot be armed. Recheck [current pricing](https://developers.openai.com/api/docs/pricing) and secure a separate budget approval first.

The local limit is **$0.10 for the pair**, independent of Archil. The controller reserves $0.05 per request before sending. At the rates recorded in the preview, the conservative estimate is $0.008704 per request using up to 18,432 estimated input tokens and 8,192 output tokens including reasoning. These are local planning and reservation amounts. The provider determines final billing.

Only the trusted operator's isolated foreground process may receive an existing `OPENAI_API_KEY` through its environment. Keep it out of Rex, shared shells, the app, the preview CLI, arguments, YAML, recordings and workers. The environment reference is fixed. Do not create a key, paste a value into a terminal, change shell startup files or load a project-supplied profile. Without a secure way to supply that one process, use the rehearsal or file exchange.

The operator replaces the fixture with this process specification. Provide the same private `SIDEWORK_DATA_DIR`, trusted PATH and HOME through the launcher. Use the full reviewed file path, its fresh digest and a new externally reserved 32-character lowercase hexadecimal ID. The ID must never be reused. The process takes no key value as an argument.

```text
python3 -IB runtime/experiment_provider.py FILE --digest PLAN_DIGEST --reservation RESERVATION_ID --key-ref OPENAI_API_KEY --limit-usd 0.10 --wait-seconds 120
```

Starting the process only offers the reviewed pair for approval. In the app refresh and inspect **Live · Approval required**. **Enter** opens the final disclosure. Only a fresh **y Send** authorizes the two paid requests. The CLI alternative also authorizes paid work when the mode is `live`. Use one confirmation route. On any interrupted or uncertain outcome inspect the saved run and reconcile the original reservation before considering new work. Changing libraries is not a way to transfer a budget.
