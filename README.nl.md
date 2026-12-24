# Albert Heijn voor Home Assistant

[English version](README.md)

Een [HACS](https://hacs.xyz)-integratie voor Albert Heijn. Je ziet de bonus, je persoonlijke Bonus Box, koopzegels,
berichten en je favoriete winkel. Elke kassabon wordt regel voor regel uitgelezen. Daarmee rekent de integratie uit
wat je uitgeeft en bespaart, en aan welke categorieën. Ook leert hij je koopgewoontes, zodat hij advies kan geven wat
je moet halen, rekening houdend met de bonus van deze week.

Dit is een onofficieel project. Het is niet gemaakt, goedgekeurd of ondersteund door Albert Heijn. Het gebruikt de
API van de AH-app, en die kan Albert Heijn op elk moment veranderen.

## Wat het doet

- **Eén huishouden, meerdere accounts.** De integratie is het huishouden. Elk AH-account voeg je daaraan toe en kun
  je aan een persoon koppelen. De landelijke bonus wordt één keer voor het hele huishouden gelezen. Een kassabon die
  in twee accounts staat (een gedeelde bonuskaart) telt één keer.
- **Bonus:** de bonusweek en alle aanbiedingen van de week, met label, prijs, plaatje en link.
- **Bonus Box:** je persoonlijke aanbiedingen en welke je hebt geactiveerd.
- **Account:** naam, contactgegevens, bonuskaart, Air Miles-kaart, AH Premium, ongelezen berichten, koopzegels met
  boekjes, rente en uitbetaling, en je favoriete winkel met openingstijden. Een binaire sensor zegt of de winkel nu
  open is.
- **Kassabonnen:** elke bon wordt regel voor regel gelezen en bewaard in een archief in Home Assistant. Er wordt niets
  weggegooid. Een nieuwe bon staat er binnen 5 minuten na het afrekenen. De eerste keer kan hij ook oudere bonnen
  ophalen, zo ver terug als je kiest.
- **Uitgaven en besparing:** uitgegeven deze week en deze maand, gemiddelden, de grootste categorie, en wat je deze
  maand, dit jaar en in totaal bespaard hebt. Wat je bespaart met de Bonus Box en persoonlijke aanbiedingen staat er
  apart bij.
- **Producten op je bonnetjes:** een kassabon kort af (`WALDK HALF`, `KATBAKVULLNG`, `PT CROISSANT`). Elke regel wordt
  gekoppeld aan een product dat je eerder kocht, ook als het is afgekort of aan elkaar geschreven, en de prijs die je
  betaalde beslist tussen producten die even goed passen. Een regel die bij geen van die producten past, wordt
  opgezocht in de zoekfunctie van AH (een paar per keer, de meest gekochte eerst); een resultaat telt alleen als de
  naam past en het ongeveer kost wat je betaalde. Zo krijgt de regel een plaatje, een productnummer en de categorie
  van AH.
- **Categorieën:** de hoofdcategorieën van AH, met een lijst trefwoorden voor producten die AH niet kent. Je kunt zelf
  een categorie kiezen met `albert_heijn.set_category`.
- **Koopgewoontes:** een gewoonte is een product dat je minstens vier keer kocht, minstens eens per zes weken; vier
  keer per jaar is geen patroon. De gebruikelijke tijd tussen twee aankopen is de mediaan, dus een vakantie ertussen
  verandert die niet. Een gewoonte is vast als je het product minstens vijf keer in ongeveer dat tempo kocht. Een
  product waarmee je lijkt te zijn gestopt (langer over tijd dan de gebruikelijke tijd en meer dan twee weken) is geen
  gewoonte meer. Aan de kortingsregels op je bonnen ziet de integratie welke producten je alleen in de bonus koopt.
- **Boodschappenadvies:** wat je bij je volgende bezoek moet halen:
  - een vast product waarvan de gebruikelijke tijd (bijna) om is: eieren die je elke week haalt, elke week;
  - een product dat je alleen in de bonus haalt, als het nu in de bonus is: die eieren alleen dan;
  - een product dat binnen een week nodig is en nu in de bonus, zodat je kunt inslaan;
  - de Bonus Box-aanbiedingen die je hebt geactiveerd.

  Je kiest zelf welke categorieën in het advies komen: brood wel, snoep niet.
- **Eerder gekocht:** de producten die je eerder kocht, met plaatje, prijs en of ze nu in de bonus zijn.
- **Productgegevens:** alles wat AH van een product weet (ingrediënten, allergenen, voeding, herkomst, plaatjes).
- **Alles is aan en uit te zetten:** kassabonnen uitlezen, boodschappenadvies, de categorieën in het advies en
  eerder gekochte producten.

## Installeren

1. Voeg in HACS `https://github.com/vinnie1234/HomeAssistantAH` toe als eigen repository van het type *Integratie*.
2. Installeer *Albert Heijn* en herstart Home Assistant.
3. Ga naar *Instellingen → Apparaten & diensten → Integratie toevoegen → Albert Heijn*.

## Inloggen

Albert Heijn heeft geen login voor andere apps, dus de integratie logt in zoals de AH-app dat doet. Als je de
integratie of een account toevoegt, biedt het eerste scherm twee manieren om in te loggen. Vul er één in.

### A. Met het inlogadres, direct in Home Assistant

Na het inloggen geeft de inlogpagina van AH een adres dat begint met `appie://login-exit?code=` door aan de AH-app.
Een browser op een computer kan dat niet openen en laat het zonder melding vallen, dus in de adresbalk vind je het
niet. Eén regel in de console van de browser vangt het voor je op.

1. Open een privévenster (InPrivate/Incognito, **Ctrl+Shift+N**) en open daarin de link naar de inlogpagina van AH
   uit het installatiescherm (Chrome, Edge of Firefox). Log nog niet in. In een gewoon venster waarin je al bij AH
   bent ingelogd slaat de pagina het inloggen over, en is het adres weg voordat de regel hieronder het kan opvangen.
2. Druk op **F12** en open het tabblad **Console**.
3. Plak deze regel in de console en druk op **Enter**. De eerste keer vraagt de browser misschien of je plakken
   wilt toestaan: typ wat hij vraagt (bijvoorbeeld `allow pasting`) en plak de regel opnieuw.

   ```js
   (()=>{const f=window.fetch;window.fetch=async(...a)=>{const r=await f(...a);r.clone().text().then(t=>{const m=t.match(/appie:\/\/login-exit\?[^"'\\\s<;]+/);if(m)prompt('Copy / Kopieer:',m[0])}).catch(()=>{});return r};console.log('OK')})()
   ```

4. Log in met het AH-account dat je wilt toevoegen. Er verschijnt een venster met het adres
   `appie://login-exit?code=...`, al geselecteerd. Druk op **Ctrl+C**.
5. Plak het in Home Assistant bij **Inlogadres of code** en ga verder.

De code werkt één keer en maar een paar minuten, dus plak hem meteen. Is hij verlopen, begin dan opnieuw bij stap 1.
De regel leest alleen het antwoord van de inlogpagina in je eigen browser en laat het adres zien; hij stuurt nergens
iets naartoe.

### B. Met een refresh token uit het inlogscript

Handig als je het adres niet onder tijdsdruk wilt overnemen, of als je Home Assistant op een andere computer
instelt dan waarop je inlogt. Je hebt alleen Python 3.11 of nieuwer nodig.

1. Download de repository (of alleen `scripts/ah_login.py` en `custom_components/albert_heijn/const.py`, in dezelfde
   mappen).
2. Draai het vanuit de hoofdmap van de repository:

   ```bash
   python scripts/ah_login.py
   ```

3. Het script opent de inlogpagina van AH en toont dezelfde stappen als hierboven, met de regel voor de console.
   Plak het adres `appie://login-exit?code=...` uit het venster in het script.
4. Het script geeft een refresh token. Plak dat bij **Refresh token** in Home Assistant en ga verder.

Een refresh token werkt één keer. Home Assistant haalt er zijn eigen tokens mee op, dus plak het op één plek. Draai
het script opnieuw als je een nieuw token nodig hebt.

### Na het inloggen

1. Kies van welke persoon het account is. Dat is optioneel en kun je later wijzigen.
2. Bij het toevoegen van de integratie: kies wat hij moet doen en hoe ver terug hij kassabonnen moet lezen (zie
   [Opties](#opties)).

Daarna houdt de integratie zelf zijn login bij. Weigert AH die ooit, dan vraagt Home Assistant je om opnieuw in te
loggen, op dezelfde twee manieren.

### Meer accounts

Open de integratie en kies **AH-account toevoegen**. Elk account van het huishouden voeg je op dezelfde manier toe
en kun je aan een eigen persoon koppelen. Een account aan een andere persoon koppelen of opnieuw laten inloggen doe
je met **Persoon of login wijzigen** bij het account.

## Opties

Open de integratie en kies *Configureren*:

| Optie | Wat het doet |
| --- | --- |
| Kassabonnen uitlezen | Elke kassabon lezen: uitgaven, besparing, categorieën, het bonnetjesarchief. |
| Kassabonnen terug lezen tot | De eerste keer ook oudere bonnen lezen: alleen nieuwe, 3, 6, 12 of 24 maanden, of alles. Dat gebeurt op de achtergrond, 25 per 2 minuten. Kies je later verder terug, dan worden de ontbrekende alsnog gelezen. |
| Boodschappenadvies | Je koopgewoontes leren en advies geven wat je moet halen. |
| Categorieën in het advies | De categorieën waarvan producten worden geadviseerd. Laat weg waar je geen herinnering voor nodig hebt, zoals snoep. Geactiveerde Bonus Box-aanbiedingen worden altijd geadviseerd. Standaard staan ze allemaal aan. |
| Eerder gekochte producten | De producten lezen die je eerder kocht, met plaatjes en bonus. Regels op je bonnen worden eraan gekoppeld, voor hun plaatje en categorie. |

Nieuwe kassabonnen worden elke 5 minuten opgehaald (alleen de nieuwste pagina van de lijst); het account (berichten,
koopzegels, Bonus Box) elke 30 minuten, de bonus elke 3 uur en de eerder gekochte producten elke 6 uur.
`albert_heijn.refresh` leest alles meteen.

## Entiteiten

Het apparaat van het huishouden heeft de bonus, en de uitgaven en het advies van alle accounts samen. Elk account
heeft een eigen apparaat met de gegevens van dat account en de eigen uitgaven en het eigen advies.

| Entiteit | Huishouden | Account |
| --- | :-: | :-: |
| Bonusweek, Bonusaanbiedingen | ✓ | |
| Account, Bonuskaart, Ongelezen berichten, Koopzegels, Favoriete winkel, Bonus Box geactiveerd | | ✓ |
| AH Premium, Favoriete winkel open (binaire sensoren) | | ✓ |
| Eerder gekocht in de bonus | | ✓ |
| Uitgegeven deze week, Uitgegeven deze maand, Grootste categorie deze maand | ✓ | ✓ |
| Bespaard deze maand, Bespaard dit jaar, Totaal bespaard | ✓ | ✓ |
| Kassabonnen, Laatste kassabon, Vaste winkel | ✓ | ✓ |
| Boodschappenadvies, Koopgewoonten | ✓ | ✓ |

Lijsten (aanbiedingen, advies, gewoontes, regels van een bon) staan in de attributen, met plaatjes waar AH die heeft.
Ze worden niet in de geschiedenis bewaard, zodat de database klein blijft.

## Services

| Service | Wat het doet |
| --- | --- |
| `albert_heijn.refresh` | Alles nu lezen. |
| `albert_heijn.set_category` | Een product in een eigen categorie zetten, voor elk account. Een lege categorie gaat terug naar de automatische. |
| `albert_heijn.get_receipts` | Alle bewaarde kassabonnen, nieuwste eerst, van het huishouden of van één persoon, eventueel tussen twee datums. Geeft data terug. |
| `albert_heijn.get_receipt` | Eén kassabon met alle regels, categorieën en plaatjes van de producten. Geeft data terug. |
| `albert_heijn.get_previously_bought` | De producten die je eerder kocht, eventueel alleen die in de bonus. Geeft data terug. |
| `albert_heijn.get_product` | Alles wat AH van een product weet. Geeft data terug. |

Voorbeeld, in *Ontwikkelhulpmiddelen → Acties*:

```yaml
action: albert_heijn.get_receipts
data:
  since: "2026-01-01"
response_variable: receipts
```

## Ontwikkelen

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
bash scripts/check.sh   # ruff, opmaak en de tests
```

`scripts/probe.py` draait elke query van de integratie één keer tegen de echte API en toont de structuur van de
antwoorden: veldnamen, types en lengtes van lijsten, nooit je gegevens. Log ervoor in met
`python scripts/ah_login.py --env`, dat een refresh token in `.env` zet (niet in git), en draai dan
`python scripts/probe.py`. Met `--record` bewaart het ook de ruwe antwoorden in `scripts/probe_output/` (niet in git)
om testdata van te maken; daar staan wel je gegevens in.

## Licentie

MIT
