"""Product names as they are on receipts and in the shop, made comparable."""

from __future__ import annotations

import re
import unicodedata

# Words that say nothing about what a product is
_NOISE = frozenset({"ah", "bonus", "de", "het", "een", "en", "van", "met", "per", "stuk", "stuks", "st", "pak", "zak"})
# Sizes and counts: 500g, 1,5l, 6x, 12st, 0.33cl
_SIZE = re.compile(r"\b\d+([.,]\d+)?\s*(x|g|gr|gram|kg|ml|cl|l|ltr|liter|st|stuks)?\b")
_NON_WORD = re.compile(r"[^a-z0-9 ]+")
# A discount line names a product with one of its words of at least this length, or starts like the product
_DISCOUNT_WORD = 5
_DISCOUNT_PREFIX = 6


def product_key(name: str) -> str:
    """A key that is the same for the same product, however the receipt or the shop writes it.

    'AH Scharrel eieren M 10 st' and 'AH SCHARREL EIEREN M' both become 'eieren scharrel'.
    """
    return " ".join(sorted(product_words(name)))


def product_words(name: str) -> frozenset[str]:
    """The words of a name that say what the product is: lower case, no accents, sizes or filler words."""
    cleaned = _NON_WORD.sub(" ", _SIZE.sub(" ", _folded(name)))
    return frozenset(word for word in cleaned.split() if len(word) > 1 and word not in _NOISE)


def names_discount(product: str, discount: str) -> bool:
    """Whether a discount line of a receipt is about a product line.

    The receipt writes discounts squeezed into 12 letters: 'UNOXRAGOUT' for 'UNOX RAGOUT', 'JOHMA175GRAM' for
    'JOHMA SALADE', 'KATBAKKORREL' for 'KATBAKVULLNG', 'ALLENESTLEMI' for 'NESTLE MINI'.
    """
    squeezed = _squeezed(discount).removeprefix("alle")
    if any(len(word) >= _DISCOUNT_WORD and word in squeezed for word in product_words(product)):
        return True
    name = _squeezed(" ".join(word for word in _folded(product).split() if word not in _NOISE))
    return len(name) >= _DISCOUNT_PREFIX and squeezed[:_DISCOUNT_PREFIX] == name[:_DISCOUNT_PREFIX]


def _folded(name: str) -> str:
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()


def _squeezed(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _folded(name))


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
