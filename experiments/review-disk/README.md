# Change a search review after the workers exit

A developer can ask a narrower question about the same search change without repeating the model requests. The earlier counts stay available for comparison. This recording uses two sources with different purposes.

| Saved evidence | First review | Narrower review |
| --- | --- | --- |
| Historical first-result changes, 8,956 US queries and 181,701 judged pairs | 107 losses and 114 gains | 80 losses and 75 gains |
| Separate 200-query trial, same 20 diagnostic inspections | 3 losses and 1 improvement flagged | 2 losses and 1 improvement flagged |

The first rule counts a drop from Exact to Complement or Irrelevant. The narrower rule counts a drop from Exact to Irrelevant. Gains reverse those transitions. The historical run had 1,455 changed first results. The first rule flags 221 of them and the narrower one flags 155. A change of rule changes the review queue, even though the search results stayed the same.

**The separate trial has no release verdict.** The controller obtained 400 Luna High responses before this Disk run. One rating summed to 102, leaving 399 valid responses and 199 complete pairs. The diagnostic reserved one of 20 inspections for that case. Eight other slots were chosen by tie-break among 188 cases with zero estimated risk. Those slots contributed one of the three losses found. The diagnostic also flagged a real improvement. It does not establish a model advantage.

## Check the recording locally

From the repository root with Python 3.11 or later, run the following command. It uses the standard library and requires no account or network.

```sh
python3 -IB experiments/review-disk/verify.py
```

In a checkout with both search fixtures, add `--packets` to independently recount the historical transitions and the 20 ordered diagnostic slots. A changed or missing recording stops the check before it prints results. The [worker](evidence.py), [record](trace.json) and [short receipt](receipt.json) are pinned by the checker. The original shopping archive and raw model responses stay outside this checkout. Local replay validates the recording and its links to the included packets. Recomputing the original projections from scratch requires those larger private inputs.

## What Archil did

The controller staged seven objects totalling 6,763,001 bytes on one Archil Disk. They contained the compressed search archive, the saved responses, a historical review packet, an assignment file, the worker code and two directory markers. No model key went into the worker or the upload. Each serverless command requested 4 vCPUs, 8 GiB of memory, a 285-second deadline and denied outbound network access.

| Order | Job | Disk access | Outcome |
| --- | --- | --- | --- |
| 1 | Baseline ranking and first presentation | Read inputs, write only the first output directory | 230,769-byte snapshot |
| 2 | Changed ranking and reversed presentation | Read inputs, write only the second output directory | 230,762-byte snapshot |
| 3 | First verifier | Read-only inputs, assignments and both snapshots | 874-byte JSON reply |
| 4 | New verifier with narrower rule | Same four read-only mounts | 939-byte JSON reply |

Each command finished with exit code zero. The four boot fingerprints differ. Each fingerprint is a SHA-256 digest of the Linux boot identifier. The second projection finished 18.699 seconds before the first verification was submitted. The second verification was submitted 12.916 seconds after the first verification finished. These are intervals observed by the controller. The jobs exited normally.

Both verifiers recomputed the two snapshot hashes from the mounted source data and checked the ordered queue. The last verifier also recomputed the original grade and required its digest to match the earlier result. Changing the rule uploaded zero new data objects and called no model. JSON sizes count UTF-8 result text after trimming the final newline. They exclude command, protocol, metadata and inventory traffic. Staging and cleanup together also read back 21,212,065 object bytes.

After the four jobs ended, the controller compared the expected files and their hashes, removed the nine objects it owned and confirmed an empty prefix with no pending uploads twice. The temporary folder required an exclusive writer because deletion by key cannot make a final content check atomic.

The recorded times, replies and request settings come from the operator. The hashes detect changes relative to the trusted checkout. They do not attest physical host separation, provider billing, or behavior under a mid-job crash. A local script can also compute the counts. The useful test here is whether another worker can check the same artifacts after the original workers have gone away.
