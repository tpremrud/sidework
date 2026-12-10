# Reproduce the dataset checks

The two probes confirm that the research shortlist has joinable records with checkable outcomes. The separate PDF utility reads Treasury's printed subtotals. These are independent of the model trial and run locally.

1. For Treasury, download the four raw JSON responses listed in [sources.json](../sources.json) to a scratch directory using their listed filenames. With curl, use `--globoff` to preserve the API's bracketed page parameters. Add Olist's public version 2 ZIP as `olist.zip`. The reconciliation probe reads only October Treasury data and the first 100 eligible 2017 delivered Olist orders. Compare its output to [the recorded checks](reconciliation.txt). [Olist v2 download](https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce?datasetVersionNumber=2)
2. For search, obtain Amazon's pinned product and examples Parquet files as `products.parquet` and `examples.parquet`. Unpack Wayfair's three TSVs named `.csv`. Use a prepared SideWork search directory with its training statistics and the two archived example rankings. The probe requires Python 3.11+ and PyArrow. Compare the output to [the saved scores and key checks](search.json). [Amazon ESCI](https://github.com/amazon-science/esci-data/tree/7916cdf6ab75a462e77f20ab40428a10923998d5/shopping_queries_dataset) · [Wayfair WANDS](https://github.com/wayfair/WANDS/tree/3b74dcf4ba29ab8ff3e6a50b5b09fc627cb882b5) · [SideWork search preparation](../../search/README.md)
3. To check the financing example, use Python, curl and Poppler’s `pdftotext`. The utility downloads the original dated statement, checks the date and table headings, and returns the two printed daily subtotals with the page, lines and file hash. On October 8 the pre-debt deposits of $7.625 billion and withdrawals of $15.733 billion imply a net outflow of $8.108 billion. [Original statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20241008.pdf)

```sh
python3 reconciliation_probe.py "$RAW_TREASURY_AND_OLIST"
python3 search_probe.py "$ESCI_PARQUETS" "$PREPARED_SIDEWORK_SEARCH" "$WANDS_TSVS"
python3 pdf_reference.py "$PDF_CACHE" 2024-10-08
```
