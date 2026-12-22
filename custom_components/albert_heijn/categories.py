"""Which category a receipt line is: the user's choice, else AH's own category, else what the words say."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .models import Product
from .products import product_key, product_words, receipt_match

OTHER = "Overig"
DEPOSIT = "Statiegeld"
# A receipt line is about a product the account bought before when the product's title fits it this well
CATALOG_MATCH = 0.4
# Titles that fit about as well as the best one are told apart by price: the one costing what the receipt says wins
CATALOG_CLOSE = 0.15

# Keywords per category, for products that are not in the catalog of previously bought products (yet).
# A word matches when it is a keyword or starts with one, so "kaas" also finds "kaasplakken".
# fmt: off
KEYWORDS: dict[str, tuple[str, ...]] = {
    "Aardappel, groente, fruit": (
        "aardappel", "appel", "banaan", "peer", "sinaasappel", "mandarijn", "citroen", "limoen", "druif", "aardbei",
        "framboos", "blauwe", "bes", "kiwi", "mango", "ananas", "meloen", "avocado", "tomaat", "tomaten", "komkommer",
        "paprika", "ui", "uien", "knoflook", "wortel", "winterpeen", "broccoli", "bloemkool", "spinazie", "sla",
        "andijvie", "prei", "courgette", "aubergine", "champignon", "paddenstoel", "boon", "bonen", "erwt", "mais",
        "kool", "spruit", "selderij", "gember", "kruiden", "peterselie", "basilicum", "groente", "fruit", "salade",
    ),
    "Vlees, vis": (
        "kip", "kipfilet", "gehakt", "rund", "varken", "biefstuk", "hamburger", "worst", "spek", "bacon", "lap",
        "schnitzel", "shoarma", "filet", "zalm", "tonijn", "kabeljauw", "garnaal", "vis", "haring", "makreel",
        "vlees", "slavink", "draadjesvlees", "ribs", "kalkoen", "lam",
    ),
    "Kaas, vleeswaren": (
        "kaas", "goudse", "brie", "mozzarella", "parmezaan", "feta", "ham", "salami", "rookvlees",
        "leverworst", "boterhamworst", "smeerkaas",
    ),
    "Zuivel, eieren": (
        "melk", "karnemelk", "yoghurt", "kwark", "vla", "boter", "roomboter", "room", "slagroom",
        "ei", "eieren", "scharrelei", "margarine", "skyr", "toetje", "pudding",
    ),
    "Brood, bakkerij": (
        "brood", "volkoren", "bolletje", "bol", "croissant", "stokbrood", "pistolet", "beschuit", "krentenbol",
        "wrap", "tortilla", "cake", "taart", "koek", "ontbijtkoek", "afbakbrood", "tijger", "boterham",
    ),
    "Ontbijt, beleg": (
        "pindakaas", "hagelslag", "jam", "honing", "chocopasta", "muesli", "cruesli", "havermout", "cornflakes",
        "granola", "vlokken", "appelstroop",
    ),
    "Pasta, rijst, wereldkeuken": (
        "pasta", "spaghetti", "macaroni", "penne", "lasagne", "rijst", "noedel", "mie", "couscous", "saus", "pesto",
        "bouillon", "soep", "kruidenmix", "olie", "olijfolie", "azijn", "mayonaise", "ketchup", "mosterd", "meel",
        "bloem", "suiker", "zout", "peper", "conserven", "kikkererwt",
    ),
    "Snoep, koek, chips": (
        "chips", "chocolade", "snoep", "drop", "koekjes", "biscuit", "noten", "pinda", "popcorn", "reep",
        "winegum", "zoutjes", "nootjes",
    ),
    "Frisdrank, sap, koffie, thee": (
        "cola", "fris", "frisdrank", "sap", "jus", "limonade", "siroop", "water", "spa", "koffie", "thee", "cups",
        "energy", "ijsthee", "smoothie",
    ),
    "Bier, wijn": (
        "bier", "pils", "wijn", "rose", "prosecco", "cava", "champagne", "radler", "heineken", "hertog", "grolsch",
        "amstel", "jenever", "whisky", "rum", "wodka", "likeur",
    ),
    "Diepvries": ("diepvries", "ijs", "pizza", "friet", "patat", "kroket", "frikandel", "bitterbal", "loempia"),
    "Huishouden": (
        "wasmiddel", "afwasmiddel", "vaatwas", "toiletpapier", "wc", "keukenrol", "allesreiniger", "schoonmaak",
        "vuilniszak", "afvalzak", "aluminiumfolie", "folie", "zakken", "spons", "doekjes", "wasverzachter", "batterij",
    ),
    "Drogisterij": (
        "tandpasta", "tandenborstel", "shampoo", "douche", "deodorant", "zeep", "scheer", "maandverband", "tampon",
        "pleister", "paracetamol", "ibuprofen", "creme", "bodylotion", "zonnebrand", "luier", "billendoekjes",
    ),
    "Baby, kind": ("baby", "zuigeling", "opvolgmelk", "kinder", "knijpfruit"),
    "Huisdier": ("kat", "hond", "kattenvoer", "hondenvoer", "kattenbak", "brokjes"),
    DEPOSIT: ("statiegeld", "emballage"),
}
# fmt: on


@dataclass(frozen=True, slots=True)
class CategoryIndex:
    """What the categorizer knows: the user's choices, and the products bought before with AH's category."""

    overrides: Mapping[str, str]
    # (words of the product title, the product) for each previously bought product
    catalog: tuple[tuple[frozenset[str], Product], ...]


def build_index(products: Iterable[Product], overrides: Mapping[str, str]) -> CategoryIndex:
    return CategoryIndex(
        overrides=dict(overrides),
        catalog=tuple((product_words(product.title), product) for product in products),
    )


def top_level(category: str) -> str:
    """The main category of an AH category path: 'Zuivel, eieren/Eieren' becomes 'Zuivel, eieren'."""
    return category.split("/", 1)[0].strip() or OTHER


def find_product(description: str, index: CategoryIndex, unit_price: float | None = None) -> Product | None:
    """The product bought before that a receipt line is about, when one fits it well enough.

    Receipts abbreviate ('WALDK HALF' is 'AH Extra lang lekker waldkorn volkoren half'). When several products fit
    about as well, the one whose price is closest to what was paid for one wins.
    """
    words = product_words(description)
    scored = [(receipt_match(words, title_words), product) for title_words, product in index.catalog]
    fitting = [(score, product) for score, product in scored if score >= CATALOG_MATCH]
    if not fitting:
        return None
    best = max(score for score, _product in fitting)
    close = [(score, product) for score, product in fitting if score >= best - CATALOG_CLOSE]
    if unit_price is None:
        return max(close, key=lambda item: item[0])[1]
    return min(close, key=lambda item: (_price_gap(item[1], unit_price), -item[0]))[1]


def _price_gap(product: Product, unit_price: float) -> float:
    prices = [price for price in (product.price_now, product.price_was) if price]
    return min((abs(price - unit_price) for price in prices), default=float("inf"))


def categorize(description: str, index: CategoryIndex) -> str:
    """The category of a receipt line."""
    key = product_key(description)
    if key in index.overrides:
        return index.overrides[key]
    product = find_product(description, index)
    if product is not None and product.category:
        return top_level(product.category)
    return _keyword_category(product_words(description)) or OTHER


def _keyword_category(words: frozenset[str]) -> str | None:
    """The category with the most matching keywords; the first of the table wins a tie."""
    best_count, best_category = 0, None
    for category, keywords in KEYWORDS.items():
        count = sum(1 for word in words if any(word.startswith(keyword) for keyword in keywords))
        if count > best_count:
            best_count, best_category = count, category
    return best_category
