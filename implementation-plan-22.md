# Implementační plán 22: Ruční úprava klíčových bodů

Zdroj: nahrávka Watch Me `20261225-112412` (3:33, celá) z 2026-12-25 a odpovědi v chatu
z téhož dne (kruh motoru, Ctrl+Z, tlačítko R, nabídka).
Stav: **schválený a implementovaný 2026-12-25**.

Výsledek: na kopiích dvou skutečných renderů (A380 a dvoumotorové letadlo) fungoval posun jednoho bodu i
skupiny, hromadné skrytí, Ctrl+Z, návrat na snímek i R. Nejpomalejší krok tažení trval 12 ms. Zkouška běžela
v okně mimo obrazovku se simulovanou myší, ručně v aplikaci to vyzkoušené není.

## Cíl

Se zapnutým **Show Keypoints** půjde klíčové body v obrázku myší posouvat a měnit jim viditelnost,
po jednom i po více najednou. Změněné body se hned uloží do nového souboru `keypoints2d-manual.json`
vedle `scene.json` a příště se z něj zase načtou. **Ctrl+Z** vrátí poslední úpravu, tlačítko **R** všechny.

## Ovládání

| Akce myší | Dnes | Nově se zapnutým Show Keypoints |
|---|---|---|
| Levé tlačítko na bodu a tažení | posun plochy | posune bod |
| Levé tlačítko mimo body a tažení | posun plochy | obdélník, který označí body uvnitř |
| Tažení jednoho z označených bodů | – | posune všechny označené |
| Ctrl + klik na bod | – | přidá bod k označeným, druhý klik ho odebere |
| Klik mimo body | – | zruší označení |
| Pravé tlačítko na bodu | nic | nabídka **Visible**, **Hidden**, **Reset**; platí pro všechny označené |
| Prostřední tlačítko a tažení, kolečko | posun, zoom | beze změny |

| Klávesa, tlačítko | Co udělá |
|---|---|
| **Ctrl+Z** | vrátí poslední úpravu, dalším stiskem tu před ní |
| **R** vedle Show Keypoints | po potvrzení zruší všechny ruční úpravy zobrazeného snímku |

- **Dosah bodu** je 8 px na obrazovce, stejně jako u popisku se jménem. Vybere se bod nejblíž kurzoru.
- **Body na sobě:** vybere se ten s nejnižším indexem, tedy první v `keypoints-simple.json`. Po jeho
  odtažení jde vzít další. Obdélník označí všechny body na daném místě.
- **Pravé tlačítko na neoznačeném bodu** označí jen tento bod a nabídka platí pro něj.
- **Bod při uchopení neposkočí** pod kurzor. Pouhý klik bez tažení nic neposune ani neuloží.
- **Označené body** mají kolem sebe bílý kroužek.
- **Reset** v nabídce vrátí jen označené body na vypočtené místo a viditelnost.
- Bez Show Keypoints posouvá levé tlačítko plochu jako dnes. Upravovat jdou jen zobrazené body.

### Ctrl+Z

- Vrací posun, změnu viditelnosti, Reset i R. Hromadná úprava se vrátí celá jedním stiskem.
- Vrácený stav se hned uloží. Když po vrácení nezbude žádná úprava, soubor zmizí.
- Historie platí pro zobrazený snímek. Přechod na jiný snímek nebo vypnutí Show Keypoints ji smaže, aby
  Ctrl+Z neměnilo něco, co není vidět.
- V textovém poli patří Ctrl+Z dál tomu poli.

### Tlačítko R

- Stojí mezi **Show Keypoints** a **…**.
- Zeptá se: „Reset all manual changes of keypoints in frame20? (5 keypoints)“, výchozí odpověď je **No**.
- Po **Yes** se všechny body snímku vrátí na vypočtené místo a viditelnost, i ty nezaškrtnuté, a soubor zmizí.
- Je aktivní, jen když jde body upravovat a zobrazený snímek má aspoň jednu ruční úpravu.

## Soubor `keypoints2d-manual.json`

```json
{
  "image_size": [1672, 941],
  "aircraft": [
    {
      "id": "aircraft-16",
      "keypoints": [
        {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.725, "visible": true},
        {"name": "WINGRIGHT_4", "x": 896.95, "y": 492.51, "visible": false}
      ]
    }
  ]
}
```

- Obsahuje **jen body, které uživatel změnil**. Letadlo se páruje podle `id` ze `scene.json`.
- `x`, `y` jsou pixely obrázku o velikosti `image_size` (z `output_size_px` ve `scene.json`), počátek je
  levý horní roh, přesnost tisícina pixelu. Když má zobrazená vrstva jiné rozlišení, přepočtou se.
- `visible` je `true` nebo `false`. Bod, který uživatel jen posunul, dostane vypočtenou viditelnost.
  Když ji nejde určit (model nemá `mesh-simple.json`), bude `null`, dokud ji uživatel nenastaví.
- **Mimo obrázek** se neukládá. Pozná se z `x`, `y` a `image_size` a bod je pak červený jako dnes.
- Zapisuje se po puštění tlačítka a po volbě v nabídce, přes dočasný soubor. S posledním bodem soubor zmizí.
  Soubor s jiným obsahem se nikdy nepřepíše a stavový řádek řekne proč. Stejně se chová `tags.json`.

## Kroky

### 1. Čtení a zápis: nový `core/manual_keypoints.py`

- Načtení, úprava a zápis souboru, bez Qt. Vzorem je `core/tags.py`.
- **Ověření:** testy na zápis a načtení, `null`, přepočet velikosti, zmizení prázdného souboru, chybný
  soubor zůstane beze změny.

### 2. Promítnutí ručních změn: `core/keypoints.py`

- `Dot` dostane letadlo, jméno a index bodu, aby se dal vybrat a uložit.
- `project` a `project_polygons` přijmou ruční změny. Bod je pak na ruční pozici s ruční viditelností.
- Posunou se s ním i popisek, polygony (třeba křídlo) a obdélník ze Show rectangle.
- Kruh motoru `MOTORSPHERE_n` se posune s bodem `MOTOR_n`, velikost se nemění a do souboru se nezapisuje.
- Filtr podle velikosti, zoom F1 až F6 a maska dál počítají z 3D modelu.
- **Ověření:** testy na bod, polygon, obdélník a kruh po posunu. Bez ručních změn je výsledek stejný jako dnes.

### 3. Myš: `ui/image_view.py`

- Výběr bodu, označení obdélníkem a s Ctrl, tažení, bílé kroužky a signály „posunuto“ a „pravé tlačítko“.
- Úpravy se zapínají zvenku. Vypnuté nechají chování myši beze změny.
- **Ověření:** testy na každý řádek tabulky ovládání při různém zoomu, na body na sobě a na klik bez tažení.

### 4. Propojení: `ui/main_window.py` a `ui/animation_panel.py`

- Během tažení se překreslují body i polygony. Jedno promítnutí trvá asi 7 ms (změřeno na A380
  z nahrávky, 60 bodů), takže to má být plynulé.
- Po puštění se uloží. Nabídka pravého tlačítka změní viditelnost nebo bod vrátí.
- Před každou úpravou se odloží předchozí stav ručních změn snímku. Ctrl+Z ho vrátí a uloží. Když se
  zápis nepovede, zůstane na obrazovce i v historii stav před úpravou.
- Tlačítko R přibude do řádku se Show Keypoints, dotaz bude stejného typu jako u Delete Selected.
- **Upravovat jde jen tehdy, když je posuvník klíčových bodů na stejném snímku jako obrázek** a neběží
  přehrávání. Jinak by se body upravovaly podle cizího obrázku. Levé tlačítko tehdy posouvá plochu.
- Jiný snímek nebo vypnutí Show Keypoints označení zruší.
- **Ověření:** testy na uložení do správné složky, načtení po návratu na snímek, hromadnou viditelnost a chybu zápisu.
  Ctrl+Z po posunu, viditelnosti, Resetu a R, víc kroků za sebou a po změně snímku. R: kdy je aktivní,
  odpověď No nic nezmění, Yes smaže úpravy.

### 5. Dokumentace

- README: ovládání, Ctrl+Z, tlačítko R a formát souboru v části Keypoints.
- CLAUDE.md: jméno a tvar `keypoints2d-manual.json` patří jen do `core/manual_keypoints.py`.

### 6. Celkové ověření

1. `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
2. V aplikaci na **kopii** animace z nahrávky (`2026-12-06-07-58-02-EGLL-approach`, `frame20`): posunout
   konec křídla, označit dva body obdélníkem jako v nahrávce, přesunout je, skrýt je, vrátit se přes Ctrl+Z, přepnout animaci a zpět, nakonec R.
3. Dvoumotorové letadlo: odtáhnout `MOTOR_0` a pak `MOTOR_1` ze stejného místa.

## Rizika

- **Změna zvyku:** se zapnutým Show Keypoints už levé tlačítko neposouvá plochu, jen prostřední.
- **Nový render do stejné složky:** ruční pozice zůstanou podle starého obrázku. Aplikace to nepozná.
- **Cessny 182 a 208:** `NOSETIP` a všechny čtyři body `MOTOR` leží na jednom místě. Podle pravidla nejnižšího
  indexu se jako první odtáhne `NOSETIP`.

## Předpoklady

- Přepis jména souboru zní „Keypoints2D.json … pomlčka manual.json“. Čtu to jako `keypoints2d-manual.json`,
  malými písmeny jako `keypoints-simple.json`.
- Nezaškrtnuté body se nekreslí, takže nejdou ani označit. Body za kamerou také ne.
- R maže úpravy jen zobrazeného snímku, ne celé animace ani jiných animací.
- Opak Ctrl+Z (Ctrl+Y) v plánu není.
- Velikost kruhů se teď neřeší, v nahrávce je odložená na později.

## Rozhodnuto

1. Kruh motoru se posouvá se svým bodem.
2. Přibude Ctrl+Z a tlačítko R s potvrzením.
3. Pravé tlačítko otevře nabídku.

Žádná otázka nezůstala otevřená.

## Commit

Jeden commit s kódem, testy, dokumentací a tímto plánem, až o něj požádáš. `assets/prompts_old/`
a `assets/scripts/` zůstanou mimo.
