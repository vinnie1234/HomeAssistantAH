"""Which category a receipt line is: the user's choice, else AH's own category, else what the words say."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .models import Product, Receipt, ReceiptLine
from .products import product_key, product_words, receipt_match

OTHER = "Overig"
DEPOSIT = "Statiegeld"
# A receipt line is about a product the account bought before when the product's title fits it this well
CATALOG_MATCH = 0.4
# A product found by searching costs at most this factor more or less than what the receipt says was paid
PRICE_FIT = 2.0
# Titles that fit about as well as the best one are told apart by price: the one costing what the receipt says wins
CATALOG_CLOSE = 0.15

# The main categories of AH, as its products have them, in the order of the shop. Receipt lines of products AH does
# not know get one of them by their words, so a category has one name, whichever way it was found.
CATEGORIES: tuple[str, ...] = (
    "Groente, aardappelen",
    "Fruit, verse sappen",
    "Maaltijden, salades",
    "Vlees",
    "Vis",
    "Vegetarisch, vegan en plantaardig",
    "Vleeswaren",
    "Kaas",
    "Zuivel, eieren",
    "Bakkerij",
    "Ontbijtgranen, beleg",
    "Tussendoortjes",
    "Borrel, chips, snacks",
    "Koek, snoep, chocolade",
    "Pasta, rijst, wereldkeuken",
    "Soepen, sauzen, kruiden, olie",
    "Diepvries",
    "Koffie, thee",
    "Frisdrank, sappen, water",
    "Bier, wijn, aperitieven",
    "Drogisterij",
    "Gezondheid en sport",
    "Baby en kind",
    "Huishouden",
    "Huisdier",
    "Koken, tafelen, vrije tijd",
    "Kerst",
    OTHER,
)

# Keywords per category, for products that are not in the catalog of previously bought products (yet).
# A word matches when it is a keyword or starts with one, so "kaas" also finds "kaasplakken".
# fmt: off
KEYWORDS: dict[str, tuple[str, ...]] = {
    "Groente, aardappelen": (
        "aardappel", "tomaat", "tomaten", "komkommer", "paprika", "ui", "uien", "knoflook", "wortel", "winterpeen",
        "broccoli", "bloemkool", "spinazie", "sla", "andijvie", "prei", "courgette", "aubergine", "champignon",
        "paddenstoel", "boon", "bonen", "erwt", "mais", "kool", "spruit", "selderij", "gember", "kruiden",
        "peterselie", "basilicum", "groente", "avocado",
    ),
    "Fruit, verse sappen": (
        "appel", "banaan", "peer", "sinaasappel", "mandarijn", "citroen", "limoen", "druif", "aardbei", "framboos",
        "blauwe", "bes", "kiwi", "mango", "ananas", "meloen", "fruit", "smoothie",
    ),
    "Maaltijden, salades": ("salade", "maaltijd", "stamppot", "verspakket"),
    "Vlees": (
        "kip", "kipfilet", "gehakt", "rund", "varken", "biefstuk", "hamburger", "worst", "spek", "bacon", "lap",
        "schnitzel", "shoarma", "filet", "vlees", "slavink", "draadjesvlees", "ribs", "kalkoen", "lam",
    ),
    "Vis": ("zalm", "tonijn", "kabeljauw", "garnaal", "vis", "haring", "makreel"),
    "Vleeswaren": ("ham", "salami", "rookvlees", "leverworst", "boterhamworst", "cervelaat"),
    "Kaas": ("kaas", "goudse", "brie", "mozzarella", "parmezaan", "feta", "smeerkaas"),
    "Zuivel, eieren": (
        "melk", "karnemelk", "yoghurt", "kwark", "vla", "boter", "roomboter", "room", "slagroom",
        "ei", "eieren", "scharrelei", "margarine", "skyr", "toetje", "pudding",
    ),
    "Bakkerij": (
        "brood", "volkoren", "bolletje", "bol", "croissant", "stokbrood", "pistolet", "beschuit", "krentenbol",
        "wrap", "tortilla", "cake", "taart", "ontbijtkoek", "afbakbrood", "tijger", "boterham",
    ),
    "Ontbijtgranen, beleg": (
        "pindakaas", "hagelslag", "jam", "honing", "chocopasta", "muesli", "cruesli", "havermout", "cornflakes",
        "granola", "vlokken", "appelstroop",
    ),
    "Pasta, rijst, wereldkeuken": (
        "pasta", "spaghetti", "macaroni", "penne", "lasagne", "rijst", "noedel", "mie", "couscous", "kikkererwt",
    ),
    "Soepen, sauzen, kruiden, olie": (
        "saus", "pesto", "bouillon", "soep", "kruidenmix", "olie", "olijfolie", "azijn", "mayonaise", "ketchup",
        "mosterd", "meel", "bloem", "suiker", "zout", "peper", "conserven",
    ),
    "Borrel, chips, snacks": ("chips", "noten", "pinda", "popcorn", "zoutjes", "nootjes"),
    "Koek, snoep, chocolade": ("chocolade", "snoep", "drop", "koek", "koekjes", "biscuit", "reep", "winegum"),
    "Koffie, thee": ("koffie", "thee", "cups"),
    "Frisdrank, sappen, water": (
        "cola", "fris", "frisdrank", "sap", "jus", "limonade", "siroop", "water", "spa", "energy", "ijsthee",
    ),
    "Bier, wijn, aperitieven": (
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
        "pleister", "creme", "bodylotion", "zonnebrand", "luier", "billendoekjes",
    ),
    "Gezondheid en sport": ("paracetamol", "ibuprofen", "vitamine", "neusspray"),
    "Baby en kind": ("baby", "zuigeling", "opvolgmelk", "kinder", "knijpfruit"),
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
    # Products the user linked manually, by product key
    product_overrides: Mapping[str, Product] = field(default_factory=dict)
    # Product ids whose current bonus status came from a live product feed (not an old cached search)
    live_ids: frozenset[int] = frozenset()
    # What find_product answered, by (receipt line, price paid): an analysis asks the same lines over and over
    found: dict[tuple[str, float | None], Product | None] = field(default_factory=dict, compare=False, repr=False)


def build_index(
    products: Iterable[Product],
    overrides: Mapping[str, str],
    product_overrides: Mapping[str, Product] | None = None,
    *,
    cached_products: Iterable[Product] = (),
) -> CategoryIndex:
    by_id: dict[int, Product] = {}
    live_ids: set[int] = set()
    for product in products:
        by_id[product.id] = product
        live_ids.add(product.id)
    for product in cached_products:
        by_id.setdefault(product.id, product)
    resolved_overrides = {key: by_id.get(product.id, product) for key, product in (product_overrides or {}).items()}
    return CategoryIndex(
        overrides=dict(overrides),
        catalog=tuple((product_words(product.title), product) for product in by_id.values()),
        product_overrides=resolved_overrides,
        live_ids=frozenset(live_ids),
    )


def top_level(category: str) -> str:
    """The main category of an AH category path: 'Zuivel, eieren/Eieren' becomes 'Zuivel, eieren'."""
    return category.split("/", 1)[0].strip() or OTHER


def find_product(description: str, index: CategoryIndex, unit_price: float | None = None) -> Product | None:
    """The product bought before that a receipt line is about, when one fits it well enough.

    Receipts abbreviate ('WALDK HALF' is 'AH Extra lang lekker waldkorn volkoren half'). When several products fit
    about as well, the one whose price is closest to what was paid for one wins.
    """
    if (override := index.product_overrides.get(product_key(description))) is not None:
        return override
    key = (description, unit_price)
    if key not in index.found:
        index.found[key] = _best_product(description, index, unit_price)
    return index.found[key]


def find_product_candidates(
    description: str, index: CategoryIndex, unit_price: float | None = None
) -> tuple[Product, ...]:
    """Every catalog product that fits a receipt line well enough, ordered best-first."""
    words = product_words(description)
    scored = [(receipt_match(words, title_words), product) for title_words, product in index.catalog]
    fitting = [(score, product) for score, product in scored if score >= CATALOG_MATCH]
    if not fitting:
        return ()
    if unit_price is None:
        fitting.sort(key=lambda item: -item[0])
    else:
        cutoff = max(score for score, _product in fitting) - CATALOG_CLOSE
        # Close score matches are ranked by how well their price fits what was paid
        fitting.sort(
            key=lambda item: (
                item[0] < cutoff,
                _price_gap(item[1], unit_price) if item[0] >= cutoff else 0.0,
                -item[0],
            )
        )
    seen: set[int] = set()
    ordered: list[Product] = []
    for _score, product in fitting:
        if product.id not in seen:
            seen.add(product.id)
            ordered.append(product)
    return tuple(ordered)


def _best_product(description: str, index: CategoryIndex, unit_price: float | None) -> Product | None:
    candidates = find_product_candidates(description, index, unit_price)
    return candidates[0] if candidates else None


def unknown_lines(
    receipts: Iterable[Receipt], index: CategoryIndex, searched: Mapping[str, object], min_purchases: int
) -> list[ReceiptLine]:
    """A line of each product that matches nothing bought before and was not looked up yet, the most bought first.

    Deposit lines and returns are no products.
    """
    counts: Counter[str] = Counter()
    latest: dict[str, ReceiptLine] = {}
    for receipt in sorted(receipts, key=lambda r: r.date_time):
        for line in receipt.lines:
            key = product_key(line.description)
            if key and line.amount > 0 and key not in searched and key not in index.product_overrides:
                counts[key] += 1
                latest[key] = line
    return [
        latest[key]
        for key, count in counts.most_common()
        if count >= min_purchases
        and find_product(latest[key].description, index) is None
        and _keyword_category(product_words(latest[key].description)) != DEPOSIT
    ]


def unit_price(line: ReceiptLine) -> float | None:
    return line.amount / line.quantity if line.quantity > 0 else None


def price_fits(product: Product, paid: float | None) -> bool:
    """Whether a product costs about what was paid for one: between half and double, with or without its bonus.

    Without the price paid there is nothing to go by, and it fits; a product without a price (a sample) does not.
    """
    prices = [price for price in (product.price_now, product.price_was) if price]
    if paid is None:
        return True
    return any(paid / PRICE_FIT <= price <= paid * PRICE_FIT for price in prices)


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
