"""Product names: the same product however a receipt or an offer writes it."""

from __future__ import annotations

import pytest

from custom_components.albert_heijn.products import coverage, product_key, product_words, similarity


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("AH Scharrel eieren M 10 st", "AH SCHARREL EIEREN M"),
        ("Crème fraîche 200ml", "creme fraiche"),
        ("Coca-Cola Zero 1,5L", "COCA COLA ZERO"),
    ],
)
def test_product_key_is_the_same_for_the_same_product(first: str, second: str) -> None:
    assert product_key(first) == product_key(second)


def test_product_words_drop_sizes_and_filler() -> None:
    assert product_words("AH Halfvolle melk 1,5 liter per stuk") == {"halfvolle", "melk"}


def test_product_key_of_only_filler_is_empty() -> None:
    assert product_key("AH 500 g") == ""


def test_similarity() -> None:
    assert similarity(frozenset({"a", "b"}), frozenset({"a", "b"})) == 1.0
    assert similarity(frozenset({"a", "b"}), frozenset({"b", "c"})) == pytest.approx(1 / 3)
    assert similarity(frozenset(), frozenset({"a"})) == 0.0


def test_coverage_is_the_share_of_the_product_an_offer_names() -> None:
    eggs = product_words("AH Scharrel eieren")
    assert coverage(eggs, product_words("Alle AH scharrel eieren")) == 1.0
    assert coverage(eggs, product_words("AH eieren")) == 0.5
    assert coverage(frozenset(), eggs) == 0.0
