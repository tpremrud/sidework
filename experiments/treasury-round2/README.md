# Replay a Treasury reconciliation

Run the two commands below from the repository root with Python 3. They use the existing Treasury catalog, renderer and verifier and make zero network requests. Choose a new output directory for the example.

```sh
python3 -IB experiments/treasury-round2/check_refunds.py
python3 -IB experiments/treasury-round2/check_format.py --example synthetic-example
```

Open `synthetic-example/source.json` and `returns.jsonl` side by side. Both fictional answers report 92 million in electronic refunds and 14 million in checks, giving 106 million issued. The task asks for both Treasury tables as evidence for each electronic transfer. One answer supplies all six source cells. The other gives the same sum and omits two cells. Compare `original-grade.json` and `source-checked-format-grade.json` to see how each rule handles these same saved answers. `negative-controls.json` records the expected rejections.

## Score a saved pair

```sh
python3 -IB experiments/treasury-round2/refunds.py build 2024-06-12 requests.jsonl
shasum -a 256 -c receipt.sha256
python3 -IB experiments/treasury-round2/refunds.py score 2024-06-12 requests.jsonl returns.jsonl
python3 -IB experiments/treasury-round2/format_replay.py 2024-06-12 requests.jsonl returns.jsonl
```

Supply the saved returns and a checksum from the party that recorded them. The line in `receipt.sha256` contains that independently supplied SHA-256, two spaces, and the return filename. The scorer joins envelope IDs to their frozen requests and reports a hash of the bytes it read. An answer copied under a different valid ID changes the return-file digest. Verify the independent receipt before interpreting an arm comparison.

Each return envelope has an `id`, a `status` and a string `text`. The original verifier requires a structured object containing `numbers` and `evidence`. A failed call, a missing call or an invalid answer prevents a paired comparison. A valid answer can still fail arithmetic or evidence checks. The separate format replay tests whether an alternate nesting, row identifier spelling, or source-supported metadata accounts for an apparent failure. It reports each rule and source-text digest independently.

The additional December and October evaluators read pinned, separately supplied public-source captures. December cross-checks daily and cumulative amounts against an independent PDF transcription. October includes natural development questions, additional examples and deliberately masked controls. The command-line help for `december.py` uses `python3 -IB`; `october.py` and `october_controls.py` use `python3 -B` for their local sibling imports. Provide a fresh output directory for fixture generation.
