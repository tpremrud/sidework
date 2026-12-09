"""Measure storefront and catalog-image coverage of ESCI Task 1 locally."""

import argparse
import csv
import gzip
import hashlib
import json
import platform
import shutil
import tarfile
import tempfile
import time
from pathlib import Path

import duckdb


ABO = "https://amazon-berkeley-objects.s3.amazonaws.com"
ESCI_REVISION = "7916cdf6ab75a462e77f20ab40428a10923998d5"
ESCI_PATH = "shopping_queries_dataset/shopping_queries_dataset_examples.parquet"
SOURCES = {
    "abo_listings": (
        f"{ABO}/archives/abo-listings.tar",
        "b7f7ceacb328fa5ab6e143b88e1f948443a877cfc95b67ff09c8ebabd50644e3",
    ),
    "abo_image_index": (
        f"{ABO}/images/metadata/images.csv.gz",
        "915263ef354d7a5d3503e899e610082f510c0011cccd5b4dc4f4c5efa86ef539",
    ),
    "esci_examples": (
        f"https://media.githubusercontent.com/media/amazon-science/esci-data/{ESCI_REVISION}/{ESCI_PATH}",
        "4a735b693b4a424a6fc67f5be6e4c811495c488bbf66d02a602d308b2744263a",
    ),
}
STOREFRONTS = {"us": "amazon.com", "es": "amazon.es", "jp": "amazon.co.jp"}


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def check_sources(paths):
    evidence = {}
    for name, path in paths.items():
        source, expected = SOURCES[name]
        actual = digest(path)
        if actual != expected:
            raise ValueError(f"{name}: SHA-256 {actual} differs from pin {expected}")
        evidence[name] = {"url": source, "sha256": actual, "bytes": path.stat().st_size}
    return evidence


def stage_listings(archive_path, table_path):
    with tarfile.open(archive_path) as archive, table_path.open("w", newline="") as table:
        writer = csv.writer(table)
        writer.writerow(("product_id", "storefront", "country", "image_id", "alternate_ids"))
        shards = sorted(
            item for item in archive.getnames()
            if item.startswith("listings/metadata/listings_") and item.endswith(".json.gz")
        )
        if len(shards) != 16:
            raise ValueError(f"Expected 16 ABO listings shards, got {len(shards)}")
        for shard in shards:
            with archive.extractfile(shard) as compressed, gzip.GzipFile(fileobj=compressed) as stream:
                for line in stream:
                    listing = json.loads(line)
                    writer.writerow((
                        listing["item_id"], listing["domain_name"], listing["country"],
                        listing.get("main_image_id"), json.dumps(listing.get("other_image_id") or []),
                    ))


def rows(connection, sql):
    result = connection.execute(sql)
    columns = [column[0] for column in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def load_data(connection, listings, images, esci):
    connection.execute("""
        CREATE TABLE listings AS
        SELECT product_id, storefront, country, image_id, alternate_ids::JSON::VARCHAR[] AS alternate_ids
        FROM read_csv(?, all_varchar = true, header = true);
    """, [str(listings)])
    connection.execute("""
        CREATE TABLE images AS
        SELECT image_id, height::INTEGER AS height, width::INTEGER AS width, path
        FROM read_csv(?, all_varchar = true, header = true);
    """, [str(images)])
    connection.execute("CREATE TABLE storefronts(locale VARCHAR PRIMARY KEY, storefront VARCHAR UNIQUE)")
    connection.executemany("INSERT INTO storefronts VALUES (?, ?)", STOREFRONTS.items())
    connection.execute("""
        CREATE TABLE judged AS
        SELECT example_id, query_id, split, product_locale AS locale, product_id, esci_label AS label
        FROM read_parquet(?) WHERE small_version = 1;
    """, [str(esci)])
    integrity = rows(connection, """
        SELECT
            (SELECT count(*) FROM listings) AS listings,
            (SELECT count(DISTINCT (storefront, product_id)) FROM listings) AS unique_listings,
            (SELECT count(*) FROM images) AS image_rows,
            (SELECT count(DISTINCT image_id) FROM images) AS unique_image_ids,
            (SELECT count(*) FROM judged) AS judged_rows,
            (SELECT count(DISTINCT example_id) FROM judged) AS unique_examples,
            (SELECT count(DISTINCT (locale, query_id, product_id)) FROM judged) AS unique_judgments,
            (SELECT count(DISTINCT (locale, query_id)) FROM judged) AS query_locale_keys,
            (SELECT count(DISTINCT (locale, query_id, split)) FROM judged) AS query_split_locale_keys,
            (SELECT count(*) FROM judged
             WHERE locale IS NULL OR query_id IS NULL OR product_id IS NULL OR label IS NULL
                OR split IS NULL OR split NOT IN ('train', 'test') OR label NOT IN ('E','S','C','I')
                OR locale NOT IN (SELECT locale FROM storefronts)) AS invalid_judgments,
            (SELECT count(*) FROM listings JOIN storefronts USING (storefront)
             WHERE lower(country) IS DISTINCT FROM locale) AS mapped_listings_country_conflicts;
    """)[0]
    keys_match = (
        integrity["listings"] == integrity["unique_listings"]
        and integrity["image_rows"] == integrity["unique_image_ids"]
        and integrity["judged_rows"] == integrity["unique_examples"] == integrity["unique_judgments"]
        and integrity["query_locale_keys"] == integrity["query_split_locale_keys"]
        and integrity["invalid_judgments"] == integrity["mapped_listings_country_conflicts"] == 0
    )
    if not keys_match:
        raise ValueError(f"Input integrity check failed: {integrity}")
    return integrity


def compute_overlap(connection):
    connection.execute("""
        CREATE TABLE indexed_images AS
        SELECT image_id FROM images
        WHERE width > 0 AND height > 0 AND length(path) > 0;

        CREATE TABLE indexed_alternates AS
        SELECT DISTINCT listing.storefront, listing.product_id
        FROM listings listing, unnest(listing.alternate_ids) AS alternate(image_id)
        WHERE alternate.image_id IN (SELECT image_id FROM indexed_images);

        CREATE TABLE overlap AS
        SELECT j.*,
            listing.product_id IS NOT NULL AS abo_listing,
            image.image_id IS NOT NULL AS indexed_main,
            image.image_id IS NOT NULL OR alternate.product_id IS NOT NULL AS indexed_photo,
            EXISTS (
                SELECT 1 FROM listings identity_only WHERE identity_only.product_id = j.product_id
            ) AS asin_in_any_storefront,
            EXISTS (
                SELECT 1 FROM listings country_only
                WHERE country_only.product_id = j.product_id AND lower(country_only.country) = j.locale
            ) AS asin_in_same_country
        FROM judged j
        JOIN storefronts s ON j.locale = s.locale
        LEFT JOIN listings listing ON j.product_id = listing.product_id AND s.storefront = listing.storefront
        LEFT JOIN indexed_images image ON listing.image_id = image.image_id
        LEFT JOIN indexed_alternates alternate ON listing.product_id = alternate.product_id
            AND listing.storefront = alternate.storefront;

        CREATE TABLE queries AS
        SELECT locale, split, query_id,
            count(*) AS judged, count_if(abo_listing) AS abo_listings,
            count_if(indexed_main) AS indexed_main_images, count_if(indexed_photo) AS indexed_photos,
            count(DISTINCT label) FILTER (indexed_photo) AS indexed_labels,
            count_if(indexed_photo AND label = 'E') AS indexed_exact,
            count_if(indexed_photo AND label = 'S') AS indexed_substitute,
            count_if(indexed_photo AND label = 'C') AS indexed_complement,
            count_if(indexed_photo AND label = 'I') AS indexed_irrelevant
        FROM overlap
        GROUP BY locale, split, query_id;
    """)
    integrity = rows(connection, """
        SELECT (SELECT count(*) FROM overlap) AS joined_rows,
            (SELECT sum(judged) FROM queries) AS summed_query_candidates,
            (SELECT count(*) FROM queries) AS joined_queries,
            (SELECT count(*) FROM overlap WHERE indexed_main AND NOT indexed_photo
                OR indexed_photo AND NOT abo_listing
                OR abo_listing AND NOT asin_in_same_country
                OR asin_in_same_country AND NOT asin_in_any_storefront) AS containment_errors;
    """)[0]
    return integrity


def summarize(connection):
    pair_counts = rows(connection, """
        SELECT coalesce(locale,'all') AS locale, coalesce(split,'all') AS split,
            count(*) AS judged_pairs, count_if(abo_listing) AS abo_listed_pairs,
            count_if(indexed_main) AS indexed_main_pairs, count_if(indexed_photo) AS indexed_photo_pairs,
            count_if(asin_in_same_country) AS same_country_pairs,
            count_if(asin_in_any_storefront) AS unqualified_asin_pairs,
            count(DISTINCT (locale, product_id)) AS unique_judged_products,
            count(DISTINCT (locale, product_id)) FILTER (abo_listing) AS unique_abo_listings,
            count(DISTINCT (locale, product_id)) FILTER (indexed_main) AS unique_indexed_main_products,
            count(DISTINCT (locale, product_id)) FILTER (indexed_photo) AS unique_indexed_photo_products
        FROM overlap GROUP BY CUBE (locale, split)
        ORDER BY 1, 2;
    """)
    query_counts = rows(connection, """
        SELECT coalesce(locale,'all') AS locale, coalesce(split,'all') AS split,
            count(*) AS total_queries, count_if(abo_listings > 0) AS queries_with_abo_listing,
            count_if(indexed_main_images > 0) AS queries_with_indexed_main,
            count_if(indexed_photos = 0) AS queries_without_indexed_photo,
            count_if(indexed_photos >= 1) AS queries_with_indexed_photo,
            count_if(indexed_photos >= 2) AS queries_with_two_indexed_photos,
            count_if(indexed_photos >= 5) AS queries_with_five_indexed_photos,
            count_if(indexed_photos >= 10) AS queries_with_ten_indexed_photos,
            count_if(indexed_photos = judged) AS fully_photo_indexed_queries,
            count_if(indexed_labels >= 2) AS queries_with_two_indexed_labels,
            count_if((indexed_exact + indexed_substitute > 0) AND (indexed_complement + indexed_irrelevant > 0))
                AS queries_with_indexed_es_and_ci,
            count_if(indexed_exact > 0 AND indexed_irrelevant > 0) AS queries_with_indexed_e_and_i,
            max(indexed_photos) AS max_indexed_photos_per_query
        FROM queries GROUP BY CUBE (locale, split)
        ORDER BY 1, 2;
    """)
    best_covered_queries = rows(connection, """
        SELECT * FROM queries
        WHERE indexed_photos > 0
        ORDER BY indexed_photos DESC, indexed_labels DESC, locale, split, query_id LIMIT 10;
    """)
    return pair_counts, query_counts, best_covered_queries


def save_query_counts(connection, csv_path, destination):
    connection.execute("""
        COPY (SELECT * FROM queries ORDER BY locale, split, query_id)
        TO ? (HEADER, FORMAT CSV);
    """, [str(csv_path)])
    with csv_path.open("rb") as source, destination.open("wb") as output:
        with gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as compressed:
            shutil.copyfileobj(source, compressed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listings", type=Path, required=True, help="Official abo-listings.tar")
    parser.add_argument("--images", type=Path, required=True, help="Official images.csv.gz")
    parser.add_argument("--esci", type=Path, required=True, help="Pinned examples parquet")
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    args = parser.parse_args()

    start = time.perf_counter()
    sources = check_sources({"abo_listings": args.listings, "abo_image_index": args.images, "esci_examples": args.esci})
    script_hash = digest(Path(__file__))
    run_basis = [script_hash, *(source["sha256"] for source in sources.values()), duckdb.__version__]
    run_id = "hack181-overlap-" + hashlib.sha256("|".join(run_basis).encode()).hexdigest()[:12]
    args.out.mkdir(parents=True, exist_ok=True)
    query_path = args.out / "overlap-queries.csv.gz"
    with tempfile.TemporaryDirectory(prefix="hack181-overlap-") as tmp, duckdb.connect(config={"threads": "2"}) as connection:
        listings_path = Path(tmp) / "listings.csv"
        stage_listings(args.listings, listings_path)
        checks = load_data(connection, listings_path, args.images, args.esci)
        checks.update(compute_overlap(connection))
        if (checks["joined_rows"] != checks["judged_rows"]
                or checks["summed_query_candidates"] != checks["judged_rows"]
                or checks["joined_queries"] != checks["query_split_locale_keys"]
                or checks["containment_errors"]):
            raise ValueError(f"Join integrity check failed: {checks}")
        pair_counts, query_counts, best_queries = summarize(connection)
        save_query_counts(connection, Path(tmp) / "queries.csv", query_path)
    report = {
        "run_id": run_id,
        "environment": {
            "execution": "local",
            "system": platform.system(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
            "archil_calls": 0,
            "archil_cost_usd": 0,
            "elapsed_seconds": round(time.perf_counter() - start, 3),
        },
        "script_sha256": script_hash,
        "sources": sources,
        "esci_revision": ESCI_REVISION,
        "subset": "ESCI Task 1, small_version = 1, published train and test splits",
        "storefronts_by_esci_locale": STOREFRONTS,
        "photo_definition": "ABO main or alternate image ID with positive dimensions and a path in the published image index",
        "photos_opened_by_this_probe": 0,
        "query_key": ["locale", "split", "query_id"],
        "product_key": ["locale", "product_id"],
        "integrity_checks": checks,
        "pair_and_product_counts": pair_counts,
        "query_counts": query_counts,
        "most_photo_indexed_queries": best_queries,
        "per_query_counts": {"file": query_path.name, "sha256": digest(query_path)},
    }
    (args.out / "overlap.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run_id)


if __name__ == "__main__":
    main()
