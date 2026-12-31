"""Constants of the Albert Heijn integration."""

DOMAIN = "albert_heijn"

# --- The API of the AH app (found in the Android app, version 9.51.0) ---
API_BASE_URL = "https://api.ah.nl"
GRAPHQL_URL = f"{API_BASE_URL}/graphql"
TOKEN_URL = f"{API_BASE_URL}/mobile-auth/v1/auth/token"
REFRESH_URL = f"{API_BASE_URL}/mobile-auth/v1/auth/token/refresh"
CLIENT_ID = "appie"
# The app's own login page. After logging in the browser is sent to the app's redirect URI with a code,
# which a browser on a computer cannot open: the user copies that address into the config flow.
LOGIN_REDIRECT_URI = "appie://login-exit"
LOGIN_URL = (
    "https://login.ah.nl/secure/oauth/authorize"
    f"?client_id={CLIENT_ID}&redirect_uri={LOGIN_REDIRECT_URI}&response_type=code"
)
# After logging in, the login page loads the appie://login-exit?code=... address once and hands it to the app; a
# browser drops it without a word. This line, pasted into the browser console before logging in, shows it in a box.
LOGIN_SNIPPET = (
    "(()=>{const f=window.fetch;window.fetch=async(...a)=>{const r=await f(...a);"
    "r.clone().text().then(t=>{const m=t.match(/appie:\\/\\/login-exit\\?[^\"'\\\\\\s<;]+/);"
    "if(m)prompt('Copy / Kopieer:',m[0])}).catch(()=>{});return r};console.log('OK')})()"
)
APP_VERSION = "9.51.0"
# The headers the app sends with every request
CLIENT_HEADERS = {
    "User-Agent": f"Appie/{APP_VERSION}",
    "X-Application": "AHWEBSHOP",
    "x-client-name": "appie-android",
    "x-client-version": APP_VERSION,
    "x-client-platform-type": "Android",
}
API_TIMEOUT_SECONDS = 20
# An access token is refreshed this long before it runs out
TOKEN_REFRESH_MARGIN_SECONDS = 300

# --- Config entry: one household, with an AH account per subentry ---
SUBENTRY_ACCOUNT = "account"
CONF_ACCESS_TOKEN = "access_token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_EXPIRES_AT = "expires_at"
CONF_MEMBER_ID = "member_id"
CONF_LOGIN_CODE = "login_code"
# Logging in with a refresh token instead, for example one from scripts/ah_login.py
CONF_LOGIN_TOKEN = "login_token"
# The person the account belongs to (optional)
CONF_PERSON = "person"

# --- Refresh ---
SCAN_INTERVAL_ACCOUNT_MIN = 30
SCAN_INTERVAL_BONUS_HOURS = 3
# A receipt is on the list right after paying. Checking it asks only the newest page: it stops at a known receipt
SCAN_INTERVAL_RECEIPTS_MIN = 5
SCAN_INTERVAL_PRODUCTS_HOURS = 6
# While older receipts are still being read, the receipts refresh this often
SCAN_INTERVAL_BACKFILL_MIN = 2
# Changes that come together (a refresh of the bonus and the account) are analysed once
REANALYSE_COOLDOWN_SECONDS = 2
# Receipts per page of the receipt list, and how many new receipts are read in full per refresh
RECEIPTS_PAGE_SIZE = 50
RECEIPT_DETAILS_PER_REFRESH = 25
# A guard against a list that never ends: no account has this many receipts
RECEIPTS_MAX = 10_000
# Raised when a fix needs every receipt of the list read again: skipped ones, or ones read the wrong way
RECEIPT_LIST_VERSION = 3
PREVIOUSLY_BOUGHT_SIZE = 1000
# Receipt lines that match no product bought before are looked up in AH's search, a few each refresh: those bought at
# least this often, the most bought first. The search gives this many products to choose from.
PRODUCT_SEARCHES_PER_REFRESH = 10
PRODUCT_SEARCH_MIN_PURCHASES = 2
PRODUCT_SEARCH_SIZE = 10
STAMP_TRANSACTIONS_LIMIT = 20
MESSAGES_LIMIT = 20

# --- Bonus ---
# PromotionsFilterSet of the app's personal Bonus Box
FILTER_BONUS_BOX = "APP_BONUS_BOX"
# Offers of these types are of one account: the household's bonus list leaves them out, the account has them
PERSONAL_PROMOTION_TYPES = frozenset({"PERSONAL", "PERSONAL_BONUS", "BONUS_BOX"})
# The membership of an account with AH Premium
MEMBERSHIP_PREMIUM = "PREMIUM"

# --- Receipt archive (Home Assistant storage, per account) ---
STORE_VERSION = 1
STORE_KEY_PREFIX = f"{DOMAIN}_receipts"

# --- Options of the household ---
CONF_READ_RECEIPTS = "read_receipts"
CONF_SHOPPING_ADVICE = "shopping_advice"
CONF_PREVIOUSLY_BOUGHT = "previously_bought"
# The categories of which products are advised; without the option all of them are
CONF_ADVICE_CATEGORIES = "advice_categories"
# Personal details optionally exposed on the account sensor; off by default
CONF_PERSONAL_DETAILS = "personal_details"
PERSONAL_DETAIL_CHOICES = ("email", "phone", "address", "date_of_birth")
# How far back the receipts are read when an account is added: "none", a number of months, or "all"
CONF_HISTORY = "history"
HISTORY_NONE = "none"
HISTORY_ALL = "all"
HISTORY_CHOICES = (HISTORY_NONE, "3", "6", "12", "24", HISTORY_ALL)
DEFAULT_OPTIONS = {
    CONF_READ_RECEIPTS: True,
    CONF_SHOPPING_ADVICE: True,
    CONF_PREVIOUSLY_BOUGHT: True,
    CONF_PERSONAL_DETAILS: (),
    CONF_HISTORY: "12",
}

# --- Shopping habits ---
# A product needs this many purchases on different days before it has a habit, and this many to be called regular
HABIT_MIN_PURCHASES = 4
HABIT_REGULAR_MIN_PURCHASES = 5
# A product bought less often than this is no habit: four times a year is not a pattern
HABIT_MAX_INTERVAL_DAYS = 45
# A habit is regular when at least this share of its intervals lies between half and double the usual one: a holiday
# or a busy week does not make weekly bread irregular
HABIT_REGULAR_SHARE = 0.6
# A habit has stopped when it is overdue by more than its interval, and by more than this many days: a product
# bought weekly that was not bought for a month is no habit anymore
HABIT_STOPPED_GRACE_DAYS = 14
# Bought with a bonus discount at least this share of the times: someone who waits for the bonus
BONUS_BUYER_MIN_SHARE = 0.7
# A product is due from this share of its usual interval on
DUE_SHARE = 0.85
# In the bonus now and due within this many days: buy it now, while it is cheap
STOCK_UP_DAYS = 7
ADVICE_LIMIT = 30

# Products in a sensor attribute; the services give all of them
ATTRIBUTE_PRODUCTS_LIMIT = 50

# --- Services ---
SERVICE_REFRESH = "refresh"
SERVICE_SET_CATEGORY = "set_category"
SERVICE_SET_PRODUCT = "set_product"
SERVICE_SEARCH_PRODUCTS = "search_products"
SERVICE_GET_PRODUCT_MATCHES = "get_product_matches"
SERVICE_GET_RECEIPTS = "get_receipts"
SERVICE_GET_RECEIPT = "get_receipt"
SERVICE_GET_PREVIOUSLY_BOUGHT = "get_previously_bought"
SERVICE_GET_PRODUCT = "get_product"
ATTR_PRODUCT = "product"
ATTR_CATEGORY = "category"
ATTR_QUERY = "query"
ATTR_PERSON = "person"
ATTR_SINCE = "since"
ATTR_UNTIL = "until"
ATTR_LIMIT = "limit"
ATTR_RECEIPT_ID = "receipt_id"
ATTR_PRODUCT_ID = "product_id"
ATTR_IN_BONUS = "in_bonus"
ATTR_QUERY = "query"
ATTR_PREVIOUSLY_BOUGHT = "previously_bought"
