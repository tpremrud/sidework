# B to C crosswalk

B is the unedited analyst note. C keeps the original paragraph and sentence order. Five existing inline topic labels became headings. The opening paragraph gained the heading “Statement.” Each sentence became a numbered step within its section. The initial lowercase letter immediately following each original topic label became uppercase. Each conjunction, qualification and operand inside a sentence remains verbatim. Round-trip validation reconstructed B byte for byte from the on-disk C. C adds no source, operation, example or answer.

B locations are one-indexed paragraph.sentence. C locations identify the heading and its step. B's inline topic label is displayed in the C location column.

| B location | B text | C location | C text |
|---|---|---|---|
| 1.1 | Use the statement’s units and the Today flow or Closing balance today stock column. | Statement 1 | Use the statement’s units and the Today flow or Closing balance today stock column. |
| 1.2 | Cite the table, side, row and amount for each operand. | Statement 2 | Cite the table, side, row and amount for each operand. |
| 1.3 | The DTS rounds in millions and records receipts when received and withdrawals when processed. | Statement 3 | The DTS rounds in millions and records receipts when received and withdrawals when processed. |
| 2.1 | on Table II’s continuation, subtract Total Withdrawals from Total Deposits for non-debt flows. | Cash 1 | On Table II’s continuation, subtract Total Withdrawals from Total Deposits for non-debt flows. |
| 2.2 | These subtotals precede the debt rows. | Cash 2 | These subtotals precede the debt rows. |
| 2.3 | Subtract cash redemptions from cash issues for financing. | Cash 3 | Subtract cash redemptions from cash issues for financing. |
| 2.4 | Add both flows to Table I opening cash. | Cash 4 | Add both flows to Table I opening cash. |
| 2.5 | Report published closing cash minus your reconstruction as the signed residual. | Cash 5 | Report published closing cash minus your reconstruction as the signed residual. |
| 2.6 | A separately rounded net-change control can differ. | Cash 6 | A separately rounded net-change control can differ. |
| 3.1 | subtract III-A redemptions from issues for the gross change. | Debt 1 | Subtract III-A redemptions from issues for the gross change. |
| 3.2 | Bridge each side through III-B using the printed signs. | Debt 2 | Bridge each side through III-B using the printed signs. |
| 3.3 | State the largest individual adjustment’s side, row and dated amount. | Debt 3 | State the largest individual adjustment’s side, row and dated amount. |
| 3.4 | Government account transactions occur on both sides; subtracting them from redemptions increases the net change. | Debt 4 | Government account transactions occur on both sides; subtracting them from redemptions increases the net change. |
| 3.5 | Calculate cash net from the published cash legs, cross-check II, and retain rounding differences. | Debt 5 | Calculate cash net from the published cash legs, cross-check II, and retain rounding differences. |
| 4.1 | pair each business and individual EFT withdrawal in II with its counterpart in V. | Refunds 1 | Pair each business and individual EFT withdrawal in II with its counterpart in V. |
| 4.2 | Add both V checks separately, then combine checks and EFT once. | Refunds 2 | Add both V checks separately, then combine checks and EFT once. |
| 4.3 | Preserve negative reversals and consult their footnotes. | Refunds 3 | Preserve negative reversals and consult their footnotes. |
| 5.1 | take III-C closing outstanding, subtract each exclusion, add guarantees, and compare with published subject-to-limit. | Limit 1 | Take III-C closing outstanding, subtract each exclusion, add guarantees, and compare with published subject-to-limit. |
| 5.2 | Subtract that published figure from a numeric closing limit. | Limit 2 | Subtract that published figure from a numeric closing limit. |
| 5.3 | A suspension marker and applicable footnote make numeric headroom inapplicable. | Limit 3 | A suspension marker and applicable footnote make numeric headroom inapplicable. |
| 6.1 | quote the exact II deposit category and period. | Customs 1 | Quote the exact II deposit category and period. |
| 6.2 | Its gross amount includes certain excise taxes. | Customs 2 | Its gross amount includes certain excise taxes. |
| 6.3 | CBP withdrawals do not identify matched refunds. | Customs 3 | CBP withdrawals do not identify matched refunds. |
| 6.4 | Net customs revenue needs separately identified duties and offsets. | Customs 4 | Net customs revenue needs separately identified duties and offsets. |

## Format and length

| Arm | Lexical words | Whitespace tokens | Lines | Bytes | SHA-256 |
|---|---:|---:|---:|---:|---|
| B | 249 | 249 | 11 | 1718 | `1422f52e1a6e1128be3126f5ceaae68280b02b0391e473cbe6e744ab4bcbf57d` |
| C | 250 | 280 | 41 | 1819 | `9030ae03fc394e460ab11cb8e608182ea905dd2108c31997682185b4329c6c74` |
| D | 309 | 339 | 41 | 2235 | `607e0fd8a4ed8d22b72b00aa9e8075c8e153c64059375ba92b583538a71389b2` |

Lexical words omit Markdown syntax and list numbers but include heading words. Sequences joined by a hyphen or apostrophe count as one word. Whitespace tokens count every nonblank whitespace-delimited string, including markers. Neither count measures model tokens. The same author produced C and D. B versus C includes differences in capitalization, white space, explicit step order and heading salience.
