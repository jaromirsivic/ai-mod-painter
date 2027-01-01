# Plán 38: Zmenšená hloubka `z.jxl`

Stav: **hotovo**, naprogramováno podle tohoto plánu.

## Cíl

- **Část A:** Compress a Export umí uložit hloubku s krokem, například jen každý 4. pixel, do souboru `z.jxl`.
- **Část B:** aplikace i webový prohlížeč si chybějící vzdálenosti dopočítají bikubicky z dekódovaných centimetrů,
  nikdy z R, G, B.

| Soubor | Compress (složka snímku) | Export (`data/<animace>`) |
|---|---|---|
| `render.z.jxl`, plná velikost, bezeztrátově | zůstává jako dnes | už se nevydává |
| `z.jxl`, každý `n`-tý pixel, bezeztrátově | **nový** | **nový**, místo `render.z.jxl` |

## Část A: Compress a Export

- **Vzorky** jsou `hloubka[::n, ::n]`, první je pixel 0, 0. Nic se neprůměruje, průměr by mísil letadlo s pozadím.
- **Krok** je pole 1 až 16 v obou dialozích, výchozí 4. Pamatuje se jeden společný: když je v obou stejný, Export
  hotový `z.jxl` jen zkopíruje. Krok 1 je plná velikost.
- **Compress** PNG dál maže, plná hloubka ale zůstává v `render.z.jxl`. `z.jxl` se před smazáním PNG přečte a
  porovná jako ostatní soubory. U animace už komprimované, které `z.jxl` chybí nebo má jiný krok, ho udělá
  z `render.z.jxl`; nic jiného v ní nezmění.
- **Export** zkopíruje `z.jxl` s krokem z dialogu. Když chybí nebo má jiný, udělá ho z `render.z.jxl`, u nekomprimované
  animace z `render.z.png`. Složku s rendery nemění. Krok se zapíše do `export-log.txt`.
- Krok se do indexu nezapisuje, plyne z velikosti `z.jxl` a fotky.
- Hloubku, která je sama výrazně menší než scéna, Compress a Export odmítnou. Dnes by ji doplnily opakováním kraje a
  Compress by originál smazal.

## Výpočet (část B)

**Cílová velikost** je velikost `render-photo`, když není, tak `render` (PNG i JXL). Když není ani jeden, zůstane
hloubka ve své velikosti.

**Kdy je hloubka zmenšená:** když je v obou osách aspoň 1,5krát menší než cíl. Hloubka, které chybí jen pár sloupců
nebo řádků, se dál bere jako dnes.

**Krok** se počítá pro každou osu zvlášť, z počtu vzorků zaokrouhleného nahoru i dolů: 941 řádků dá po 4 pixelech
236 i 235 vzorků. Když nevyjde celý, bere se `W / w`. Jistý je, dokud je vzorků v ose aspoň tolik, kolik je krok.

**Poloha vzorků:** vzorek `i` leží přesně na pixelu `i * s`, tedy `z[::4, ::4]`. Hotové funkce na změnu velikosti
(`cv2.resize`) počítají se středem bloku a výsledek posunou o 1,5 pixelu, proto se nepoužijí.

Pro každý pixel:

1. Dekódovat 4 x 4 okolní vzorky na centimetry. Za okrajem se opakuje krajní vzorek.
2. Spočítat bikubickou hodnotu (Catmull-Rom, a = -0,5).
3. Omezit ji na rozsah 4 nejbližších vzorků. Bez toho kubika na hranách přestřeluje: v jednom snímku vyšlo až
   7 857 pixelů se zápornou vzdáleností.
4. Místo toho vzít nejbližší vzorek, když je mezi 16 vzorky obloha (alfa 0) nebo `FF FF FF` (platí i pro vše dál),
   nebo když se 4 nejbližší liší o víc než 25 %. To je hrana, třeba křídlo před krajinou, a průměr by byl
   vzdálenost místa, kde nic není.
5. Zaokrouhlit na celé centimetry, polovinu nahoru.

Pixel, který vzorek má, dostane přesně jeho hodnotu.

### Ověřeno na skutečných datech

10 snímků z `render_new`, 1672 x 941, krok 4, chyba proti původní hloubce v plné velikosti:

| Postup | Medián chyby | 90 % pixelů do | Pixelů s chybou nad 1 % | Nad 10 % |
|---|---|---|---|---|
| Nejbližší vzorek | 0,219 % | 1,63 % | 12,6 % | 1,80 % |
| Čistá bikubika | 0,030 % | 1,41 % | 9,0 % | 2,17 % |
| S omezením rozsahu | 0,028 % | 1,14 % | 8,0 % | 1,85 % |
| **S omezením a hranami** (použito) | **0,028 %** | **1,02 %** | **7,5 %** | **1,58 %** |

- Bikubika přímo nad R, G, B: chyba nad 10 % u 14 % pixelů (12 snímků). Potvrzuje, že se musí nejdřív dekódovat.
- Posun o 1,5 pixelu z `cv2.resize`: medián chyby 0,149 % místo 0,012 % (3 snímky bez oblohy).
- Zbylé velké chyby jsou na hranách a v tenkých detailech, které ve vzorcích vůbec nejsou. Ty nedopočítá nic.
- Velikost souboru hloubky, průměr z 12 snímků: 997 kB celý, 292 kB s krokem 2, 88 kB s krokem 4.

## Kroky

### A1. Compress

`core/depth.py` (výběr vzorků), `core/layer_presets.py` (název `z.jxl`), `core/compress.py`, `ui/compress_dialog.py`

- **Ověření:** `test_compress.py`: vzorky přesně sedí, `render.z.jxl` zůstává plný, jiný krok změní jen `z.jxl`,
  přerušený běh, zápis, který selže, nic nesmaže, odmítnutá malá hloubka.

### A2. Export

`core/export.py`, `ui/export_dialog.py`, `ui/main_window.py` (společný krok v nastavení)

- **Ověření:** `test_export.py`, `test_export_viewer.py`: ve složce je `z.jxl` a není `render.z.jxl`; export před a po
  Compress je stejný; jiný krok než v Compress; krok v logu; dialog si ho pamatuje.

### B1. Výpočet v Pythonu

`core/depth.py`

- Jedna funkce pro zvolené sloupce a řádky. Používá ji celý obraz i jediný pixel pod kurzorem, takže se nemohou rozejít.
- **Ověření:** `test_depth.py`: pixely se vzorkem beze změny, lineární plocha, obloha, `FF FF FF`, skok vzdálenosti, různé
  kroky, okraje, malé obrázky, jeden pixel stejně jako celek.

### B2. Aplikace

`core/layer_presets.py`, `core/resolution.py`, `ui/main_window.py`

- Vzdálenost se bere z `render.z.png`, pak `render.z.jxl`, pak `z.jxl`.
- `z.jxl` je vrstva úplně dole a skrytá. Zmenšená hloubka neurčuje velikost plátna; když je vidět, kreslí se dopočítaná.
- Stavový řádek počítá jen pixel pod kurzorem, Camera focus dostane plné vzdálenosti.
- Varování o různých velikostech `z.jxl` vynechá.
- **Ověření:** `test_main_window.py`, `test_layer_presets.py`, `test_resolution.py`.

### B3. Webový prohlížeč

- `data/dataset.ts`: vrstva hloubky je `z.jxl`. Nový `data/depth.ts`: stejný výpočet jako v B1.
- Vzdálenost i barva pod kurzorem jsou z dopočítané hodnoty.
- Zobrazená hloubka se kreslí dopočítaná, ale jen když ji nezakrývá fotka. Pixely se berou ze skriptů
  `viewer/data/pixels`, obrázky ze složky prohlížeč číst nedovolí.
- Náhradní velikost, když chybí data složky, je z fotky, ne z prvního načteného obrázku.
- **Ověření:** `tests/viewer_golden.py` a `golden.test.ts` porovnají výpočet s Pythonem na celé centimetry, dál
  `npm run check`, `npm test`, `npm run build`.

### C. Dokumentace a kontroly

- `README.md`: nový soubor, krok, poloha vzorků a postup dopočtu pro toho, kdo čte dataset bez prohlížeče. `CLAUDE.md`:
  název `z.jxl` a výpočet na dvou místech.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška na kopii skutečné animace: Compress, Export, aplikace a stránka prohlížeče.

## Dopady

- **Starší exporty** mají `render.z.jxl` a nový prohlížeč v nich hloubku nenajde. Převod se nepíše (`CLAUDE.md`), stačí
  je vydat znovu.
