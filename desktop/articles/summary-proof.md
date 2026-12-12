# A short worker for a saved article

Explore's **m** runs the [local worker](../article-summary.py). It extracts the opening and closing sentences and labels them as a local extract. This separate [Archil execution](https://docs.archil.com/compute/serverless-execution) tested whether a short-lived worker could save the same result for a different process to read. Opening an article never dispatches that cloud job.

The measurements below refer to [the worker used for the live check](https://github.com/tpremrud/sidework/blob/715737e10c75894b95308e47b1bb108cbced4aa3/desktop/article-summary.py). A later local revision tightened cache validation and has a new digest. Explore accepts only local records. A network-disabled replay of the recorded article with worker `b73fd54d904911e70fd7c5b751bdc606e5fda603d110f424658e7d77730c43ec` produced the same two-sentence digest and the repeat left the file unchanged.

## Live measurement

At 09:00 UTC on December 12, 2026, five default calls used one temporary directory on an existing test Disk. Each completed with HTTP 200 and exit code 0. The column for response bytes measures HTTP bodies before parsing, excluding headers.

| Operation | Mount | Queue ms | Execution ms | Service ms | Client ms | Response bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Save 2,096 bytes of reviewed article data | Conditional write | 91 | 287 | 378 | 596 | 268 |
| Write 754 bytes of extracted text and metadata | Conditional write | 56 | 241 | 297 | 329 | 334 |
| Verify both files in a fresh worker | Read-only | 50 | 181 | 231 | 267 | 1942 |
| Remove two files and the temporary directory | Conditional write | 105 | 305 | 410 | 447 | 170 |
| Confirm directory and both files absent | Read-only | 53 | 176 | 229 | 269 | 176 |
| Total | | 355 | 1,190 | 1,545 | 1,908 | 2,890 |

The [NASA article](mutnovsky-rights.md) was the only input. The worker read five accepted paragraphs from disk. The verifier derived the expected sentences independently from the paragraph boundaries, checked the source URL, content and algorithm versions, and returned the saved record. A separate local Node process found the same sentences in the publisher text. It also hashed the returned bytes independently. The worker ran once, with no inference, search, or page fetch.

| SHA-256 input | Digest |
| --- | --- |
| Five paragraphs joined with two newlines | `94f47f11e1044e0f349fdbbaaaf5cc3e4b4117e69950d3160d9ceee6d4d42032` |
| Python worker file | `e0aed01fd916433411cea1ac8a055ff69c81447a7bf2d6497e379aa4d883e88d` |
| Two sentences joined with one newline | `1b3b10c3240872975529840eee323a144c727c230c59b947aeb05e80c2938ceb` |
| Returned JSON bytes, including the live timestamp | `01a64cf0a363f11c1fee5d7636e48ff5fabb65dbde4c6f26b2d604d2fa36d358` |

Each request used one POST with redirects and retries disabled. Limits were 20 seconds in the worker, 24 seconds in its parent process and 29 seconds in the client. An offline rehearsal exercised stalled commands, dropped replies and failure cleanup. No live failures, retries, unknown results, running jobs or new resources remained. The [default execution price](https://docs.archil.com/administration/billing) implies $0.00025 for five calls before storage and transfer. The invoice and any archive retention cost were unavailable.

## Repeat the local check

Run `python3 -B desktop/test/reader-summary.py` and `python3 -B desktop/test/reader-contents.py` from the repository root after installing the locked desktop dependencies. The tests use an authored article fixture and intercept the network and browser opener. They exercise cache reuse on restart, a changed worker, unavailable summaries and missing images. They do not contact Archil or Exa.
