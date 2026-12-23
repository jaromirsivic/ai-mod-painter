# Implementační plán 13: viditelnost klíčových bodů

Zdroj: zadání v chatu z 2026-12-22, po commitu `30525c1`.
Stav: **návrh 1, schválený a implementovaný 2026-12-22.** Otevřené otázky zůstaly bez
odpovědi, platí tedy navržené odpovědi: body modelu bez sítě jsou šedé, koule motorů beze změny.

Výsledek: síť má všech 18 modelů (10 až 60 tisíc trojúhelníků, 0,3 až 4,7 MB). Na 1 421
letadlech ze skutečných snímků se výpočet neshodl se Z-mapou u 1,4 % bodů, o kterých Z-mapa
rozhodne spolehlivě (podle modelu 0,5 až 2,4 %). Odchylka od plánu: části, kterým se s ohybem
mění výřezy (dva sloty B777-300ER), se exportují bez výřezů.

## Cíl

Show Keypoints u každého bodu ukáže, jestli je z kamery vidět, nebo ho zakrývá část letadla:

- **zelená** kulička = viditelný bod,
- **dnešní žlutooranžová** kulička = skrytý bod.

Musí to fungovat ve všech snímcích se `scene.json`, i když nemají žádný obrázek ani Z-mapu
(ve vzorku 320 animací měl Z-mapu vždy jen 1 snímek ze 40).

## Řešení ve zkratce

1. `prepare-keypoints` v `airplane-models` vyexportuje z `plane.blend` zjednodušený povrch
   letadla do `mesh-simple.json` vedle `keypoints-simple.json`.
2. Aplikace vede od kamery k bodu úsečku. Protne-li povrch víc než **0,3 m** před bodem, je
   bod skrytý. Tolerance je nutná, protože některé body leží kousek pod povrchem.

## Co ukázala zkouška

Prototyp na 4 modelech z 18, pro každý 60 skutečných snímků (asi 3 000 bodů). Výsledek jsem
porovnal se Z-mapou letadla (`aircraft_<id>_sun.z.png`).

| Model | Celý model | Zjednodušený | Neshoda se Z-mapou |
|---|---|---|---|
| Cessna 182 | 89 tis. trojúhelníků | 10 tis. | 0,7 % |
| Boeing 737-800 | 483 tis. | 19 tis. | 1,0 % |
| ATR 72-600 | 471 tis. | 19 tis. | 2,0 % |
| Airbus A380 | 791 tis. | 60 tis. | 1,1 % |

- **Co neshoda měří:** jen body, u kterých dává všech 3 × 3 okolních pixelů Z-mapy stejnou
  odpověď (55 až 63 % bodů). Zbytek leží na hraně obrysu a Z-mapa o něm spolehlivě nerozhodne.
- **Vnitřek letadla se musí nejdřív odstranit.** Bez toho zjednodušení selhalo (neshoda
  s celým modelem kolem 10 %). Špatně dopadlo i příliš silné zjednodušení: A380 na 32 tis.
  trojúhelnících měl neshodu 14 %. Export proto musí kvalitu sám měřit.
- **Klapky, podvozek a kormidla** zatím není nutné nastavovat podle snímku. Ze 1 683 bodů
  bylo špatně 12 se základní pózou a 7 s pózou ze `scene.json`.
- **Ohyb křídel** byl ve všech 367 prověřených letadlech nulový. Export ho přesto podporuje,
  protože klíčové body ho podporují také.
- **Rychlost** v čistém Pythonu bez další knihovny: 2 až 8 ms na snímek. Při prvním zobrazení
  modelu navíc jednorázově asi 0,05 až 0,35 s na načtení a přípravu.

## Formát `mesh-simple.json`

Proti návrhu z chatu je tu jedna změna. Síť je větší, než jsem odhadoval (řádově 10 až 60 tisíc
trojúhelníků místo několika tisíc), a s úplnými vrcholy pro každý ohyb by měla desítky MB. Pro
ohyby se proto ukládají **jen vrcholy, které se pohybují**.

```json
{
  "triangles": [[0, 1, 2], [0, 2, 3]],
  "vertices": [[1.719, -0.055, 0.896]],
  "moving": [812, 813],
  "samples": [
    {"bend_deg": -8.0, "vertices": [[23.65, -16.65, -1.98], [23.7, -16.6, -1.97]]}
  ]
}
```

- `vertices`: všechny vrcholy při ohybu 0, v metrech vůči kořeni letadla (X dozadu, Y doprava,
  Z nahoru), zaokrouhlené na milimetry.
- `moving`: indexy vrcholů, které ohyb posouvá. `samples[].vertices` má stejné pořadí.
- `samples`: ohyb po 4° v mezích modelu, vždy včetně 0. Mezi kroky se poloha dopočítá
  lineárně; naměřená chyba je nejvýš 9 mm. Model bez ohybu má `moving` i `samples` prázdné.
- Odhad velikosti: asi 0,3 MB (Cessna) až 5 MB (A380).

## Kroky

### Část A: export (`D:\git\airplane-models\prepare-keypoints`)

Složka není v gitu, takže před úpravou zálohuji `prepare_keypoints.py` a `README.md`.

#### A1. `prepare_keypoints.py`: povrch letadla

- Vezmou se objekty typu mesh, které patří pod kořen letadla a jsou vidět v renderu, bez
  klíčových bodů a jejich koulí.
- Nechají se jen trojúhelníky viditelné zvenku: ze středu trojúhelníku se vyšle 24 paprsků do
  různých směrů a aspoň jeden musí uniknout. Tím zmizí kabina a vnitřní stěny.
- Povrch se zjednoduší a jeho vrcholy se navážou na původní povrch, aby se pohybovaly
  s ohybem křídel.

#### A2. Kontrola kvality v exportu

- Zkusí se postupně 10, 20, 40, 60 a 80 tisíc trojúhelníků. Použije se první síť, která se
  s celým modelem neshodne nejvýš u **2 %** bodů při pohledech z mnoha směrů a vzdáleností.
- Když nevyhoví žádná, export modelu skončí chybou a `mesh-simple.json` se nezapíše.
- Ve výpisu modelu přibude počet trojúhelníků, neshoda a velikost souboru.
- **Ověření:** spustit pro všech 18 modelů. `keypoints-simple.json` musí zůstat beze změny.

#### A3. `README.md` exportu

- Popis souboru, formátu a kontroly kvality.

### Část B: výpočet v aplikaci

#### B1. Nový modul `core/occlusion.py`

- Čistá geometrie bez jmen souborů a bez Qt:
  - `Occluder(vertices, triangles)` postaví strom obalových kvádrů (BVH);
  - `hides(eye, point, tolerance) -> bool` zjistí, jestli je mezi okem a bodem povrch.
- **Ověření** v `tests/test_occlusion.py`: stěna před bodem, za bodem a mimo úsečku; bod
  0,2 m a 0,4 m za stěnou; kamera blíž než tolerance; trojúhelník s nulovou plochou; výsledek
  stromu se shoduje s hrubou silou na náhodné síti.

#### B2. `core/keypoints.py`: načtení a výsledek

- `MESH_FILE = "mesh-simple.json"`, načtení s kontrolou tvaru a cache podle času změny,
  stejně jako u `keypoints-simple.json`. Hotové stromy se drží pro posledních 8 dvojic
  model + ohyb.
- Použije se stejný ohyb jako u klíčových bodů (zaokrouhlený na 0,25°).
- Kamera se převede do souřadnic letadla, takže strom platí pro všechny snímky animace.
  Tolerance 0,3 m se přepočte měřítkem letadla.
- `Projection.dots` ponese místo dvojice `(x, y)` záznam `Dot(x, y, hidden)`, kde `hidden` je
  `True`, `False` nebo `None` (neznámé). Dnešní tvar se nezachovává (CLAUDE.md).
- Chybějící nebo vadná síť není chyba: body se vykreslí jako neznámé a stavový řádek řekne
  `Keypoints: no mesh-simple.json for <model>`.
- **Ověření** v `tests/test_keypoints.py`: bod před sítí a za ní, posunuté a otočené letadlo,
  ohyb mezi dvěma vzorky, chybějící a vadný soubor, přepsaný soubor se načte znovu.

### Část C: zobrazení

#### C1. `ui/image_view.py` a `ui/main_window.py`

- Viditelný bod zelený, skrytý v dnešní barvě, neznámý šedý. Velikost a tmavý okraj zůstávají.
- Skryté body se kreslí první, aby nepřekryly viditelné.
- **Ověření:** testy barev ve vykresleném obrázku, pořadí kreslení a zprávy ve stavovém řádku.

#### C2. Dokumentace

- README, sekce Keypoints: význam barev, `mesh-simple.json`, tolerance a omezení.
- `CLAUDE.md`: `mesh-simple.json` patří mezi soubory, které zná jen `core/keypoints.py`.
- Docstringy dotčených modulů.

### Kontroly a commit

- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Porovnání se Z-mapou pro **všech 18 modelů** jednorázovým skriptem mimo repozitář. Cíl:
  neshoda nejvýš 3 % u bodů, o kterých Z-mapa rozhodne spolehlivě. Horší modely nahlásím.
- Ručně v aplikaci: snímek s obrázkem zblízka a zdálky, posuvník klíčových bodů přes všech
  40 snímků, plynulost.
- Commit na větvi až po vašem schválení.

## Rizika a omezení

- **14 modelů není vyzkoušených.** Některý může potřebovat víc trojúhelníků nebo jiný výběr
  objektů. Odhalí to kontrola v A2 a porovnání se Z-mapou.
- **Body na obrysu** (hrana křídla, špička ocasu) mohou při malém pohybu kamery přeskakovat
  mezi zelenou a žlutou.
- **Pohyblivé části** zůstávají v póze uložené v `plane.blend`. Bod těsně u vysunuté klapky
  nebo podvozku může občas vyjít špatně.
- **Po úpravě `plane.blend`** je nutné export spustit znovu, stejně jako dnes u bodů.
- **První zobrazení velkého modelu** může aplikaci na zlomek sekundy zdržet.

## Předpoklady

1. Bod zakrývá jen **vlastní letadlo**. Mraky, terén a jiná letadla se nepočítají.
2. Stejný výpočet platí pro **všechny snímky**, i když Z-mapu mají. Z-mapa slouží jen ke
   kontrole při vývoji.
3. Sklo oken se počítá jako neprůhledný povrch.

## Otevřené otázky

1. **Model bez `mesh-simple.json`:** kreslit body šedě (můj návrh), nebo v dnešní barvě?
   Dnešní barva by nově znamenala „skrytý“, takže by byla zavádějící.
2. **Koule motorů** (tyrkysové obrysy): nechat beze změny (můj návrh), nebo je také barvit?
   Bod `MOTOR_n` ve středu koule barvu dostane tak jako tak.
