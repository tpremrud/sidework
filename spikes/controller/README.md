# When can a restarted controller show a result?

A submitter can exit after receiving a durable receipt. If the controller also exits, another process needs to decide which result is ready. This local spike compares two interruptions around the SQLite transaction that accepts an attempt.

```sh
python3 spikes/controller/recovery.py
```

The probe creates a temporary local database and removes it at exit. The driver waits for each process to terminate before launching the next, so the controller first claims work after the submitter is gone. The [recorded run](local-run.json) contains the process IDs, inputs, exit codes, and observed replies. Each replay starts fresh.

| Observation on December 6, 2026 | Result |
| --- | --- |
| Submit the same key and identical input twice. Reuse that key for different input. | The first two receipts referred to run 1. The changed input returned a conflict. The fixture compares exact serialized input bytes. |
| End the controller process after its acceptance update and before commit. | The next reader returned `ready: false`, even though the first attempt's file existed. |
| Advance the current attempt to 2. Deliver the old completion while attempt 2 is pending. | The stale completion updated zero rows. The run still had no ready card. |
| End the controller after it commits attempt 2 and before returning an acknowledgement or rendering a card. | A fresh reader used the accepted path and read the expected sum, 18. Both attempts computed the fixture. |
| Replay the claim and the acceptance after success. | Both updated zero rows. The card still referred to attempt 2. |
| Replace the accepted bytes with an equal-length sum of 19, then remove the file from the temporary fixture. | A new reader reported `artifact changed`, then `missing artifact`. Both reads withheld the ready card. |

**Design proposal.** Keep one acceptance authority. A run owns a current attempt. One commit binds the accepted path and the digest of its bytes. The acceptance update checks the run ID, the current attempt, and whether the result slot is still empty. A client on the controller host can render from that row after reading and verifying the same bytes it displays. A remote export would need its own repair and verification. The probe models one node per run. A workflow would need the same guard per run and node.

**Limits.** This run covers local process exits and queries against an intact local disk. The driver starts each process explicitly. Unattended scheduling, host loss, simultaneous controllers, a remote client disconnect, remote filesystem visibility, artifact authentication and Archil billing require separate tests. The example trusts local fixture files and the child that writes each attempt. The parent independently expects the numeric result from its fixed input. The sibling [Archil spike](../archil/) exercises checksum and publication checks.
