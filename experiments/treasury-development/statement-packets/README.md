# Treasury statement row packets

The five source PDFs in `statements/` are the original Bureau of the Fiscal Service publications. October 8, 2024 is the regression fixture. The writer has November 14, 2023 and March 11, 2025. Development has June 12, 2024 and April 16, 2025. Only these five dates are extracted. `source-manifest.json` records publisher URLs, PDF hashes, layout-text hashes and the Poppler version. [Treasury data dictionary](https://fiscaldata.treasury.gov/datasets/daily-treasury-statement/)

`packets.py` produces a normalized source file for each date and one task-specific row packet per date and question. The same packet supplies all four arms. Each row has an ID, table, transaction side, printed label, column names, printed and normalized cells, page, one-based layout line numbers, and the column offset of its numeric line. Sign marks on debt adjustments qualify the source line's arithmetic use. The March writer example preserves `1/-7` as a printed, footnoted negative seven. The source and frozen hashes let another researcher check each row against its original statement. The observation unit is a printed statement row and column.

| Task | Public slice and extraction rule |
|---|---|
| Daily cash bridge | Show both Table I endpoints, Table II pre-debt subtotals and debt flows, with surrounding totals and category rows. Remove Treasury's printed net-change control. The unrounded underlying transactions are unavailable. The residual is reported balance change minus both explicitly calculated components. |
| Gross debt to cash | Show both sides of Table IIIB, including all adjustment rows, and retain the Table II cash cross-checks as open-book controls. Omit the two duplicate Table IIIB cash totals. Differences between computed components and the printed controls are possible due to rounding. |
| Refunds | Show Table II withdrawal rows, the four Table V issued check and EFT components and the applicable source footnote. Every printed monetary cell is available for each selected row. Table V contains no separately printed overall total on these five dates. |
| Debt limit | Show all selected Table IIIC stocks and balance columns, including the published subject-to-limit control. Preserve both the current ceiling footnote and any older footnote relevant to the opening fiscal-year column. A current finite limit can coexist with SUSP-1 in that prior column. |
| Customs | Show the customs-and-excise row, other deposits, outflows, and both printed non-debt subtotals. The assessed claim type is supplied by the question. |

Rows are supplied together in each excerpt. A citation identifies evidence available in that packet. There is no record that a model independently opened a particular row. The PDF exclusions apply only to the worker packet. Graders and offline reviewers may use the full public source. The primary figures are USD millions, rounded independently. Verbatim official footnotes retain their original units.

The separate `MASKED-DAY` diagnostic copies only the June 12 Table IIIC excerpt, changes all four statutory-limit cells to 35,000,000 million, replaces the matching footnote, and removes the publisher hash, date and dated suspension reference. Its distinct synthetic provenance is explicit. All other monetary inputs stay as displayed in the real source. The correct synthetic arithmetic headroom is 435,083 million. No original publication contains that counterfactual limit.

## Replay

From this directory, use Python 3.10+ and Poppler `pdftotext`. The witness used Poppler 26.11.0. An updated extraction layout can alter source line locators even when the monetary cells agree. The comparison fails visibly in that case.

```sh
python3 -B packets.py statements /tmp/treasury-development-packets
python3 -B check_packets.py /tmp/treasury-development-packets > /tmp/treasury-development-hashes.json
cmp packet-hashes.json /tmp/treasury-development-hashes.json
cmp source-manifest.json /tmp/treasury-development-packets/source-manifest.json
```

For a Poppler executable outside `PATH`, append `--pdftotext /path/to/pdftotext` to the first command. Only `packets/<case>/task-<number>.json` is a candidate worker input. Statements and normalized source, the private answer key, the build code, and checksum manifests belong outside model-worker mounts.
