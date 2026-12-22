"""Categories of receipt lines."""

from __future__ import annotations

from dataclasses import replace

from custom_components.albert_heijn.categories import OTHER, build_index, categorize, find_product, top_level
from custom_components.albert_heijn.products import product_key

from .conftest import product

CATALOG = (
    product(1, "AH Scharrel eieren M", "Zuivel, eieren/Eieren"),
    product(2, "Hak Bruine bonen", "Soepen, conserven/Groenteconserven"),
    product(3, "Zonder categorie"),
)


def test_top_level() -> None:
    assert top_level("Zuivel, eieren/Eieren") == "Zuivel, eieren"
    assert top_level("") == OTHER


def test_the_users_choice_wins() -> None:
    index = build_index(CATALOG, {product_key("AH Scharrel eieren"): "Ontbijt"})
    assert categorize("AH SCHARREL EIEREN M", index) == "Ontbijt"


def test_ahs_category_of_a_product_bought_before() -> None:
    index = build_index(CATALOG, {})
    assert categorize("HAK BRUINE BONEN", index) == "Soepen, conserven"


def test_find_product() -> None:
    index = build_index(CATALOG, {})
    assert find_product("AH SCHARREL EIEREN M", index).id == 1
    assert find_product("GOUDSE KAAS", index) is None


def test_a_product_without_a_category_falls_back_to_keywords() -> None:
    index = build_index((product(9, "AH Goudse kaas jong"),), {})
    assert categorize("AH GOUDSE KAAS JONG", index) == "Kaas, vleeswaren"


def test_keywords_when_ah_does_not_know_the_product() -> None:
    index = build_index((), {})
    assert categorize("GOUDSE KAAS JONG BELEGEN", index) == "Kaas, vleeswaren"
    assert categorize("PINDAKAAS NATUREL", index) == "Ontbijt, beleg"
    assert categorize("COCA-COLA ZERO 1,5L", index) == "Frisdrank, sap, koffie, thee"


def test_unknown_products_are_other() -> None:
    assert categorize("XYZZY 12", build_index((), {})) == OTHER


def test_find_product_reads_the_abbreviations_of_a_receipt() -> None:
    index = build_index(
        (
            product(10, "AH Extra lang lekker waldkorn volkoren half"),
            product(11, "AH Kattenbakvulling extra hygiene"),
            product(12, "Johma Kip-samba salade"),
            product(13, "Johma Kip-mango salade"),
        ),
        {},
    )
    assert find_product("WALDK HALF", index).id == 10
    assert find_product("KATBAKVULLNG", index).id == 11
    assert find_product("JOHMA KIP MA", index).id == 13


def test_find_product_tells_similar_products_apart_by_price() -> None:
    small = replace(product(20, "AH Witte bollen 6st"), price_now=1.59)
    large = replace(product(21, "AH Witte bollen 10st"), price_now=1.99)
    index = build_index((small, large), {})
    assert find_product("WITTE BOLLEN", index, 1.99).id == 21
    assert find_product("WITTE BOLLEN", index, 1.59).id == 20
