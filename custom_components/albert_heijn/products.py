"""Product names as they are on receipts and in the shop, made comparable."""

from __future__ import annotations

import re
import unicodedata

# Words that say nothing about what a product is
_NOISE = frozenset(
    {"ah", "alle", "bonus", "de", "het", "een", "en", "van", "met", "per", "stuk", "stuks", "st", "pak", "zak"}
)
# Sizes and counts: 500g, 1,5l, 6x, 12st, 0.33cl
_SIZE = re.compile(r"\b\d+([.,]\d+)?\s*(x|g|gr|gram|kg|ml|cl|l|ltr|liter|st|stuks)?\b")
_NON_WORD = re.compile(r"[^a-z0-9 ]+")
# A discount line names a product with one of its words of at least this length, or starts like the product
_DISCOUNT_WORD = 5
_DISCOUNT_PREFIX = 6
# Shorter words are not read as abbreviations: 'br' could be anything
_ABBREVIATION_MIN = 3
# Compound words: each part has at least this many letters, and a match through them scores this
_COMPOUND_PART = 3
_COMPOUND_SCORE = 0.8
# What a title word the receipt line does not name costs in receipt_match
_UNNAMED_TITLE_WORD = 0.05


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


def abbreviates(short: str, word: str) -> bool:
    """Whether a receipt writes `word` as `short`: 'waldk' for 'waldkorn', 'vullng' for 'vulling', 'bol' for 'bollen'.

    The short form keeps the first letter and the order of the letters, and leaves letters out.
    """
    if len(short) < _ABBREVIATION_MIN or short[0] != word[0]:
        return False
    letters = iter(word)
    return all(letter in letters for letter in short)


def receipt_match(receipt: frozenset[str], title: frozenset[str]) -> float:
    """How well a product title fits the words of a receipt line, from 0 (not) to 1 (word for word).

    Every word of the line must be in the title, written out or abbreviated. Words of two letters are hints only.
    Each title word the line does not name costs a little, so 'witte bollen' fits 'witte bollen 6st' better than
    'biologisch witte landbollen'.
    """
    required = [word for word in receipt if len(word) >= _ABBREVIATION_MIN] or list(receipt)
    if not required or not title:
        return 0.0
    named: set[str] = set()
    quality = 0.0
    for word in required:
        best, best_words = 0.0, ()
        for candidate in title:
            if candidate == word:
                score = 1.0
            elif abbreviates(word, candidate) or abbreviates(candidate, word):
                score = min(len(word), len(candidate)) / max(len(word), len(candidate))
            elif len(word) >= _COMPOUND_PART and candidate.endswith(word):
                # 'eieren' of 'scharreleieren'
                score = _COMPOUND_SCORE
            else:
                continue
            if score > best:
                best, best_words = score, (candidate,)
        compound = _compound(word, title) if best < _COMPOUND_SCORE else ()
        if compound:
            best, best_words = _COMPOUND_SCORE, compound
        if not best_words:
            return 0.0
        named.update(best_words)
        quality += best
    # A short word that starts a title word ('ma' of 'JOHMA KIP MA' for 'mango') tells similar titles apart
    hints = [word for word in receipt if len(word) < _ABBREVIATION_MIN]
    hinted = {candidate for word in hints for candidate in title - named if candidate.startswith(word)}
    return max(0.0, quality / len(required) - _UNNAMED_TITLE_WORD * len(title - named - hinted))


def _compound(word: str, title: frozenset[str]) -> tuple[str, ...]:
    """Two title words the receipt writes as one: 'pitabroodjes' for 'pita broodjes', 'hamburgerbr' for 'hamburger
    broodjes'. The second may be abbreviated."""
    for first in title:
        rest = word.removeprefix(first)
        if len(first) < _COMPOUND_PART or rest == word or not rest:
            continue
        for second in title - {first}:
            if second.startswith(rest) or abbreviates(rest, second):
                return (first, second)
    return ()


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
