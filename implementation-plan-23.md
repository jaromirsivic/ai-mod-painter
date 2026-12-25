# Implementační plán 23: Fialové blikání, rozměry obdélníku, typ letadla a uložené klíčové body

Zdroj: nahrávka Watch Me `20261225-214551` (2:13, celá) z 2026-12-25.
Stav: **schválený a implementovaný 2026-12-25**.

Výsledek: na kopiích dvou skutečných renderů (EV-97 a dvojice Boeing 777-300ER s A380) fungovalo tažení bodu,
fialová, rozměry `126 x 37 px`, typy v popisku a uložení, načtení i restart sady. V úzkém okně se rozměry
zkrátí třemi tečkami. Zkouška běžela v okně mimo obrazovku se simulovanou myší, ručně v aplikaci to vyzkoušené
není. Snímek s více než dvěma letadly jsem v náhodných 1500 animacích nenašel, ten ověřují jen testy.

## Cíl

1. Ručně změněný bod bliká mezi svou barvou a **ostře fialovou**. Dnešní světle fialová vypadá růžově.
2. Se zapnutým **Show rectangle** ukáže stavový řádek **šířku a výšku** obdélníku.
3. Popisek bodu pod myší ukáže za jménem v závorce **typ letadla**.
4. V okně **Keypoints** (tlačítko **…**) půjde celé nastavení **uložit pod jménem a zase načíst**,
   stejně jako ve Filtru.

## Výchozí stav

- Blikání už v pracovní kopii je, ale není commitnuté (`image_view.py`, `animation_panel.py`, README, testy).
  Plán na něj navazuje a mění jen barvu. Rytmus zůstane: sekunda svou barvou, sekunda fialovou.
- Zaškrtnutí i polygony se už dnes ukládají při každé změně a přežijí restart. Chybí jen pojmenované sady.
- Testy a ruff na pracovní kopii prošly (593 testů).

## Jak to bude vypadat

| Místo | Dnes | Nově |
|---|---|---|
| Změněný bod | svoje barva / `#CC9EFF` | svoje barva / `#A000FF` |
| Stavový řádek | `1672 x 941 (…)  311 %  1530,794 #C8C5C7FF …` | `1672 x 941 (…)  311 %  rectangle 127 x 38 px  1530,794 #C8C5C7FF …` |
| Popisek bodu | `NOSETIP` | `NOSETIP (EV-97 Eurostar)` |
| Okno Keypoints, nahoře | – | `Saved keypoints [Choose saved keypoints ▾] [Save as…] [Delete]` |

Rozměry `127 x 38` jsou jen ilustrace, odhadnuté ze snímku nahrávky.

## Kroky

### 1. Ostře fialová: `ui/image_view.py`

- `DOT_CHANGED` změnit na `#A000FF`.
- Opravit slova „light violet“ v dokumentaci modulu, v nápovědě tlačítka Show Keypoints
  (`ui/animation_panel.py`) a v README (dvě místa).
- **Ověření:** upravený test blikání pro zelenou, oranžovou, šedou a červenou. V aplikaci na sněhu,
  tmavém pozadí a vedle obrázku.

### 2. Typ letadla v datech: `core/keypoints.py`

- `SceneAircraft` dostane `type`: pole `type` ze `scene.json`, a když chybí, `model_id`. Stejné pravidlo
  už používá filtr (`read_scene_facts`), proto bude na jednom místě pro oba.
- `Label` i `Box` dostanou typ svého letadla. Obdélníky půjdou od nejbližšího letadla.
- **Ověření:** testy na scénu s `type`, bez něj a se dvěma různými letadly.

### 3. Typ letadla v popisku: `ui/image_view.py`

- Každý řádek popisku bude `jméno (typ)`, i u kruhů motorů.
- Když jsou u kurzoru stejně pojmenované body dvou různých typů, ukážou se oba. Dnes splynou v jeden řádek.
  Dvě letadla stejného typu dál dají jeden řádek.
- **Ověření:** testy na jeden bod, víc bodů na sobě, dvě letadla a znaky `<`, `&` v názvu typu.

### 4. Rozměry obdélníku: `ui/main_window.py`

- Nový popisek ve stavovém řádku hned za zoomem, takže neskáče, když myš ukáže barvu pixelu.
- Čísla jsou pixely zobrazeného obrázku, zaokrouhlené na celé, nezávislé na zoomu.
- Je to velikost **celého nakresleného obdélníku**, i když přesahuje obrázek. Mění se i během tažení bodu.
- Víc letadel: nejbližší první (pořadí F1 až F5), letadla mimo obrázek až za nimi, nejvýš tři, zbytek jako počet:
  `rectangles: Boeing 747-400 310 x 95, EV-97 Eurostar 127 x 38 px`, případně na konci `+2`.
- Vypnutý Show rectangle nebo snímek bez obdélníku: popisek je prázdný.
- **Ověření:** testy na zapnutí a vypnutí, jiný snímek, posunutý bod, jiný zoom, dvě a pět letadel.

### 5. Uložené sady: nový `core/keypoint_sets.py`

- Sada obsahuje nezaškrtnutá jména a polygony včetně pořadí bodů a barev. Bez Qt.
- Zápis a čtení jako JSON, polygony přes stávající kód v `core/keypoint_polygons.py`. Poškozená sada se vynechá.
- **Ověření:** testy na uložení a načtení, prázdnou sadu, poškozený text a poškozenou jednu sadu.

### 6. Společný řádek s uloženými položkami: nový `ui/saved_row.py`

- Combo box, **Save as…**, **Delete** a jejich dotazy se přesunou z `ui/filter_dialog.py` do jednoho prvku,
  který použijí obě okna. Filtr se bude chovat stejně jako dnes.
- **Ověření:** stávající testy filtru projdou, upraví se v nich jen přístup k tlačítkům.

### 7. Okno Keypoints: `ui/keypoints_dialog.py` a `ui/main_window.py`

- Řádek bude nahoře přes celou šířku okna, okno se o něj zvýší.
- **Výběr v combo boxu** hned nastaví zaškrtnutí i polygony a překreslí obrázek.
- **Save as…** se zeptá na jméno. U existujícího jména se zeptá, zda ho přepsat. **Delete** se také zeptá
  a nechá zobrazené nastavení beze změny.
- Combo box ukazuje jméno sady, která přesně odpovídá tomu, co je naklikáno. Po změně se vyprázdní, jako u filtru.
- Když by načtení zahodilo něco, co v žádné sadě není, aplikace se nejdřív zeptá (viz Rozhodnuto).
- Jména, která současná složka modelů nemá, se do sady uloží také. Okno proto dostane všechna nezaškrtnutá
  jména, ne jen ta svoje.
- Sady se uloží do nastavení aplikace pod klíč `saved_keypoints`, hned vedle `saved_filters`.
- **Ověření:** testy na uložení, načtení, přepsání, smazání, odpověď No, restart aplikace a jinou složku modelů.

### 8. Dokumentace

- README: barva blikání, typ v popisku, rozměry ve stavovém řádku a uložené sady.
- CLAUDE.md se nemění: pravidla pro `scene.json` zůstanou jen v `core/keypoints.py`.

### 9. Celkové ověření

1. `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` (testy po částech souběžně).
2. V aplikaci na **kopii** animace z nahrávky (`2026-12-06-08-09-03-EGLL-approach`): posunout bod a zkontrolovat
   fialovou, zapnout Show rectangle a přečíst rozměry, najet na `NOSETIP`.
3. Uložit dnešní čtyři polygony jako sadu, odškrtnout vše, sadu načíst, restartovat a načíst znovu.
4. Snímek s více letadly: rozměry i popisky mají správné typy.

## Rizika

- **Dlouhý stavový řádek:** tři letadla s dlouhými názvy a k tomu barva pixelu a hlášení se do úzkého okna
  nemusí vejít. Ověřím, že řádek okno neroztáhne; jinak se text zkrátí a celý bude v nápovědě.
- **Přesun kódu z filtru** (krok 6) sahá na hotovou funkci. Hlídají ji stávající testy.
- **Nová jména bodů:** sada si pamatuje nezaškrtnutá jména, takže bod přidaný do modelů později bude
  ve všech sadách zaškrtnutý. Stejně se chová dnešní nastavení.

## Předpoklady

- „Žlutá“ v nahrávce je oranžová barva skrytého bodu. Bliká i šedý a červený bod.
- „V závodce“ v přepisu čtu jako „v závorce“.
- „Všechno, co si tady nakliká“ jsou zaškrtnutí i polygony s barvami, ne ruční posuny bodů. Ty patří ke
  snímku a zůstávají v `keypoints2d-manual.json`.
- Filtr podle minimální velikosti dál počítá jen část obdélníku uvnitř obrázku, a to z vypočtených bodů.
  U letadla přes okraj nebo s posunutým bodem se proto může od stavového řádku lišit.

## Rozhodnuto

1. **Víc letadel ve snímku:** ukážou se rozměry nejvýš tří.
2. **Načtení sady přes neuložené změny:** aplikace se nejdřív zeptá. Filtr se neptá.

## Commit

Jeden commit s kódem, testy, dokumentací a tímto plánem, až o něj požádáš. Bude v něm i dosud necommitnuté
blikání. `assets/prompts_old/` a `assets/scripts/` zůstanou mimo.
