# Albert Heijn for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub release](https://img.shields.io/github/v/release/vinnie1234/HomeAssistantAH)](https://github.com/vinnie1234/HomeAssistantAH/releases)
[![Validate](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/validate.yaml/badge.svg)](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/validate.yaml)
[![Tests](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/tests.yaml/badge.svg)](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/tests.yaml)

[![Add to HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vinnie1234&repository=HomeAssistantAH&category=integration)
[![Open your Home Assistant instance](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=albert_heijn)

Brings your **Albert Heijn** account into Home Assistant: the bonus, your personal Bonus Box, koopzegels, messages
and your favourite store. Every receipt is read line by line, so you see what you spend and save, and on which
categories.

The integration learns your shopping habits from your receipts and tells you what to buy on your next visit, with
this week's bonus taken into account. Useful for a shopping list on your dashboard, or a reminder when you walk into
the store.

This is an unofficial project. It is not made, endorsed or supported by Albert Heijn. It uses the API of the AH app,
which Albert Heijn can change at any time.

---

## Features

- **One household, several accounts.** The integration is the household. Each AH account is added to it and can be
  linked to a person. The national bonus is read once for the whole household. A receipt that shows up in two
  accounts (a shared bonus card) counts once.
- **Bonus:** the bonus week and every offer of the week, with label, price, picture and link.
- **Bonus Box:** your personal offers and the ones you activated.
- **Account:** name, bonus card, Air Miles card, AH Premium, unread messages, koopzegels with
  booklets, interest and payout, and your favourite store with its opening hours (plus optional personal details you
  choose in the options). A binary sensor says whether the store is open now.
- **Receipts:** every receipt is read line by line and kept in an archive in Home Assistant, for as
  long as the account is in the integration. A new receipt is there within 5 minutes of AH listing it, which is
  usually right after paying. The first time, it can also read older receipts, as far back as
  you choose.
- **Spending and savings:** spent this week and this month, averages, the top category, and the amount saved this
  month, this year and in total. The part saved on the Bonus Box and personal offers is shown separately.
- **Products on your receipts:** a receipt abbreviates (`WALDK HALF`, `KATBAKVULLNG`, `PT CROISSANT`). Each line is
  matched to a product you bought before, also when it is abbreviated or written as one word, and the price you paid
  decides between products that fit equally well. A line that matches none of them is looked up in AH's search (products
  bought at least twice, 10 per account each refresh, the most bought first); a result only counts when its name fits and it costs about what you paid.
  That gives the line its picture, its product number and AH's category.
- **Categories:** AH's own main categories, with a keyword list for products AH does not know. You can set a
  category yourself with `albert_heijn.set_category`.
- **Shopping habits:** a habit is a product you bought on at least four different days, usually at most 45 days
  apart; four times a year is no pattern. Its usual time between purchases is the median, so a holiday in between does not change it.
  It is regular when you bought it at least five times at about that pace. A product you seem to have stopped buying
  (overdue by more than its usual time and by more than two weeks) is no habit anymore. The discount lines on your
  receipts show which products you (almost) only buy in the bonus: at least 70% of the times.
- **Shopping advice:** what to buy on your next visit:
  - a regular product whose usual time has (nearly) passed: eggs you buy every week are advised every week;
  - a product you only buy in the bonus, when it is in the bonus now: those eggs only then;
  - a product that is due within a week and in the bonus now, so you can stock up;
  - the Bonus Box offers you activated.

  You choose the categories that are advised: bread yes, sweets no.
- **Bought before:** the products you bought before, with picture, price and whether they are in the bonus now.
- **Product details:** everything AH has of a product (ingredients, allergens, nutrition, origin, pictures).
- **Switch parts on or off:** reading receipts, shopping advice, the categories in the advice and products bought
  before. The bonus and account sensors are always there.

---

## Sensors

The integration is the **household**: it has a device of its own, and one device for each AH account in it. The
examples below are for a household with an account linked to the person *Sam*. Entity ids follow the language of
your Home Assistant when the integration is added (in Dutch, `sensor.albert_heijn_huishouden_boodschappenadvies`).

### Household

The bonus, and the receipts, spending and advice of all accounts together. A receipt that is in two accounts (a
shared bonus card) counts once.

| Sensor | Description | Icon |
|---|---|---|
| `sensor.albert_heijn_huishouden_bonus_week` | The bonus week number, with its start and end | 📅 |
| `sensor.albert_heijn_huishouden_bonus_offers` | Number of national bonus offers this week | 🏷️ |
| `sensor.albert_heijn_huishouden_spent_this_week` | Spent this week, in EUR | 💶 |
| `sensor.albert_heijn_huishouden_spent_this_month` | Spent this month, in EUR | 💶 |
| `sensor.albert_heijn_huishouden_saved_this_month` | Saved with the bonus this month, in EUR | 🐷 |
| `sensor.albert_heijn_huishouden_saved_this_year` | Saved this year, in EUR | 🐷 |
| `sensor.albert_heijn_huishouden_saved_in_total` | Saved since the first receipt, in EUR | 🐷 |
| `sensor.albert_heijn_huishouden_receipts` | Number of receipts in the archive | 🧾 |
| `sensor.albert_heijn_huishouden_last_receipt` | Total of the last receipt, in EUR | 🧾 |
| `sensor.albert_heijn_huishouden_top_category_this_month` | The category you spent most on this month | 🗂️ |
| `sensor.albert_heijn_huishouden_usual_store` | The store you visit most | 📍 |
| `sensor.albert_heijn_huishouden_shopping_advice` | Number of products to buy on your next visit | 🛒 |
| `sensor.albert_heijn_huishouden_shopping_habits` | Number of products you buy regularly | 🔁 |

### Each account

| Sensor | Description | Icon |
|---|---|---|
| `sensor.albert_heijn_sam_account` | Name of the account holder | 👤 |
| `sensor.albert_heijn_sam_bonus_card` | Bonus card number | 💳 |
| `sensor.albert_heijn_sam_unread_messages` | Unread messages in the AH app | ✉️ |
| `sensor.albert_heijn_sam_koopzegels` | Number of koopzegels | 📮 |
| `sensor.albert_heijn_sam_favourite_store` | Address of your favourite store | 🏪 |
| `sensor.albert_heijn_sam_bonus_box_activated` | Bonus Box offers activated this week | 🎁 |
| `sensor.albert_heijn_sam_bought_before_in_the_bonus` | Products you bought before that are in the bonus now | 💝 |
| `binary_sensor.albert_heijn_sam_ah_premium` | On when the account has AH Premium | 👑 |
| `binary_sensor.albert_heijn_sam_favourite_store_open` | On when your favourite store is open now | 🕐 |

Each account also has the receipt, spending and advice sensors of the household table, for that account alone
(`sensor.albert_heijn_sam_shopping_advice`, ...).

> Turning off *Read receipts*, *Shopping advice* or *Products bought before* in the options removes their sensors.

### Attributes

The lists are in the attributes, with pictures where AH has one. The long lists (offers, receipt lines, advice,
habits, products, months, categories, opening hours) are not recorded in the history, to keep the database small.

| Sensor | Attributes |
|---|---|
| Shopping advice | `items`: product, category, reason (`due`, `bonus`, `stock_up`, `bonus_box`), due date, quantity, bonus, image, product id |
| Shopping habits | `habits`: product, category, times bought, every how many days, regular, bonus share, last bought, next due, usual quantity and price, image, in bonus |
| Bonus offers, Bonus Box activated | `offers`: title, label, price now and before, end date (`until`), image, link, activated; the Bonus Box also `max_activations` |
| Last receipt | The whole receipt: date, store, total, discounts, and every line with its category, product id and image |
| Spent this month | Last month, receipts this month, the average receipt of the last 90 days, and a total per month for the last 12 months |
| Saved this month | Saved this week, this and last month, this year and in total, and the part of each saved on personal offers |
| Saved this year | The part saved on personal offers, and the amount saved per month |
| Saved in total | The part saved on personal offers, and the date of the first receipt |
| Top category this month | The totals per category of this month and of the last 90 days |
| Receipts | `still_to_read` (receipts in the background queue) and the date of the first receipt |
| Koopzegels | Full booklets, stamps in the booklet, interest, payout and the last transactions |
| Account | Gender, family size, memberships, business, and any personal details you opt in to (`email`, `phone`, `address`, `date_of_birth`; none by default) |
| Favourite store | Store id, phone, location, today's hours, the opening hours of the coming two weeks and the services |
| Unread messages | The number of urgent unread messages, and the last 20 messages with their title and date |
| Bought before, in the bonus | The products (at most 50) with picture, price and bonus, and how many products you bought before |

---

## Installation

1. Open **HACS**, search for **Albert Heijn** and choose
   **Download**. (Or use the *Add to HACS* button above.) If it is not found, add
   `https://github.com/vinnie1234/HomeAssistantAH` as a custom repository of type *Integration* first
   (*⋮ → Custom repositories*).
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → + Add Integration**, search for **Albert Heijn** and follow the steps in
   [Logging in](#logging-in). (Or use the *Open your Home Assistant instance* button above.)

Home Assistant 2026.2 or newer is needed. HACS tells you when there is a new version.

---

## Manual installation

1. Download the `custom_components/albert_heijn` folder of the
   [latest release](https://github.com/vinnie1234/HomeAssistantAH/releases)
2. Copy it into the `custom_components` folder in your Home Assistant configuration directory
3. Restart Home Assistant
4. Go to **Settings → Devices & Services → + Add Integration**
5. Search for **Albert Heijn**

---

## Logging in

Albert Heijn has no login for other apps, so the integration logs in the way the AH app does. When you add the
integration, or an account, the first screen offers two ways to log in. Fill in one of them.

### A. With the login address, straight in Home Assistant

After you log in, the AH login page hands an address that starts with `appie://login-exit?code=` to the AH app.
A browser on a computer cannot open it and drops it without a word, so you will not find it in the address bar.
One line pasted into the browser console catches it for you.

1. Open a private window (InPrivate/Incognito, **Ctrl+Shift+N**) and open the link to the AH login page from the
   setup screen in it (Chrome, Edge or Firefox). Do not log in yet. In a normal window where you are logged in at AH
   already, the page skips the login and the address is gone before the line below can catch it.
2. Press **F12** and open the **Console** tab.
3. Paste this line into the console and press **Enter**. The first time, the browser may ask whether you want to
   allow pasting: type what it asks (for example `allow pasting`) and paste the line again.

   ```js
   (()=>{const f=window.fetch;window.fetch=async(...a)=>{const r=await f(...a);r.clone().text().then(t=>{const m=t.match(/appie:\/\/login-exit\?[^"'\\\s<;]+/);if(m)prompt('Copy / Kopieer:',m[0])}).catch(()=>{});return r};console.log('OK')})()
   ```

4. Log in with the AH account you want to add. A box appears with the address `appie://login-exit?code=...`,
   already selected. Press **Ctrl+C**.
5. Paste it into **Login address or code** in Home Assistant and continue.

The code works once and only for a few minutes, so paste it right away. If it has expired, start again at step 1.
The line only reads the answer of the login page in your own browser and shows the address; it sends nothing
anywhere.

### B. With a refresh token from the login script

Use this if you would rather not copy the address under time pressure, or if you set up Home Assistant on another
computer than the one you log in on. You need Python 3.11 or newer and nothing else.

1. Download the repository (or only `scripts/ah_login.py` and `custom_components/albert_heijn/const.py`, in the same
   folders).
2. Run it from the root of the repository:

   ```bash
   python scripts/ah_login.py
   ```

3. The script opens the AH login page and shows the same steps as above, with the console line. Paste the
   `appie://login-exit?code=...` address from the box into the script.
4. The script prints a refresh token. Paste it into **Refresh token** in Home Assistant and continue.

A refresh token works once. Home Assistant uses it to get its own tokens, so paste it in one place only. Run the
script again when you need another one.

### After logging in

1. Choose the person the account belongs to. This is optional and can be changed later.
2. When you add the integration: choose what it should do and how far back it should read receipts (see
   [Options](#options)).

From then on the integration keeps its login up to date by itself. If AH ever rejects it, Home Assistant asks you
to log in again, with the same two ways.

### More accounts

Open the integration and choose **Add AH account**. Every account of the household is added the same way and can be
linked to its own person. To link an account to another person, or to log it in again, choose **Change person or
login** on the account.

---

## Options

Open the integration and choose *Configure*:

| Option | What it does |
| --- | --- |
| Read receipts | Read every receipt: spending, savings, categories, the receipt archive. |
| Read receipts back to | The first time, read older receipts too: only new ones, 3, 6, 12 or 24 months, or everything. They are read in the background, 25 every 2 minutes. Choosing further back later reads the missing ones. |
| Shopping advice | Learn your habits and advise what to buy. |
| Categories in the advice | The categories whose products are advised. Leave out what needs no reminder, such as sweets. Activated Bonus Box offers are always advised. All of them by default. |
| Products bought before | Read the products you bought before, with pictures and bonus. Receipt lines are matched to them, for their picture and category. |
| Personal details on account sensor | Optional multi-select (`email`, `phone`, `address`, `date_of_birth`) to expose on the Account sensor. None by default; selected details are readable by every Home Assistant user and kept out of the recorder. |

---

## Services

| Service | What it does |
| --- | --- |
| `albert_heijn.refresh` | Read everything now. |
| `albert_heijn.set_category` | Put a product in a category of your own, for every account. An empty category goes back to the automatic one. Needs *Read receipts* on. |
| `albert_heijn.set_product` | Link a receipt item to an AH product number of your own, for every account. Leave `product_id` empty to go back to automatic matching. Needs *Read receipts* on. |
| `albert_heijn.search_products` | Search AH products live and see matching products from your local catalog. Answers with data. |
| `albert_heijn.get_product_matches` | List receipt items with no match or multiple candidate products (with usual price paid and options) so you can pick the right one. Answers with data. |
| `albert_heijn.get_receipts` | The archived receipts without their lines, newest first (at most `limit`, default 100), of the household or of one person, optionally between two dates, with their count, total and savings. Answers with data. |
| `albert_heijn.get_receipt` | One receipt with all its lines, categories and product pictures. Answers with data. |
| `albert_heijn.get_previously_bought` | The products bought before, optionally only those in the bonus. Answers with data. |
| `albert_heijn.get_product` | Everything AH has of one product. Answers with data. |

Example, in *Developer tools → Actions*:

```yaml
action: albert_heijn.get_receipts
data:
  since: "2026-01-01"
response_variable: receipts
```

---

## Example automations

### Your shopping list when you walk into the store

Make a zone around your store first (*Settings → Areas, labels & zones → Zones*), here `zone.albert_heijn`.

```yaml
alias: "AH shopping list"
triggers:
  - trigger: zone
    entity_id: person.sam
    zone: zone.albert_heijn
    event: enter
conditions:
  - condition: numeric_state
    entity_id: sensor.albert_heijn_huishouden_shopping_advice
    above: 0
actions:
  - action: notify.mobile_app_sams_phone
    data:
      title: "Don't forget"
      message: >
        {{ state_attr('sensor.albert_heijn_huishouden_shopping_advice', 'items')
           | map(attribute='product') | join(', ') }}
```

### A message for every new receipt

```yaml
alias: "New AH receipt"
triggers:
  - trigger: state
    entity_id: sensor.albert_heijn_sam_last_receipt
    attribute: id
conditions:
  - condition: template
    value_template: "{{ trigger.from_state is not none and trigger.from_state.attributes.id is not none }}"
actions:
  - action: notify.mobile_app_sams_phone
    data:
      message: >
        Spent € {{ states('sensor.albert_heijn_sam_last_receipt') }}, saved
        € {{ state_attr('sensor.albert_heijn_sam_last_receipt', 'discount') }}.
        This month: € {{ states('sensor.albert_heijn_sam_spent_this_month') }}.
```

---

## Data refresh

| What | How often |
|---|---|
| New receipts | Every 5 minutes. Only the newest page of the receipt list is asked, and it stops at a receipt it knows. |
| Older receipts | In the background, 25 every 2 minutes, until the history you chose is read. |
| Products on receipts that match nothing bought before | Looked up in AH's search: products bought at least twice, 10 per account each refresh, the most bought first. |
| Account (messages, koopzegels, store, Bonus Box) | Every 30 minutes |
| Bonus | Every 3 hours |
| Products bought before | Every 6 hours |

`albert_heijn.refresh` reads everything right away. If AH cannot be reached, the sensors of that part are unavailable
until the next refresh succeeds. The receipt sensors keep their values, because the receipts are archived. If AH rejects the login, Home Assistant asks you to log in again.

---

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements_test.txt
AH_VENV=.venv bash scripts/check.sh   # ruff (fixes and formats) and the tests
```

`scripts/probe.py` runs every query of the integration once against the live API and prints the structure of the
answers: field names, types and list lengths, never your data. Log in for it with
`python scripts/ah_login.py --env`, which puts a refresh token in `.env` (gitignored), then run
`python scripts/probe.py`. With `--record` it also saves the raw answers in `scripts/probe_output/` (gitignored) to
make test fixtures from; those files do contain your data.

---

## License

MIT
