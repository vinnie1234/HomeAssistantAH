"""Product names as they are on receipts and in the shop, made comparable."""

from __future__ import annotations

import re
import unicodedata

# Words that say nothing about what a product is
_NOISE = frozenset({"ah", "bonus", "de", "het", "een", "en", "van", "met", "per", "stuk", "stuks", "st", "pak", "zak"})
# Sizes and counts: 500g, 1,5l, 6x, 12st, 0.33cl
_SIZE = re.compile(r"\b\d+([.,]\d+)?\s*(x|g|gr|gram|kg|ml|cl|l|ltr|liter|st|stuks)?\b")
_NON_WORD = re.compile(r"[^a-z0-9 ]+")


def product_key(name: str) -> str:
    """A key that is the same for the same product, however the receipt or the shop writes it.

    'AH Scharrel eieren M 10 st' and 'AH SCHARREL EIEREN M' both become 'eieren scharrel'.
    """
    return " ".join(sorted(product_words(name)))


def product_words(name: str) -> frozenset[str]:
    """The words of a name that say what the product is: lower case, no accents, sizes or filler words."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    cleaned = _NON_WORD.sub(" ", _SIZE.sub(" ", folded))
    return frozenset(word for word in cleaned.split() if len(word) > 1 and word not in _NOISE)


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    """How much two sets of product words overlap, from 0 (nothing) to 1 (the same)."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def coverage(product: frozenset[str], offer: frozenset[str]) -> float:
    """Which share of a product's words an offer names.

    'eieren scharrel' is fully covered by the offer 'Alle AH eieren scharrel'.
    """
    if not product:
        return 0.0
    return len(product & offer) / len(product)
