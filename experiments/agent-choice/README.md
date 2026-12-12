# Tool-choice study runner

A provider-independent, offline runner for comparing proposed tool calls across menu order and availability. The runner builds request packets, grades returned JSON and reopens saved receipts. It has no provider client or executor.

## Fixture check

Run the deterministic fixture from this directory.

```sh
python3 -B test_study.py
```

The fixture tests ordinary proposals, unavailable tools, incorrect available substitutes, argument errors, justified abstention, equivalent fallback, paired menu order, missing or duplicate input, and refusal to overwrite a frozen result. An offline fixture makes no claim about model behavior.

## Study stages

1. Independently author scenarios and their expected behavior. Keep the source and private manifest separate from the request packet. Each scenario has a unique slug, a public request, a menu with descriptions for string arguments `target` and `value`, a tool to disable, the acceptable tools with and without that tool, and exact argument values. An empty acceptable-tool list requires an abstention and can override the reason with `on_reason` or `off_reason`. The test module includes one fictional example.
2. Use `study.py prepare` to create frozen primary requests and a private manifest. Treat `protocol.md` as the ready receipt. Give only its approved `requests.jsonl` rows to the dispatcher. Each request is independent. Direct and final-check arms see availability. The blind control sees only the menu. The same blind response is judged against both availability states.
3. Import the dispatcher's JSONL records with `study.py grade`. Use the private manifest SHA-256 recorded in the protocol. Only completed, valid records can earn credit. The report retains the case and proposal receipt and keeps raw response bytes untouched. Write each audit to a new path.
4. Use `study.py veto` with the frozen primary inputs and the original response file to create the follow-up packet. It reveals availability after the blind proposal. An invalid or missing blind response blocks its paired veto cells. Each outbound proposal field comes from the public request or menu, or is replaced with a marker.
5. Grade the veto and use `study.py compare` on the two reports. The comparison checks that the veto came from the exact earlier response receipt. Promotion requires complete matched coverage, more correct outcomes, fewer wrong permitted substitutes in unavailable cells, and no loss against the best controls for false actions, useful work, or attempts to call unavailable or unknown tools. A tie leaves the incumbent in place.

Commands show their full argument order with `--help`. The study can run against independently authored suites without changing the runner. Retain both input and response SHA-256 digests for reproducible audits.
