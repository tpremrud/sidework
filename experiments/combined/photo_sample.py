"""Build the HACK-181 photo sample from pinned ABO data and thumbnail bytes."""

import argparse
import csv
import gzip
import hashlib
import html
import io
import json
import re
import shutil
import tarfile
import urllib.request
from pathlib import Path

from PIL import Image, __version__ as pillow_version


ROOT = "https://amazon-berkeley-objects.s3.amazonaws.com"
SOURCE = ROOT + "/index.html"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
BUILDERS = (
    "Matthieu Guillaumin, Thomas Dideriksen, Kenan Deng, Himanshu Arora, "
    "Arnab Dhua, Xi (Brian) Zhang and Tomas Yago-Vicente (Amazon.com), "
    "and Jasmine Collins, Shubham Goel and Jitendra Malik (UC Berkeley)"
)
INPUTS = {
    "abo-listings.tar": (
        ROOT + "/archives/abo-listings.tar",
        "b7f7ceacb328fa5ab6e143b88e1f948443a877cfc95b67ff09c8ebabd50644e3",
    ),
    "images.csv.gz": (
        ROOT + "/images/metadata/images.csv.gz",
        "915263ef354d7a5d3503e899e610082f510c0011cccd5b4dc4f4c5efa86ef539",
    ),
}
ITEM_IDS = (
    "B075X4QMX3", "B07HZ5RT6C", "B07QBMQ4K3", "B071J7Q6KB",
    "B07QCMBKTN", "B074KLN3HW", "B0845WFQBP", "B07BWK7K1Z", "B000ETTLVG",
)
THUMBNAIL_SHA256 = {
    "814aS-KaUBL": "af7c5d6d5f122dab0364460255729c4ab218bb17e98191dd9d96860b907fadd3",
    "71tSO-fyn5L": "3bb82dd06fab8ade119e94ed00cc660843fc2b10dd48838c74778bb5de5651dc",
    "91VNIihycdL": "89b588b625290792587b07b5ef5fcc0d242303b73c8470d3c57814aac50cd2e6",
    "914yVADx0kL": "c7be58178c492e42747ca2ff9aec089bae1cf10395e5eaa9f2fd73b95c40cbbf",
    "812Yl0XWszL": "4e5c9ac4b53428519c739118b4fb9ac0ced3028d06fb646fa16cf5e9ab0be8f4",
    "91F65Wx0JVL": "3bd26ed40b4163565b3b6f283d4e9b21b9ccc9836feab2fb9b85d8cd6076226c",
    "91QandAX71L": "287f278da3cdc8667479b5cb6794c8eeab46f2d4b29a554e26ba237531ddeb59",
    "A1r2Wok1D-L": "3524cd2a1cba5a16f3361aa95a07e4fd50fe2165d5d2045d6f9cb44dbcf1383f",
}


def load_listings(archive):
    selected = {}
    with tarfile.open(archive) as bundle:
        for member in bundle:
            if not re.fullmatch(r"listings/metadata/listings_[0-9a-f]\.json\.gz", member.name):
                continue
            with gzip.GzipFile(fileobj=bundle.extractfile(member)) as rows:
                for line in rows:
                    row = json.loads(line)
                    item_id = row["item_id"]
                    if row["domain_name"] == "amazon.com" and item_id in ITEM_IDS:
                        if row["country"] != "US" or item_id in selected:
                            raise ValueError(f"Unexpected storefront or duplicate listing: {item_id}")
                        selected[item_id] = (member.name, row)
    return [selected[item_id] for item_id in ITEM_IDS]


def load_index(path, image_ids):
    selected = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as compressed:
        for row in csv.DictReader(compressed):
            image_id = row["image_id"]
            if image_id in image_ids:
                if image_id in selected or not re.fullmatch(r"[0-9a-f]{2}/[0-9a-f]{8}\.(jpg|png)", row["path"]):
                    raise ValueError(f"Unexpected path or duplicate image ID: {image_id}")
                selected[image_id] = row
    return selected


def load_thumbnail(image, cache, fetch):
    image_id = image["image_id"]
    path = image["path"]
    url = f"{ROOT}/images/small/{path}"
    filename = Path(path).name
    cached_path = cache / filename
    retrieve = fetch and not cached_path.exists()
    if retrieve:
        with urllib.request.urlopen(url, timeout=15) as response:
            data = response.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError(f"Thumbnail exceeds size budget: {url}")
    else:
        data = cached_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != THUMBNAIL_SHA256[image_id]:
        raise ValueError(f"Thumbnail digest mismatch: {image_id}")
    with Image.open(io.BytesIO(data)) as decoded:
        decoded.load()
        width, height = decoded.size
        expected_format = "JPEG" if filename.endswith(".jpg") else "PNG"
        if decoded.format != expected_format or max(width, height) > 256:
            raise ValueError(f"Unexpected thumbnail format or dimensions: {filename}")
    if retrieve:
        cache.mkdir(parents=True, exist_ok=True)
        cached_path.write_bytes(data)
    record = {
        "image_id": image_id,
        "path": f"images/{filename}",
        "source_url": url,
        "width_px": width,
        "height_px": height,
        "original_width_px": int(image["width"]),
        "original_height_px": int(image["height"]),
        "bytes": len(data),
        "sha256": digest,
    }
    return record, cached_path


def render_sheet(manifest, template):
    cards = []
    for product in manifest["products"]:
        title = html.escape(product["title"])
        image = product["image"]
        if image:
            path = image["path"]
            width, height = image["width_px"], image["height_px"]
            media = (
                f'<a class="photo" href="{path}" aria-label="Open thumbnail for {title}">'
                f'<img src="{path}" width="{width}" height="{height}" alt="{title}"></a>'
            )
            metadata = f'{html.escape(image["image_id"])} · {width} × {height} px · Amazon.com'
        else:
            media = '<div class="photo missing">No photo in ABO</div>'
            metadata = "The listing has neither a main nor an alternate image ID."
        cards.append(
            f'<article>{media}<h2>{title}</h2>'
            f'<p class="id">{product["domain"]} / {product["item_id"]}</p>'
            f'<p>{metadata}</p></article>'
        )
    photo_count = manifest["coverage"]["decoded_thumbnails"]
    total = manifest["coverage"]["selected_listings"]
    return (template.replace("{{COVERAGE}}", f"{photo_count} of {total}")
            .replace("{{CARDS}}", "\n".join(cards))
            .replace("{{BUILDERS}}", html.escape(BUILDERS)))


def build(inputs, output, fetch):
    source_files = {}
    for filename, (url, expected) in INPUTS.items():
        path = inputs / filename
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Unrecognized ABO source digest for {path}: {actual}")
        source_files[filename] = {"source_url": url, "sha256": actual, "bytes": path.stat().st_size}

    listings = load_listings(inputs / "abo-listings.tar")
    image_ids = {row["main_image_id"] for _, row in listings if row.get("main_image_id")}
    index = load_index(inputs / "images.csv.gz", image_ids)
    products = []
    available = []
    raw_listings = []
    for member, row in listings:
        title = next(item["value"] for item in row["item_name"] if item["language_tag"] == "en_US")
        image_id = row.get("main_image_id")
        image = None
        if image_id:
            image, cached_path = load_thumbnail(index[image_id], inputs / "thumbs", fetch)
            available.append((cached_path, image["path"]))
        elif row.get("other_image_id"):
            raise ValueError(f'Unexpected alternate photo for {row["item_id"]}')
        products.append({
            "item_id": row["item_id"],
            "domain": row["domain_name"],
            "locale": "us",
            "title": html.unescape(title),
            "title_language": "en_US",
            "listing_archive_member": member,
            "listing_dimensions": row.get("item_dimensions"),
            "image_status": "decoded" if image else "no_image_ids",
            "image": image,
        })
        raw_listings.append({"archive_member": member, "listing": row})

    identity = json.dumps([source_files, products], sort_keys=True).encode()
    manifest = {
        "schema_version": 1,
        "run_id": "abo-photo-" + hashlib.sha256(identity).hexdigest()[:16],
        "dataset": "Amazon Berkeley Objects",
        "source_url": SOURCE,
        "inputs": source_files,
        "pillow_version": pillow_version,
        "attribution": {
            "credit": "Amazon.com",
            "dataset_builders": BUILDERS,
            "source": SOURCE + "#attribution",
            "license": "CC BY 4.0",
            "license_url": LICENSE,
            "image_changes": "Publisher downscaled thumbnails. Sample files preserve publisher bytes.",
        },
        "coverage": {
            "scope": "Curated US furniture sample and one genuine missing-photo case",
            "selected_listings": len(products),
            "main_image_ids": len(image_ids),
            "indexed_main_images": len(index),
            "decoded_thumbnails": len(available),
        },
        "products": products,
    }
    template = Path(__file__).with_name("sheet-template.html").read_text(encoding="utf-8")
    page = render_sheet(manifest, template)
    output.mkdir(parents=True)
    (output / "images").mkdir()
    for cached_path, path in available:
        shutil.copyfile(cached_path, output / path)
    (output / "index.html").write_text(page, encoding="utf-8")
    (output / "listing-evidence.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in raw_listings),
        encoding="utf-8",
    )
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"run_id": manifest["run_id"], "coverage": manifest["coverage"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path, help="New directory for the sheet and manifest")
    parser.add_argument("--fetch", action="store_true", help="Fetch missing publisher thumbnails")
    args = parser.parse_args()
    build(args.inputs, args.output, args.fetch)
