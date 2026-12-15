# Which implementation should I keep?

Ask your coding agent to leave the current implementation in place and write two alternatives. Review the files. SideWork runs all three on the same cases, saves their outputs, and lets you send back a specific failure with a second example the fix must protect.

Open **Projects → Compare implementations**. Choose **1** for [search](search/README.md) or **2** for [CI file selection](ci/README.md). Both examples can run locally without a service or key. The [Archil route](archil.md) adds separate compute, a shared copy of the inputs and independent verification after the workers exit.

## Try a file repair first

Use [the nine-path CI project](ci/README.md) in a fresh library. Both the proposal and the policy select five files. The **Missing** and **Extra** counts each say two. An equal total concealed four mistakes.

1. Review the local plan and confirm. On **Skip leak probes**, pin the first gain with **p** and inspect the next loss with **n** and **Enter**.
2. Return to the comparison and press **r**. Review and confirm the alternate policy. The two formerly missing paths are now excluded by policy. The two extras remain. Press **r** to reopen the original grade.
3. On the loss, press **Enter**, then **t**. Read the proposed repair. It discloses two examples, their expected and actual results, the implementation filename, run, rule, and fingerprints. Save it locally. You choose what to share.
4. Press **v**. Use the absolute path to the supplied [revised.py](ci/revised.py) as the returned file. Read the code diff and confirm. Both selected paths must pass before checking the changed selector on all nine. Reopen the original from history to see its four disagreements again.

The [standalone Python comparison](control/README.md) solves the same file selection problem. Use it to cross-check the original, the repair and both grading policies without SideWork.

**Review all code first.** Only use trusted standalone Python implementations and graders. Locally, scripts run with your OS permissions. A temporary directory, an empty credential environment and Python isolated mode reduce accidental coupling. These provide no security boundary against malicious code. Trusted grading also runs locally on the Archil route. Keep private recipes, data and results outside Git.

## Read a result

**Hold** names a failed release check. **Pass** means the checks for this recipe and rule passed. **Review** leaves the decision to you. SideWork recognizes the bundled CI policy and the historical Exact search policy by their input, reference, baseline and grader fingerprints. Other recipes and the small search example default to Review. **i** lists the evidence. If an output is missing or damaged, check the saved files before relying on a score.

**n** visits losses against the release. **x** visits new losses against the previous version of the revised candidate. **Prior pair OK** refers to the two examples selected earlier. A different case can still fail. Use **a** to read execution history and return with **a** or **Esc**. On a launch plan, **a** switches between local and Archil previews.

## Ask Codex for one revision

This optional route uses an existing Codex ChatGPT login. In a signed-in run on the eight invented search cases, we closed the pane after sending. SideWork found the returned proposal when we reopened it. After diff approval the revision fixed the empty crochet case, preserved the Atlas sewing machine and scored 7/8, up from 6/8. The orange backpack still missed. A new response can differ. Use the file route above for a reproducible demonstration.

1. On a passing case, press **p**. On a failure, press **t**. Without a pin, **t** offers a passing case to protect. Choose one explicitly. The request identifies the failed case and the one to preserve.
2. Check the destination. **Enter** saves locally. When offered, **o** shows the complete application prompt. It contains one Python file in full, both selected input objects including all their fields, the expected and actual results, the rule and a request identifier. Check for secrets, personal information and untrusted instructions in both code and data. The profile path, CLI path and confirmation fingerprint below the prompt are local details. The CLI adds its own instructions and service metadata.
3. **c** on this preview authorizes one fresh Codex CLI job using your ChatGPT login and quota. This is independent of any linked conversation. You can leave the pane or quit SideWork. Keep the Mac awake. Reopen the same library and comparison. **u** on a result finds a saved request if you moved to another case.
4. At **Fix ready**, press **t** to open the request and **Enter** to read the diff. **Esc** defers. A separate **Enter** on the diff runs the Python code with the permissions shown. Only run code you trust. If both examples pass, SideWork tests the revised candidate on the entire suite and reuses unchanged outputs. Nothing applies the revision to your project.

Use Python 3.11+ and a trusted Codex CLI installed on the launcher's PATH. The adapter targets the macOS CLI tested at 0.175.0 and requests `gpt-5.6-luna` at low effort. Availability depends on the account and installation. Check `codex login status` in that environment. SideWork requires ChatGPT login and does not supply an API key. It checks the executable and profile directory on confirmation. A directory cannot identify the signed-in account.

The job uses a temporary working directory, a restricted environment, read-only mode and reduced tool access. On macOS it restricts reads from a populated profile during the job. The CLI needs to read its local command rules before starting a turn. SideWork permits listing the rules directory and reading individual regular `*.rules` files there. Linked rule files and linked rules directories are refused. It trusts the installed CLI and its login probe. It rejects unexpected tool events after they occur. These measures cannot guarantee isolation or that no tool ran. Share only material you would approve sending directly to Codex.

If Codex declines, stops or fails, **t** opens the saved status. A lost worker can leave the outcome unknown and the job may still be running. SideWork will not resend the same request. CLI-internal retries are outside its control. You can use **v** for a reviewed file instead. An oversized diff requires manual review outside the quick-run path. Remote revisions require an eligible original comparison and current operator grant. A closed Archil series remains inspectable.

## Use your project

Make a directory of plain files. The recipe must be named `comparison.json`. Start with a copy of [the CI example](ci/comparison.json). Use Python 3.11+ and standard-library-only scripts. Press **f** in Compare implementations, then paste the absolute path to your recipe and press **Enter**. Keep the same absolute `SIDEWORK_DATA_DIR` in each terminal, including your desktop launcher.

| File | Contract |
| --- | --- |
| `comparison.json` | Schema 1. Name, ordered rules, cases, references, grader and two to six candidates. The first candidate is the baseline. Every file lives directly in the project directory with a distinct name. |
| Cases | A JSON object containing a nonempty `cases` array. Give every case a unique string `id` and printable `title`. Add task data as needed. Put shared resources such as corpus statistics in the optional `context` object. Keep reference answers out. |
| References | A separate JSON object keyed by case ID. The grader may consult the full reference map even for a two-case check. Both input files can end in `.json.gz`. |
| Each implementation | SideWork calls `python3 -IB candidate.py cases.json` with uncompressed cases. Write a single JSON object to standard output with one entry for every supplied ID, no extras. Define the per-case value yourself. |
| Grader | SideWork calls `python3 -IB grade.py cases.json labels.json output.json RULE`. Return one JSON object with numerical `metrics` and a `rows` array. Each row needs the original `id`, Boolean `ok`, and readable string fields `expected`, `actual`, and `detail`. Optional `severity` of `critical` marks especially important losses. |

Examples of a grader's decisions include an exact first-place match in search and correct inclusion or exclusion of a test filename. Under the active rule, a gain moves from failing to passing and a loss does the reverse. For a revision, use the parent counts to see what the patch itself changed. Use **x** on a revised result to cycle through new misses against the parent. Use **n** to review losses against the baseline for the release decision. Passing the two disclosed cases can still leave other regressions.

Choose deterministic algorithms and stable tie-breaking. The two-case run keeps the shared context and original case order. A script has 180 seconds, 2 MiB of source, and 32 MiB of JSON output. Each uncompressed data file can use up to 256 MiB. The desktop also needs the selected comparison to fit a 64 MiB response. Use short IDs and concise evidence. Any service or model that writes a compatible Python file can contribute a candidate. SideWork requires no agent SDK for this path.

## Give a coding agent the right problem

A starting request you can paste into a coding chat follows.

> Keep the current implementation. Write two standalone alternatives that take the same input and emit the same shape. Document the key difference and deterministic tie-breaking. Add tests on invented cases. Leave data, references and the grader untouched.

After the comparison, send the reviewed repair file and the exact source revision to your chosen developer or agent. The file identifies the earlier source by SHA-256. It provides examples and a prompt. Review it as potentially sensitive data. The recipient can return one revised Python file without access to the comparison library, full dataset, service credentials or other candidates. Treat all returned code as untrusted until reviewed.

### Optional linked chat

In Bash or zsh from the repository root, assign the real path of the directory containing your recipe and the existing session you use to work on that directory. Use the same library as the desktop. Replace the placeholders. To link a Claude session use `claude SESSION_UUID` instead.

```sh
project="$(cd /absolute/path/to/recipe-folder && pwd -P)"
node desktop/session-link.mjs bind "$project" --cwd "$project" "codex SESSION_UUID"
```

With that binding, **g** on a saved repair lets you review a destination. Check the provider, folder and session before pressing **Enter** in Rex. This opens the agent CLI in a split. It does not insert a prompt, send a message or apply a patch. A changed binding requires fresh review. Keep using a file when the recipe is outside the coding project's directory or when that CLI is unavailable.

## Save, interrupt and recover

The local controller runs separately from the desktop. Keep its computer awake. Closing the pane lets the controller finish. Earlier results remain in `$SIDEWORK_DATA_DIR/comparisons`. Keep that private directory intact, including its SQLite index, objects and repair files. The comparison takes a snapshot, so the original project can move afterward. Code changes start a child run, and new data calls for a new comparison.

A local retry checks the attempt lock and stored evidence. If an output landed before the controller could acknowledge it, the retry can recover it by its recorded digest. Missing work may execute again. A failed pair stops the full run. Restore changed evidence from the original before trying again. Hash checks detect accidental drift under a trusted local index. They do not authenticate the author.

See the [worked commands](ci/README.md#walk-through-the-comparison) for scripting. To retry an interrupted local comparison after inspecting the run, use Bash or zsh from the repository root. Replace the placeholder with the full ID from the list.

```sh
python3 -IB runtime/compare.py list
run=RUN_ID
python3 -IB runtime/compare.py show "$run"
python3 -IB runtime/compare.py retry "$run" --approve "$run"
```

For a stopped cloud run, check the [operator ledger](archil.md). Automatic remote retries are disabled.
