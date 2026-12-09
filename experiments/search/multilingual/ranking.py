"""Lexical recipes and training-only corpus statistics for US, ES and JP."""

from collections import Counter
import math
from pathlib import Path
import re
import sys
import unicodedata

sys.path.append(str(Path(__file__).resolve().parents[1]))
import benchmark as legacy


LOCALES = ("us", "es", "jp")
INITIAL = {"tokenizers": dict.fromkeys(LOCALES, "legacy"), "attribute_weight": 1.0}
HYPOTHESES = ("es_accents", "jp_bigrams", "half_attributes", "jp_trigrams")
GAINS = legacy.GAINS
SPANISH = str.maketrans("áéíóúü", "aeiouu")
JAPANESE = re.compile(r"([々〆\u3041-\u309f\u30a1-\u30fa\u30fc-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]+)")


def tokens(text, mode):
    if mode == "legacy":
        return legacy.tokens(text)
    if mode == "es_accents":
        return legacy.tokens(unicodedata.normalize("NFC", text.casefold()).translate(SPANISH))
    if mode not in {"jp_bigrams", "jp_trigrams"}:
        raise ValueError(f"unknown tokenizer {mode}")
    parts = JAPANESE.split(unicodedata.normalize("NFKC", text).casefold())
    terms = []
    for latin in parts[::2]:
        terms.extend(legacy.tokens(latin))
    max_size = 3 if mode == "jp_trigrams" else 2
    for phrase in parts[1::2]:
        for size in range(1, max_size + 1):
            terms.extend(phrase[index:index + size] for index in range(len(phrase) - size + 1))
    return terms


def candidate(base, hypothesis):
    recipe = {"tokenizers": dict(base["tokenizers"]), "attribute_weight": base["attribute_weight"]}
    if hypothesis == "es_accents":
        recipe["tokenizers"]["es"] = hypothesis
    elif hypothesis in {"jp_bigrams", "jp_trigrams"}:
        recipe["tokenizers"]["jp"] = hypothesis
    elif hypothesis == "half_attributes":
        recipe["attribute_weight"] = 0.5
    else:
        raise ValueError(hypothesis)
    return recipe


def features(variant, product, mode):
    text = " ".join(product[field] for field in legacy.FIELDS[variant])
    return tokens(text, mode)


def fit(queries, recipe, variants):
    products = {locale: {} for locale in LOCALES}
    for query in queries:
        inventory = products[query["locale"]]
        for product in query["products"]:
            inventory[product["product_id"]] = product
    stats = {}
    for locale, inventory in products.items():
        mode = recipe["tokenizers"][locale]
        stats[locale] = {}
        for variant in variants:
            total_length = 0
            frequencies = Counter()
            for product in inventory.values():
                terms = features(variant, product, mode)
                total_length += len(terms)
                frequencies.update(set(terms))
            stats[locale][variant] = [len(inventory), total_length / len(inventory), dict(frequencies)]
    return stats


def term_scores(query_terms, products, mode, variant, stats):
    count, average_length, frequencies = stats[variant]
    idf = {
        term: math.log1p((count - frequencies.get(term, 0) + 0.5) / (frequencies.get(term, 0) + 0.5))
        for term in query_terms
    }
    scores = []
    for product in products:
        terms = features(variant, product, mode)
        occurrences = Counter(terms)
        length_scale = legacy.K1 * (1 - legacy.B + legacy.B * len(terms) / average_length)
        score = 0.0
        for term in query_terms:
            hits = occurrences[term]
            if hits:
                score += idf[term] * hits * (legacy.K1 + 1) / (hits + length_scale)
        scores.append(score)
    return scores


def rank(query, recipe, stats, variant="attributes"):
    locale = query["locale"]
    mode = recipe["tokenizers"][locale]
    terms = sorted(set(tokens(query["query"], mode)))
    products = query["products"]
    weight = recipe["attribute_weight"]
    if mode == "legacy" and (variant == "baseline" or weight == 1.0):
        return legacy.rank(terms, products, variant, stats[locale][variant])
    scores = term_scores(terms, products, mode, variant, stats[locale])
    if variant == "attributes" and weight != 1.0:
        title_scores = term_scores(terms, products, mode, "baseline", stats[locale])
        scores = [weight * attrs + (1 - weight) * title for attrs, title in zip(scores, title_scores)]
    order = sorted(zip(scores, products), key=lambda pair: (-round(pair[0], 10), pair[1]["product_id"]))
    return [product for _, product in order[:legacy.CUTOFF]]


def normalized_gain(top, candidates):
    ideal = legacy.dcg(sorted((GAINS[product["label"]] for product in candidates), reverse=True))
    if ideal <= 0:
        raise ValueError("zero ideal gain")
    return round(legacy.dcg(GAINS[product["label"]] for product in top) / ideal, 12)


def check_tokenizers():
    assert tokens("CAFÉ pingüino niño", "es_accents") == ["cafe", "pinguino", "niño"]
    assert tokens("Café", "es_accents") == ["cafe"]
    assert "nino" not in tokens("niño", "es_accents")
    assert tokens("青いソファ", "jp_bigrams") == [
        "青", "い", "ソ", "フ", "ァ", "青い", "いソ", "ソフ", "ファ"
    ]
    assert tokens("ＵＳＢ-C充電器30Ｗ", "jp_bigrams") == [
        "usb", "c", "30w", "充", "電", "器", "充電", "電器"
    ]
    assert "充電器" in tokens("ＵＳＢ-C充電器", "jp_trigrams")
    assert "電器ソ" not in tokens("充電器・ソファ", "jp_trigrams")
