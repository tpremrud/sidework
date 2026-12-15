# Deterministic development controls

These are two local Python controls for the scorer. They ran once per unique public packet, independent of arms A–D. Both consume an entire task packet in a single read. Citations in their outputs identify calculation inputs or copied values. They do not measure selective access. No model, network, Archil execution or provider cost is associated with these controls. The synthetic case is separate from the ten real-date cases.

Run from this directory. The final flag must match which real-date prompt asks about gross deposits.

```sh
python3 controls.py --packets /private/tmp/dtspacket/generated/packets --out results --gross-dev 1
```

`results/arithmetic.json` and `results/copy.json` are answer maps keyed `dev1-t1` through `dev2-t5`, with one `diagnostic-t4` entry. Each value contains `numbers`, `evidence` and `explanation`. `results/packet-sha256.json` identifies exact public input bytes. The code has an explicit allowlist of the two development dates and the synthetic diagnostic. There are no training, sealed, private-reference or model-response inputs. The gross/net prompt variant is supplied as experiment design metadata, since the public task-5 packet lists rows rather than the claim text.

## Fixed arithmetic

The author developed these rules with the ten development packets visible. This is a task-specific deterministic reference and sanity check, without evidence of out-of-sample performance. No scoring code or model output was consulted.

1. Compute Table I close minus open. Subtract debt cash redemptions from issues, and use Table II’s separate pre-debt deposits minus withdrawals. The residual is reported movement minus the two components.
2. Start each III-B bridge at its own gross. Add or subtract the printed adjustment according to its row label, then subtract reconstructed redemption cash from reconstructed issue cash. Find the largest individual adjustment by absolute magnitude across both sides and preserve its within-bridge sign. Compare each reconstruction to its Table II control. Cite every nonzero adjustment and keep printed signs in the evidence. Both dates’ redemption components sum to one million less than their printed controls.
3. Check business and individual EFT agreement separately across II and V. Add Table V business and individual checks, and count EFT once to get total issued. Check issuance and check clearing are distinct events.
4. Subtract other debt, the unamortized discount and FFB debt from total outstanding, then add guaranteed debt. Compute change and headroom using reported exposure cells. Read the closing limit cell, applying the packet's note, including the synthetic in-force limit. State the limit of the inference about financing capacity.
5. Copy the printed amounts for the two requested columns; evaluate the claim against the meaning of the gross, mixed-category deposit row. Net tariff revenue requires customs-duty-specific receipts and matched refunds, rebates and drawbacks.

## Copy-visible baseline

Copy the closest named displayed same-side control total without calculation, ranking, aggregation, regime inference or claim interpretation. Cite only the cells actually copied. Omit an absent field. Do not fill an unanswered field with zero or null. For T1 no signed components or daily change are printed. For T2 copy gross issues and both Table II cash controls. For T3 neither combined refund channel nor the combined issued figure is printed. For T4 copy the reported closing subject-to-limit amount as a stand-in for its requested reconstruction. For T5 copy today and MTD for the same gross customs row. The explanation contains only the printed labels, columns and values. This provides a weak, transparent row-lookup comparator. It also demonstrates that exact amounts can coincide with the requested reconstruction despite providing no evidence of that calculation.

Relative to independent arithmetic, across the ten real cases this policy emitted 12 of 34 requested numeric values. Ten agreed; two printed Table II redemption cash controls were each one million above the requested Table III-B reconstruction. On the synthetic diagnostic it emitted one of three fields, and it agreed on that field. The scored-arm rubric belongs to the separate scorer.
