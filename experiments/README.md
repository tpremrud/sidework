# SideWork experiments

| Experiment | What to inspect |
| --- | --- |
| [Search ranking](search/README.md) | Rank the published Amazon ESCI candidates and compare the same judged queries locally and on Archil. |
| [Robust evaluations](evals/README.md) | Score product matching, question answering and function calling. Deliberately omit an expected prediction to check whether a partial run stays visible. |
| [UI prototypes](ui/README.md) | Try two layouts on the same six photographed sofas. Reopen a particular product and variant and check whether a submitted choice survived. |
| [Combined experiment](combined/README.md) | Inspect photographs and verify which catalog IDs overlap with the search judgments before joining results. |

## What the first combined result could show

Start with the six products in the UI study and one question, “Which blue sofas fit in 60 inches?” Two catalog entries meet both conditions. Rank the six, evaluate the first results against those two item IDs, then open the exact variant and product from the result card. This gives the ranking, evaluation and UI workers one shared question with a checkable answer.

The combined workflow above is proposed. The separate nine-product photo sheet and six-product UI study do not share product IDs. Keep the ESCI rankings and their published judgments attached to the catalog they were measured on. Subjective layout preference needs human ratings.
