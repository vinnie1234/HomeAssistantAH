# Albert Heijn for Home Assistant

[![HACS](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![Release](https://img.shields.io/github/v/release/vinnie1234/HomeAssistantAH)](https://github.com/vinnie1234/HomeAssistantAH/releases)
[![Validate](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/validate.yaml/badge.svg)](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/validate.yaml)
[![Tests](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/tests.yaml/badge.svg)](https://github.com/vinnie1234/HomeAssistantAH/actions/workflows/tests.yaml)

A [HACS](https://hacs.xyz) integration for Albert Heijn. It shows the bonus, your personal Bonus Box, koopzegels,
messages and your favourite store. It reads every receipt line by line, works out what you spend and save and on
which categories, and learns your shopping habits to tell you what to buy, with this week's bonus taken into account.

This is an unofficial project. It is not made, endorsed or supported by Albert Heijn. It uses the API of the AH app,
which Albert Heijn can change at any time.

## Features

- **One household, several accounts.** The integration is the household. Each AH account is added to it and can be
  linked to a person. The national bonus is read once for the whole household. A receipt that shows up in two
  accounts (a shared bonus card) counts once.
- **Bonus:** the bonus week and every offer of the week, with label, price, picture and link.
- **Bonus Box:** your personal offers and the ones you activated.
- **Account:** name, contact details, bonus card, Air Miles card, AH Premium, unread messages, koopzegels with
  booklets, interest and payout, and your favourite store with its opening hours. A binary sensor says whether the
  store is open now.
- **Receipts:** every receipt is read line by line and kept in an archive in Home Assistant. Nothing is thrown away.
  A new receipt is there within 5 minutes of paying. The first time, it can also read older receipts, as far back as
  you choose.
- **Spending and savings:** spent this week and this month, averages, the top category, and the amount saved this
  month, this year and in total. The part saved on the Bonus Box and personal offers is shown separately.
- **Products on your receipts:** a receipt abbreviates (`WALDK HALF`, `KATBAKVULLNG`, `PT CROISSANT`). Each line is
  matched to a product you bought before, also when it is abbreviated or written as one word, and the price you paid
  decides between products that fit equally well. A line that matches none of them is looked up in AH's search (a
  few each refresh, the most bought first); a result only counts when its name fits and it costs about what you paid.
  That gives the line its picture, its product number and AH's category.
- **Categories:** AH's own main categories, with a keyword list for products AH does not know. You can set a
  category yourself with `albert_heijn.set_category`.
- **Shopping habits:** a habit is a product you bought at least four times, at least every six weeks; four times a
  year is no pattern. Its usual time between purchases is the median, so a holiday in between does not change it.
  It is regular when you bought it at least five times at about that pace. A product you seem to have stopped buying
  (overdue by more than its usual time and by more than two weeks) is no habit anymore. The discount lines on your
  receipts show which products you only buy in the bonus.
- **Shopping advice:** what to buy on your next visit:
  - a regular product whose usual time has (nearly) passed: eggs you buy every week are advised every week;
  - a product you only buy in the bonus, when it is in the bonus now: those eggs only then;
  - a product that is due within a week and in the bonus now, so you can stock up;
  - the Bonus Box offers you activated.

  You choose the categories that are advised: bread yes, sweets no.
- **Bought before:** the products you bought before, with picture, price and whether they are in the bonus now.
- **Product details:** everything AH has of a product (ingredients, allergens, nutrition, origin, pictures).
- **Everything can be switched on or off:** reading receipts, shopping advice, the categories in the advice and
  products bought before.

## Install

Home Assistant 2026.2 or newer.

### With HACS

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vinnie1234&repository=HomeAssistantAH&category=integration)

1. Click the button above, or search for *Albert Heijn* in HACS. If HACS does not find it, add
   `https://github.com/vinnie1234/HomeAssistantAH` as a custom repository of type *Integration* first
   (*HACS → ⋮ → Custom repositories*).
2. Download *Albert Heijn* and restart Home Assistant.
3. Add the integration:

   [![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=albert_heijn)

   or go to *Settings → Devices & services → Add integration → Albert Heijn*.

HACS tells you when there is a new version.

### By hand

Copy `custom_components/albert_heijn` of the [latest release](https://github.com/vinnie1234/HomeAssistantAH/releases)
into the `custom_components` folder of your Home Assistant configuration, restart Home Assistant and add the
integration as above.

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

## Options

Open the integration and choose *Configure*:

| Option | What it does |
| --- | --- |
| Read receipts | Read every receipt: spending, savings, categories, the receipt archive. |
| Read receipts back to | The first time, read older receipts too: only new ones, 3, 6, 12 or 24 months, or everything. They are read in the background, 25 every 2 minutes. Choosing further back later reads the missing ones. |
| Shopping advice | Learn your habits and advise what to buy. |
| Categories in the advice | The categories whose products are advised. Leave out what needs no reminder, such as sweets. Activated Bonus Box offers are always advised. All of them by default. |
| Products bought before | Read the products you bought before, with pictures and bonus. Receipt lines are matched to them, for their picture and category. |

New receipts are checked every 5 minutes (only the newest page of the list); the account (messages, koopzegels,
Bonus Box) every 30 minutes, the bonus every 3 hours and the products bought before every 6 hours.
`albert_heijn.refresh` reads everything right away.

## Entities

The household device has the bonus and the spending and advice of all accounts together. Each account has its own
device with its account data and its own spending and advice.

| Entity | Household | Account |
| --- | :-: | :-: |
| Bonus week, Bonus offers | ✓ | |
| Account, Bonus card, Unread messages, Koopzegels, Favourite store, Bonus Box activated | | ✓ |
| AH Premium, Favourite store open (binary sensors) | | ✓ |
| Bought before, in the bonus | | ✓ |
| Spent this week, Spent this month, Top category this month | ✓ | ✓ |
| Saved this month, Saved this year, Saved in total | ✓ | ✓ |
| Receipts, Last receipt, Usual store | ✓ | ✓ |
| Shopping advice, Shopping habits | ✓ | ✓ |

Lists (offers, advice, habits, receipt lines) are in the attributes, with pictures where AH has one. They are not
recorded in the history, to keep the database small.

## Services

| Service | What it does |
| --- | --- |
| `albert_heijn.refresh` | Read everything now. |
| `albert_heijn.set_category` | Put a product in a category of your own, for every account. An empty category goes back to the automatic one. |
| `albert_heijn.get_receipts` | All archived receipts, newest first, of the household or of one person, optionally between two dates. Answers with data. |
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

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
bash scripts/check.sh   # ruff, formatting and the tests
```

`scripts/probe.py` runs every query of the integration once against the live API and prints the structure of the
answers: field names, types and list lengths, never your data. Log in for it with
`python scripts/ah_login.py --env`, which puts a refresh token in `.env` (gitignored), then run
`python scripts/probe.py`. With `--record` it also saves the raw answers in `scripts/probe_output/` (gitignored) to
make test fixtures from; those files do contain your data.

## License

MIT
