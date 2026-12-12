# Both jobs finished. Both answers missed.

One run of [the Archil example](refunds-archil.yaml) compared two Qwen 2.5 7B workers on the same public June 12, 2024 statement. One worker received [an analyst note](treasury/analyst-v1.md). The other received only the question and source rows. Press **e** in Run experiment to [recheck these numbers offline](sidework-experiment.yaml.example). The numeric replay uses the three submitted amounts per worker. The citation check below is separate. The [earlier pair](earlier/sidework-experiment.yaml.example) remains available.

## What the verifier found

All amounts are USD millions. Read the Today column in Tables II and V of the [Daily Treasury Statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20240612.pdf). The electronic transfers appear in both tables. Cite each occurrence, then count the transfers once.

| Condition | Electronic transfers | Checks | Issued | Correct distinct citations |
| --- | ---: | ---: | ---: | ---: |
| Reference | 224 + 1,066 = 1,290 | 29 + 37 = 66 | 1,356 | 6 required |
| Documents | 1,330 | 66 | 1,396 | 5 |
| With note | 1,300 | 66 | 1,366 | 6 |

The first worker cited the Table II business transfer twice and missed the matching Table V cell. The second cited all six cells but added the transfers incorrectly. A calculator can repair the second answer. It cannot supply the first worker’s missing citation. One pair on previously used data cannot establish whether a note helps.

## What ran

The [tested experiment revision](https://github.com/tpremrud/sidework/commit/bde27a56311912e82d84315e2637f809c8eb3470) ran with [Projects](https://github.com/tpremrud/sidework/commit/b26f1ad3c8961e1115eb2ce64c5972405da23466) and [Explore](https://github.com/tpremrud/sidework/commit/12c751ba975cfc3cfea96b703d9a5426b6ce29c3) in a disposable checkout. Times are UTC on December 12, 2026.

| Time | Observation |
| --- | --- |
| 09:54:35 | Confirmed the live pair after staging. |
| 09:54:39 | The reader showed the end of Earthrise. |
| 09:55:07 and 09:55:10 | Both workers saved answers while that paragraph stayed visible. |
| 09:55:11 | The Projects indicator appeared. Two answers were saved and zero graded at the deliberate pause. |
| 09:55:52 | Reopened the saved run after quitting the first session. |
| 09:55:58 | A third machine had verified the original answers. The controller confirmed the stored receipt. |
| 09:56:16 and 09:56:33 | Cleanup ended. A second inventory found one approved 3,402-byte receipt and no unfinished uploads. |

Two model processes ran for 17.596 and 20.911 seconds with 17.499 seconds of overlap by their respective clocks. Those intervals include startup. Total run time of 82.721 seconds includes the pause and reopen. A fresh verifier resumed checking without repeating generation. Staging, two producers, verification and receipt confirmation used five executions and ten compute units. The $1.20 reservation capped the run. Final billing is separate.

## Check both failure patterns offline

After installing the [desktop dependencies](README.md), run these tests from the repository root.

```sh
cd runtime
python3 -B -m unittest -v test_experiment_live.SavedPair test_experiment_live.ProofChecks
```

The first test reconstructs the two mistakes using the [public statement rows](treasury/2024-06-12.json) and checks what changes when only the arithmetic is corrected. The second uses synthetic workers to reject switched submissions and repeated machines. Neither needs a credential. The original outputs, timing logs and full receipt remain in a separate private archive. The tests check the grading and assignment rules. They cannot independently attest to cloud execution.
