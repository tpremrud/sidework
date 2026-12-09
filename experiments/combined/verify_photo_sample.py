"""Verify the published ABO sample against its pinned listing and image index."""

import argparse
import csv
import gzip
import hashlib
import html
import io
import json
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory

from PIL import Image, __version__ as pillow_version


def require(condition, message):
    if not condition:
        raise ValueError(message)


class SheetImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            self.images.append(dict(attrs))


def verify_thumbnail(sample, image):
    target = sample / image["path"]
    try:
        data = target.read_bytes()
    except FileNotFoundError as exc:
        raise ValueError(f"Missing thumbnail: {image['path']}") from exc
    require(hashlib.sha256(data).hexdigest() == image["sha256"],
            f"Thumbnail digest mismatch: {image['path']}")
    require(len(data) == image["bytes"], f"Thumbnail size mismatch: {image['path']}")
    with Image.open(io.BytesIO(data)) as decoded:
        decoded.load()
        pixels = (image["width_px"], image["height_px"])
        require(decoded.size == pixels and max(pixels) <= 256,
                f"Thumbnail dimensions mismatch: {image['path']}")


def verify_sample(sample, sources, manifest_sha256):
    payload = (sample / "manifest.json").read_bytes()
    manifest_digest = hashlib.sha256(payload).hexdigest()
    if manifest_sha256:
        require(manifest_digest == manifest_sha256, "Published manifest digest mismatch")
    manifest = json.loads(payload)
    require(manifest["schema_version"] == 1, "Expected sample manifest version 1")
    require(manifest["attribution"]["credit"] == "Amazon.com"
            and manifest["attribution"]["license_url"] == "https://creativecommons.org/licenses/by/4.0/",
            "Expected Amazon.com attribution and CC BY 4.0 license")

    for filename in ("abo-listings.tar", "images.csv.gz"):
        with (sources / filename).open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        require(digest == manifest["inputs"][filename]["sha256"], f"Source digest mismatch: {filename}")

    products = manifest["products"]
    identities_by_member = defaultdict(set)
    for product in products:
        require(product["domain"] == "amazon.com" and product["locale"] == "us",
                "Expected a US Amazon retail listing")
        identities_by_member[product["listing_archive_member"]].add(product["item_id"])
    selected = {}
    with tarfile.open(sources / "abo-listings.tar") as archive:
        for member, identities in identities_by_member.items():
            with gzip.GzipFile(fileobj=archive.extractfile(member)) as rows:
                for line in rows:
                    row = json.loads(line)
                    item_id = row["item_id"]
                    if item_id in identities and row["domain_name"] == "amazon.com":
                        require(item_id not in selected, f"Duplicate source listing: {item_id}")
                        selected[item_id] = {"archive_member": member, "listing": row}
    raw_evidence = [json.loads(line) for line in
                    (sample / "listing-evidence.jsonl").read_text().splitlines()]
    require(raw_evidence == [selected[p["item_id"]] for p in products],
            "Listing evidence differs from source archive")

    images = [product["image"] for product in products if product["image"] is not None]
    image_ids = {image["image_id"] for image in images}
    with gzip.open(sources / "images.csv.gz", "rt", encoding="utf-8", newline="") as source:
        indexed = {row["image_id"]: row for row in csv.DictReader(source)
                   if row["image_id"] in image_ids}
    missing_photo_ids = []
    for product in products:
        item_id = product["item_id"]
        row = selected[item_id]["listing"]
        titles = {html.unescape(v["value"]) for v in row["item_name"] if v["language_tag"] == "en_US"}
        require(row["country"] == "US" and product["title_language"] == "en_US"
                and product["title"] in titles, f"Source title or country mismatch: {item_id}")
        require(product["listing_dimensions"] == row.get("item_dimensions"),
                f"Source listing dimensions mismatch: {item_id}")
        image = product["image"]
        if image is None:
            require(not row.get("main_image_id") and not row.get("other_image_id")
                    and product["image_status"] == "no_image_ids",
                    f"Incorrect missing-photo label: {item_id}")
            missing_photo_ids.append(item_id)
            continue
        require(product["image_status"] == "decoded" and image["image_id"] == row["main_image_id"],
                f"Main image ID mismatch: {item_id}")
        index = indexed[image["image_id"]]
        require(image["path"] == "images/" + Path(index["path"]).name
                and image["source_url"] == "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
                + index["path"], f"Indexed thumbnail path mismatch: {item_id}")
        require(image["original_width_px"] == int(index["width"])
                and image["original_height_px"] == int(index["height"]),
                f"Indexed original dimensions mismatch: {item_id}")
        verify_thumbnail(sample, image)

    counts = manifest["coverage"]
    require(len(products) == len(selected) == counts["selected_listings"], "Listing count mismatch")
    require(len(images) == counts["decoded_thumbnails"] and len(indexed) == counts["indexed_main_images"]
            and len(image_ids) == counts["main_image_ids"], "Photo count mismatch")
    sheet = SheetImages()
    sheet.feed((sample / "index.html").read_text())
    expected_images = [(p["image"]["path"], p["title"], str(p["image"]["width_px"]),
                        str(p["image"]["height_px"])) for p in products if p["image"] is not None]
    require([tuple(tag[name] for name in ("src", "alt", "width", "height")) for tag in sheet.images]
            == expected_images, "Sheet thumbnails, labels or dimensions differ from manifest")
    return manifest, {
        "run_id": manifest["run_id"],
        "manifest_sha256": manifest_digest,
        "verified_listings": len(products),
        "verified_thumbnails": len(images),
        "no_image_source_ids": missing_photo_ids,
        "pillow": pillow_version,
    }


def exercise_thumbnail_failures(sample, products):
    photos = [product["image"] for product in products if product["image"] is not None]
    target, substitute = photos[:2]
    pixels = (target["width_px"], target["height_px"])
    substitute_bytes = (sample / substitute["path"]).read_bytes()
    with Image.open(io.BytesIO(substitute_bytes)) as decoded:
        decoded.load()
        require(decoded.format == "JPEG" and decoded.size == pixels,
                "Expected a decodable same-dimension JPEG for the substitution")

    observations = {}
    with TemporaryDirectory(prefix="abo-photo-review-") as scratch:
        case = Path(scratch)
        (case / "images").mkdir()
        copy = case / target["path"]
        shutil.copyfile(sample / target["path"], copy)
        verify_thumbnail(case, target)
        copy.write_bytes(substitute_bytes)
        try:
            verify_thumbnail(case, target)
        except ValueError as error:
            require(str(error).startswith("Thumbnail digest mismatch:"), "Unexpected substitution failure")
            observations["valid_same_dimension_jpeg_rejected"] = str(error)
        else:
            raise ValueError("Incorrectly accepted a substituted thumbnail")
        copy.unlink()
        try:
            verify_thumbnail(case, target)
        except ValueError as error:
            require(str(error).startswith("Missing thumbnail:"), "Unexpected missing-file failure")
            observations["missing_thumbnail_rejected"] = str(error)
        else:
            raise ValueError("Incorrectly accepted a missing thumbnail")
    return observations | {"target_image_id": target["image_id"],
                           "substitute_image_id": substitute["image_id"], "dimensions_px": pixels}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("--manifest-sha256", help="Digest from the separately published receipt")
    parser.add_argument("--exercise-failures", action="store_true")
    args = parser.parse_args()
    manifest, result = verify_sample(args.sample, args.sources, args.manifest_sha256)
    if args.exercise_failures:
        result["adversarial"] = exercise_thumbnail_failures(args.sample, manifest["products"])
    print(json.dumps(result, indent=2))
