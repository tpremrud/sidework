# Joining judged search results to product photos

Can a product-search demo show real photos while using public relevance judgments to evaluate search quality? This experiment joins the Amazon Shopping Queries Dataset (ESCI), Task 1, to Amazon Berkeley Objects (ABO) by product ID and storefront. Each query keeps all of its judged candidates, including those without photos. A separate contact sheet checks eight actual thumbnails and shows how a ninth listing with no image appears. [Open the contact sheet](photo-sample/index.html) · [Sample manifest and image credits](photo-sample/manifest.json)

| Pinned benchmark | Result |
| --- | ---: |
| Judged product-query pairs with an indexed photo | 898 of 1,118,011 (0.0803%) |
| Products with an indexed photo | 538 of 883,716 |
| Queries with at least one indexed photo | 701 of 48,300 |
| Queries with an indexed photo for every candidate | 0 |

Use ESCI for ranking evaluation and the separate ABO sample for visual review. Filtering to photographed candidates would change what the ranking benchmark measures. The join counts photo-index entries. The contact-sheet verifier separately decodes the selected thumbnails. [Aggregate results and source digests](evidence/overlap.json) · [Per-query counts](evidence/overlap-queries.csv.gz)

## Replay locally

Use Python 3.11 or later in a virtual environment. Install the recorded dependency versions and download the three publisher files to a scratch directory.

```sh
python -m pip install 'duckdb==2.0.1' 'Pillow==13.0.0'
mkdir -p data
curl -fL https://amazon-berkeley-objects.s3.amazonaws.com/archives/abo-listings.tar -o data/abo-listings.tar
curl -fL https://amazon-berkeley-objects.s3.amazonaws.com/images/metadata/images.csv.gz -o data/images.csv.gz
curl -fL https://media.githubusercontent.com/media/amazon-science/esci-data/7916cdf6ab75a462e77f20ab40428a10923998d5/shopping_queries_dataset/shopping_queries_dataset_examples.parquet -o data/esci-examples.parquet
python overlap.py --listings data/abo-listings.tar --images data/images.csv.gz --esci data/esci-examples.parquet --out replay
cmp evidence/overlap-queries.csv.gz replay/overlap-queries.csv.gz
python verify_photo_sample.py photo-sample data --manifest-sha256 807cc0e1c5281e842257a51eb0bef1b8ec135c29d154f4a27b2031007e1cd238 --exercise-failures
```

To rebuild the sheet, run `python photo_sample.py data rebuilt-sample --fetch` with a fresh output directory. The generator checks publisher digests, caches thumbnails in `data/thumbs`, and writes a manifest, listings, images and HTML. A second generation can reuse the cached images offline.

Images and selected listing data © Amazon.com, distributed with ABO under CC BY 4.0. The publisher downscaled the thumbnails. The sample preserves those bytes and scales the images for display. The sheet and manifest give dataset-builder credits. [Publisher attribution](https://amazon-berkeley-objects.s3.amazonaws.com/index.html#attribution) · [ABO license](https://creativecommons.org/licenses/by/4.0/) · [ESCI dataset and license](https://github.com/amazon-science/esci-data/tree/7916cdf6ab75a462e77f20ab40428a10923998d5)
