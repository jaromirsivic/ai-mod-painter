# Implementační plán 12: skok na stránku a vzdálenost od kamery

Zdroj: nahrávka Watch Me `20261221-024248` z 2026-12-21 (0–84 s), po commitu `0c6a217`
("Add a keypoint slider to draw the keypoints of another frame").
Stav: **návrh 1, schválený a implementovaný 2026-12-21.** Otevřené otázky jste
nechal na mně, platí tedy navržené odpovědi: `∞` pro oblohu, skok jen Enterem, šipky
↑ ↓ v poli stránky nic nedělají.

## Cíl

Nahrávka chce dvě nezávislé věci.

1. **Skok na libovolnou stránku.** Dnes se dole pod seznamem (`page 2 / 151 · 15007
   animations`) dá pohybovat jen šipkami ‹ ›. Číslo stránky má jít přímo přepsat.
   Po potvrzení se seznam přepne na tu stránku.
2. **Vzdálenost od kamery pod kurzorem.** Když má zobrazený snímek `render.z.png`, ukáže
   stavový řádek při pohybu myši po obrázku vzdálenost bodu pod kurzorem od kamery,
   v metrech na dvě desetinná místa (`2177.29 m`).

Jak jsem nahrávku pochopil: šipka #6 v 51 s míří do stavového řádku za zoom
(`82 %`), tedy k údaji o pixelu pod kurzorem (`x,y #RRGGBBAA`). Vzdálenost proto přidám
na jeho konec.

## Jak je to teď

- **Stránkování:** `ui/animation_panel.py` má `_page_label` (QLabel) mezi tlačítky `‹`
  a `›` a `set_page(index)` stránku omezí na platný rozsah a překreslí seznam. Okenní
  klávesy (šipky, A, D, S) se v textovém poli (`QLineEdit` s fokusem) nespouštějí
  (`MainWindow.eventFilter`).
- **Stavový řádek:** `MainWindow._on_hover_changed` píše do `pixel_label`
  `x,y  #RRGGBBAA` pro pixel složeného obrázku pod kurzorem.
- **`render.z.png`**, ověřeno na skutečném snímku z `render_new` a v
  `airplane-models-custom-engine/PLAN_EXPORT_ZJSON_ZPNG.md`:
  - RGBA s 8 bity na kanál, ve stejném rozlišení jako snímek (1672 × 941).
  - Vzdálenost od středu kamery v celých centimetrech: `R·65536 + G·256 + B`.
  - Alfa 255 = konečná vzdálenost. `FF FF FF FF` = 16 777 215 cm nebo víc (omezeno).
  - `FF FF FF 00` (alfa 0) = nekonečno (obloha).
  - Kontrola: všech 15 801 vzorků z `render.z.json` (mřížka 8 × 8 px, centimetry na dvě
    desetinná místa) se po zaokrouhlení shoduje s pixely `render.z.png`.
- `.z.png` vrstvy jsou ve výchozím nastavení skryté (`layer_presets.py`). Obrázek se
  tedy do cache nenačítá, dokud ho uživatel nezapne.

## Kroky

### Část A: skok na stránku

#### A1. `ui/animation_panel.py`: pole s číslem stránky

- Pager bude `‹  [ 2 ] / 151 · 15007 animations  ›`. `_page_label` se rozdělí na:
  - `page_edit`: úzký `QLineEdit` (asi na 5 číslic, zarovnaný doprava), `QIntValidator`
    1…počet stránek, tooltip „Type a page number and press Enter“;
  - `_page_label` se zbytkem textu `/ 151 · 15007 animations`.
- **Enter** zavolá `set_page(číslo − 1)` a vrátí fokus do seznamu, aby hned fungovaly
  šipky ↑ ↓.
- Prázdné nebo neplatné pole nebo **Esc** vrátí číslo aktuální stránky a fokus jde do
  seznamu. Při odchodu z pole bez Enteru se také vrátí aktuální číslo (nic se nepřepne).
- `_update_pager` nastaví validátor na aktuální počet stránek a do pole napíše aktuální
  stránku. Bez otevřené složky je pole zakázané.
- Skok jde přes `set_page`, takže se chová stejně jako ‹ ›. Alt+S se při změně stránky
  zastaví tak, jak je to dnes.
- **Ověření:** testy v `tests/test_main_window.py`:
  - 250 animací: napsat `3` a Enter → stránka 3, první řádek `anim200`, fokus v seznamu.
  - Pole nepustí `0`, `4` ani písmena. Esc vrátí `1`.
  - Písmena A, D, S a šipky ←/→ v poli nic neschvalují, neoznačují ani nepřepínají snímky.
  - Po Reload (stránka 1) a po ‹ › pole ukazuje správné číslo.

### Část B: vzdálenost od kamery

#### B1. `core/layer_presets.py`: jméno vrstvy

- `DEPTH_LAYER = layer_key("render.z.png")`, vedle `AIRCRAFT_LAYER`. Jméno obrázku tak
  zůstane jen v tomto modulu (CLAUDE.md). Docstring modulu o něj doplním.

#### B2. Nový modul `core/depth.py`: dekódování

- Modul nezná žádná jména souborů, jen formát:
  - `distance_cm(image: QImage, x: int, y: int) -> int | None`: `None` pro alfa 0
    (nekonečno), jinak `R·65536 + G·256 + B`;
  - `format_distance(cm: int | None) -> str`:
    - `2177.29 m` (cm / 100, dvě desetinná místa, desetinná tečka jako zbytek aplikace);
    - `∞` pro nekonečno;
    - `≥ 167772.15 m` pro omezené maximum `FF FF FF`.
- Cache dekóduje do `ARGB32_Premultiplied`. U alfa 255 to hodnoty RGB nemění a u alfa 0
  stačí poznat nekonečno. Stačí tedy obrázek z cache, není potřeba vlastní načítání.
- **Ověření:** testy v `tests/test_depth.py` na bajtech z formátu rendereru:
  - `01 00 00 FF` → 65 536 cm → `655.36 m`;
  - `03 52 81 FF` → 217 729 cm → `2177.29 m`;
  - `FF FF FF FF` → `≥ 167772.15 m`;
  - `FF FF FF 00` → `∞`;
  - PNG zapsaný a znovu načtený přes `image_cache.decode` dá stejné hodnoty.

#### B3. `ui/main_window.py`: načítání a stavový řádek

- **Načtení:** `_refresh` přidá `render.z.png` zobrazeného snímku (když ho snímek má)
  do `cache.request(...)`, i když je vrstva skrytá. Načítá se na pozadí, obrázek se kvůli
  tomu nezdrží (není mezi `needed`).
- **Stavový řádek:** `_on_hover_changed` za `x,y  #RRGGBBAA` přidá dvě mezery a vzdálenost,
  když:
  - zobrazený snímek má `render.z.png`;
  - obrázek je už v cache.
  Bod se přepočítá poměrem velikostí (`x · šířka_z / šířka_obrázku`, totéž pro y). Při
  stejném rozlišení (dnešní data) jde o tentýž pixel.
  Bez `render.z.png` zůstane řádek jako dnes.
- **Pozdní načtení:** `_on_image_loaded` po načtení `render.z.png` zobrazeného snímku
  zavolá `_on_hover_changed(view.hover_point())`, aby se vzdálenost objevila i bez
  dalšího pohybu myši.
- **Ověření** v `tests/test_main_window.py` (stejný postup jako stávající test
  `pixel_label`):
  - Strom se snímkem s `base.png` a `render.z.png` (pixel 0,0 = 217 729 cm, pixel 1,0 =
    alfa 0). Najetí na 0,0 → `0,0  #...  2177.29 m`, na 1,0 → `… ∞`.
  - Vrstva `render.z.png` zůstane skrytá a obrázek se nemění.
  - Snímek bez `render.z.png` → řádek bez vzdálenosti (stávající test beze změny).
  - Obrázek 8 × 4 nad `render.z.png` 4 × 2 → bod se přepočítá poměrem.

### Dokumentace

- README:
  - řádek **Left panel**: číslo stránky jde přepsat;
  - řádek **Status line** v tabulce: vzdálenost od kamery z `render.z.png`;
  - krátký odstavec o formátu (centimetry v RGB, `∞`, horní mez).
- Docstringy `animation_panel.py`, `main_window.py`, `layer_presets.py` a nového
  `depth.py`.

### Kontroly a commit

- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Ručně na `render_new`:
  - skočit na stránku 100 a zpět na 1;
  - na snímku najet myší na letadlo, terén a oblohu. Porovnat se `render.z.json` v bodě
    na mřížce 8 px (např. 0,0 → `2177.29 m` u `2026-12-06-08-19-44-EGLL-approach`).
- Dva commity (stránka, vzdálenost) na větvi, až po vašem schválení.

## Rizika

- **Paměť:** `render.z.png` se načítá u každého zobrazeného snímku (asi 6 MB dekódovaně
  při 1672 × 941). Cache má limit 1,5 GiB a LRU, takže to nevadí. Při přehrávání se
  načítá jen pro zobrazený snímek, ne do předstihu.
- **Fokus po skoku:** po Enteru jde fokus do seznamu. Kdo by chtěl psát další číslo,
  musí do pole kliknout znovu.
- **Starší rendery** bez `.z.png` nebo se `.z.json` v metrech: vzdálenost se prostě
  nezobrazí, `.z.json` se nečte.

## Předpoklady

1. Vzdálenost se bere **jen z `render.z.png`**, jak říkáte v nahrávce. Ostatní `.z.png`
   (`render_scene.z.png`, `render_aircraft.z.png`, `aircraft_…z.png`) se nepoužijí, ani
   když je zobrazená jejich vrstva.
2. Údaj se ukazuje **bez ohledu na to, které vrstvy jsou zapnuté**, pokud snímek
   `render.z.png` má.
3. Hodnota je **vzdálenost od středu kamery** (ne osová hloubka), jak ji zapisuje
   renderer. Ukazuje se, jak je uložená, nic se nepřepočítává.
4. Formát `2177.29 m`: desetinná tečka, bez oddělovače tisíců, stejně jako ostatní
   anglické texty aplikace.

## Otevřené otázky

1. **Obloha (nekonečno):** ukázat `∞` (můj návrh), nebo nic?
2. **Pole stránky:** stačí potvrzení Enterem (můj návrh), nebo má skočit i po odchodu
   z pole (kliknutí jinam)?
3. **Šipky ↑ ↓ v poli stránky:** mají měnit číslo stránky o jedna, nebo nechat výchozí
   chování textového pole (nic)? Navrhuji nic, ‹ › to umí.
