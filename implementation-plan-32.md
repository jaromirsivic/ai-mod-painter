# Implementační plán 32: Export datasetu

Zdroj: nahrávka Watch Me `20261229-095602` a odpovědi v chatu, obojí z 2026-12-29.
Stav: **schválený a hotový 2026-12-29**, necommitnutý.

## Cíl

Nové menu **Export → Export…** otevře okno, ve kterém uživatel vybere cílovou složku, kvalitu obrázků a rozsah animací.
Export pak pro každou vyfiltrovanou animaci v rozsahu vytvoří v cíli složku s obrázky v JPEG XL, maskou letadel, scénou
a klíčovými body ve 2D.

## Co vznikne

```
<cílová složka>/<název animace>/
  render-photo.jxl          z render-photo.png
  render.z.jxl              z render.z.png
  mask.jxl                  maska letadel jako po stisku M, s alfa kanálem
  scene.json                beze změny zkopírovaný ze složky snímku s obrázky (typicky frame20)
  keypoints2d.json          klíčové body téhož snímku ve 2D
  scene-animation.json      scene.json ze všech klíčových snímků
  keypoints2d-animation.json  keypoints2d.json ze všech klíčových snímků
<cílová složka>/export-log.txt  co se exportovalo, co ne a proč
```

`keypoints2d.json`:

```json
{
  "image_size": [1672, 941],
  "aircraft": [
    {
      "id": "aircraft-18",
      "model_id": "…",
      "keypoints": [
        {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.725, "visible": true, "distance": 41.873},
        {"name": "MOTORSPHERE_1", "x": 588.104, "y": 487.950, "visible": false, "distance": 38.206, "radius": 29.871}
      ]
    }
  ]
}
```

- `x`, `y` a `radius` jsou v pixelech, `radius` mají jen koule.
- `visible` je `true`, nebo `false`, když bod zakrývá jeho vlastní letadlo. U koule rozhoduje její střed. Jiná
  hodnota nenastane, protože bez `mesh-simple.json` se export nespustí.
- `distance` je přímá vzdálenost bodu od kamery v metrech, u koule vzdálenost jejího středu. Měří se stejně jako
  v `render.z`, tedy od středu kamery.

`scene-animation.json` je `{"scenes": [FRAME0_SCENE_JSON, FRAME1_SCENE_JSON, …]}` a `keypoints2d-animation.json` obdobně
`{"frames": [FRAME0_KEYPOINTS2D_JSON, …]}`. Obě pole jsou v pořadí snímků (`frame2` před `frame10`).

## Rozhodnuto

1. **Hloubka a maska jsou ve výchozím stavu bezeztrátové**, fotka ztrátová s kvalitou 90 %. Volba zůstane u všech tří
   a při ztrátové hloubce nebo masce okno ukáže varování.
2. **Body mají viditelnost a vzdálenost od kamery**, viz `visible` a `distance` výše.
3. **Animace bez `render-photo.png` se neexportuje** a vypíše se v logu.
4. **Modely se zkontrolují hned na začátku.** Když některému chybí `mesh-simple.json`, uživatel se to dozví po otevření
   okna, ne až z výsledku.

Důvod bodu 1: vzdálenost v centimetrech je v `render.z.png` jedno číslo rozdělené do R, G a B, takže malá změna barvy
znamená chybu v kilometrech. Změřeno na 4 skutečných animacích (ffmpeg s libjxl, distance 1.0, což odpovídá kvalitě 90):

| | Ztrátově 90 % | Bezeztrátově |
|---|---|---|
| `render.z`: pixely se správnou vzdáleností | 0,1 až 0,4 % | 100 % |
| `render.z`: medián chyby | 5,9 až 7,2 km | 0 |
| `render.z`: velikost | 324 až 1193 KB | 430 až 1770 KB |
| maska: neprůhledné pixely s přesnou barvou palety | 2 až 12 % | 100 % |
| maska: velikost | 4 až 9 KB | 2 až 4 KB |
| `render-photo`: velikost | 57 až 473 KB | 912 až 2138 KB |

## Kroky

### 1. Kodér JPEG XL

`pyproject.toml`, `uv.lock`, nový `src/ai_mod_painter/core/jxl.py`

- OpenCV ani Qt v projektu JPEG XL zapsat neumí. Návrh je knihovna `imagecodecs` (BSD, asi 19 MB pro Windows, pracuje
  přímo s numpy, má balíčky pro Windows, Linux i macOS). Menší alternativa je `pillow-jxl-plugin` (asi 5 MB a Pillow).
- `encode(pixels, quality)`: kvalita 1 až 100, `None` znamená bezeztrátově. Modul nezná jména souborů.
- **Ověření:** test, že bezeztrátový obrázek RGBA se po dekódování shoduje bajt po bajtu včetně alfy, a že ztrátový má
  správný rozměr a kanály. Knihovnu jsem zatím nezkoušel, proto je tento krok první.

### 2. Společný výpočet masky

`src/ai_mod_painter/ui/main_window.py`, `src/ai_mod_painter/core/aircraft_mask.py` nebo nový modul v `core`

- Pořadí letadel, přidělení barev a složení `MaskPart` jsou dnes v `_mask_order` a `_update_mask` hlavního okna.
  Přesunou se do `core`, aby M i export volaly stejný kód. Kreslení `draw_mask` se nemění.
- **Ověření:** stávající testy masky projdou beze změny očekávání. Nový test porovná exportovanou masku s maskou v okně
  pixel po pixelu, i pro snímek se dvěma letadly.

### 3. Klíčové body ve 2D

`src/ai_mod_painter/core/keypoints.py`

- `project` dnes vrací tečky a obrysy pro kreslení, bez poloměru a bez jmen u koulí. Přibude funkce, která vrátí body
  po letadlech: jméno, x, y, viditelnost, vzdálenost, poloměr. Použije stejnou kameru a stejné ruční změny jako kreslení.
- Exportují se všechny body modelu i body přidané uživatelem, bez ohledu na zaškrtnutí v okně Keypoints.
- Body posunuté ručně (`keypoints2d-manual.json`) mají ručně zadanou polohu i viditelnost. Vzdálenost se u nich počítá
  z původního místa v modelu, protože posun v obrázku hloubku neurčuje.
- **Viditelnost** se počítá jako u oranžových teček: bod je skrytý, když ho o víc než 0,3 m zakrývá povrch jeho vlastního
  letadla. Jiné letadlo, terén ani mraky se nepočítají. Povrch modelu je zaručený kontrolou v kroku 4.
- **U koulí rozhoduje střed:** je-li vidět, je `visible` `true`, jinak `false`, stejným výpočtem jako u bodů. Střed leží
  většinou uvnitř letadla, takže převažuje `false` (na 40 skutečných snímcích 272 z 324 koulí). Neznamená to, že není
  vidět celý motor nebo kabina.
- **Vzdálenost** je v metrech na 3 desetinná místa.
- Poloměr = poloměr koule × ohnisková vzdálenost v pixelech ÷ hloubka středu. Zkreslení koule na elipsu u okraje
  obrazu se podle zadání neřeší.
- Souřadnice jsou v pixelech od levého horního rohu na 3 desetinná místa. Bod mimo obraz zůstane se souřadnicemi mimo
  obraz (`visible` o tom nic neříká), bod za kamerou se vynechá.
- **Ověření:** x, y a viditelnost se shodují s tečkami z `project`. Vzdálenost se shoduje s ručně
  spočítanou scénou. Poloměr koule uprostřed obrazu se shoduje s obrysem, který aplikace kreslí. Testy koule s viditelným
  a se zakrytým středem, bodu za kamerou, ručně posunutého bodu, přidaného bodu a dvou letadel.

### 4. Kontrola modelů před exportem

`src/ai_mod_painter/core/keypoints.py`, `src/ai_mod_painter/core/export.py`

- Spustí se sama po otevření okna Export, na pozadí a jen čte. Má dvě části:
  1. **Složka modelů** (asi 1 s): každý model s `keypoints-simple.json` musí mít i použitelný `mesh-simple.json`.
     Poškozený soubor je stejný problém jako chybějící.
  2. **Modely ve scénách:** z vyfiltrovaných animací se přečte, která letadla používají, a každé musí mít oba soubory.
     Tím se najde i model, který ve složce úplně chybí. Okno ukazuje průběh. Jedno vlákno přečetlo asi 100 scén za
     sekundu, tedy zhruba 90 s na 8802 animací. Čtení proto poběží ve více vláknech.
- Problém okno hned ukáže červeně: jméno modelu, který soubor chybí nebo je poškozený a kolika animací se to týká.
- **Tlačítko Export** je neaktivní, dokud kontrola neskončí a dokud má problém model použitý ve zvoleném rozsahu. Model,
  který rozsah nepoužívá, dostane jen upozornění. Po doplnění souboru stačí **Check again**.
- Složky bez obou souborů, které žádná scéna nepoužívá, nejsou modely a neřeší se.
- **Stav 2026-12-29:** všech 25 modelů s klíčovými body má použitelný `mesh-simple.json`. V 3914 náhodně vybraných scénách
  z 18 064 nechybí žádný model. Bez obou souborů jsou jen `atr 42`, `livery-additions-20261028` a `photoalbum`, které
  tyto scény nepoužívají.
- **Ověření:** testy chybějícího a poškozeného `mesh-simple.json`, modelu, který ve složce není, problému mimo zvolený
  rozsah a toho, že kontrola nic nezapíše.

### 5. Export jedné animace

Nový `src/ai_mod_painter/core/export.py`

- Zdrojem je první snímek s `render-photo.png`. Ve vzorku 250 animací měla každá právě jeden snímek s obrázky
  a 40 snímků se `scene.json`.
- Vše se zapíše do dočasné složky v cíli. Teprve hotová nahradí starou složku stejného jména, která se celá smaže.
  Zastavení nebo chyba tak nenechá neúplný výsledek ani nesmaže předchozí.
- Animace bez `render-photo.png` se neexportuje. Stejně tak animace, které chybí jiný vstup. Jméno
  a důvod jdou do logu a ostatní pokračují. Starší složka takové animace v cíli zůstane, jak byla.
- **Pojistka:** export odmítne cíl, který je stejný jako složka s rendery, leží v ní nebo ji obsahuje. Totéž platí pro
  složku modelů. Jinak by „smazat a vytvořit znovu“ mohlo smazat zdrojové rendery.
- Jména vstupů zůstanou v `layer_presets.py` a `keypoints.py`. Jména výstupů budou jen v `export.py` a pravidlo se
  doplní do `CLAUDE.md`.
- **Ověření:** test na malém stromu: přesně 7 souborů, `scene.json` shodný bajt po bajtu, pořadí snímků, přepsání staré
  složky, zachování staré složky při chybě, odmítnutí nebezpečného cíle.

### 6. Export více animací

`src/ai_mod_painter/core/export.py`

- Animace se zpracují souběžně v několika procesech (nejvýše 8, a nejvýše polovina jader). Promítání bodů je čistý
  Python, takže vlákna by ho nezrychlila.
- Průběh a zastavení po rozdělaných animacích.
- **Log:** souhrn v okně a soubor `export-log.txt` v cílové složce. Každý export do něj připíše čas, rozsah, kvality, počet
  exportovaných animací a seznam neexportovaných s důvodem, například `2026-12-…-LOWI-flyby: no render-photo.png`.
- **Ověření:** testy zastavení, logu s animací bez fotky, chyby jedné animace uprostřed a shody výsledku s jedním a více procesy.

### 7. Okno Export a menu

Nový `src/ai_mod_painter/ui/export_dialog.py`, `src/ai_mod_painter/ui/main_window.py`

- Nové menu **Export** v horní liště vedle File s položkou **Export…**.
- Okno shora dolů podle nákresu:
  1. cílová složka s tlačítkem `…`,
  2. `render-photo.png`: Lossy / Lossless a kvalita (výchozí Lossy, 90 %),
  3. `render.z.png`: totéž, výchozí Lossless,
  4. maska: totéž, výchozí Lossless,
  5. **From** a **To**, předvyplněné 1 a počtem vyfiltrovaných animací (v nahrávce 8802), včetně obou krajů,
  6. tlačítko **Export** vpravo dole.
- Kvalita je při Lossless neaktivní. Okno ukáže, kolik animací se exportuje, kolik existujících složek se přepíše
  a kolik je v cíli volného místa.
- Pořadí a výběr jsou přesně ty, které má seznam vlevo, přes všechny stránky. Seznam se vezme při otevření okna. Dokud
  se filtr počítá, okno čeká jako u Auto Approve.
- Průběh, **Stop** a souhrn budou stejné jako v okně Auto Approve. Složka a kvality se zapamatují, rozsah ne.
- Bez složky modelů aplikace nejdřív požádá o její výběr, jako dnes Auto Approve.
- Nahoře pod složkou je výsledek kontroly modelů z kroku 4.
- **Ověření:** testy okna: výchozí hodnoty, neaktivní Export při chybějícím `mesh-simple.json`, rozsah, jen vyfiltrované animace, neaktivní kvalita, varování, Stop.

### 8. Dokumentace a kontroly

- `README.md` (nová kapitola Export a formát souborů), `CLAUDE.md`, úvodní komentáře modulů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška na asi 20 skutečných animacích do prázdné složky: obrázky dekódovat a porovnat se zdrojem, body z
  `keypoints2d.json` nakreslit do fotky a porovnat se Show Keypoints. Z ní upřesnit čas a místo pro celý export.

## Předpoklady z nahrávky

- „render foto“ a „render pvoto“ čtu jako `render-photo`, „scéné“ jako `scene`.
- `render.png` se neexportuje. V čase 4:15 zazní „render png“, ale ukázaný i potom zopakovaný soubor je `render.z.png`.
- Čtvrtý soubor se jmenuje `keypoints2d-animation.json` podle opraveného textu ve schránce (10:33). V řeči potom zaznělo
  jen „keypoints2d.json“.
- „Od“ může podle nahrávky začínat 0 nebo 1. Volím 1, aby „do“ odpovídalo počtu 8802 v seznamu.
- Klíč `frames` v `keypoints2d-animation.json` jsem zvolil já, v nahrávce nezazněl.
- Logem rozumím souhrn v okně a `export-log.txt` v cíli. Do `ai-mod-config.json` u zdrojových animací export nezapisuje.

## Rizika

- **Místo na disku.** Celý export 8802 animací odhaduji na 13 GB (z velikostí 4 animací a JSON z 12). Na disku D: je teď
  volných 19 GB.
- **Doba.** Jedna animace vychází zhruba na 2,6 s, tedy asi 6 hodin po jedné a kolem hodiny v 8 procesech. Je to odhad ze
  samostatných měření s ffmpeg, ne z hotového exportu.
- **Rozměr fotky.** 3 z 29 změřených fotek mají 1671 × 941, render a hloubka mají 1672 × 941. Fotka se exportuje beze
  změny. Maska a body budou v rozměru renderu, takže u těchto fotek vznikne posun nejvýše 1 pixel.
- **Mazání v cíli.** Stará složka animace se smaže celá, i s případnými cizími soubory uvnitř. Ostatní složky v cíli,
  třeba animace z dřívějšího exportu s jiným filtrem, zůstanou.
- **Neúplný dataset.** Ve vzorku 250 animací chybí fotka u 13, tedy asi u 5 %. O tolik může být výsledek menší než zadaný
  rozsah, pokud je už nevyřadil filtr.

## Zkouška hotového

Skutečná aplikace (`ai-mod-painter-gui.exe`) nad celým `render_new`, rozsah 17900 až 17995, tedy 96 animací:

- Kontrola modelů prošla všech 18 064 animací za 13 až 16 s, všechny modely jsou úplné.
- Exportovalo se 59 animací za 34 s v 8 procesech. Zbylých 37 nemá `render-photo.png` a je v logu.
- Ve všech 59: hloubka je shodná bajt po bajtu, `scene.json` také, obě pole mají 40 snímků, x, y a viditelnost všech 3550
  bodů odpovídají tomu, co kreslí aplikace. Vzdálenost viditelných bodů se od `render.z` liší v mediánu o 0,12 m.
- Čtyři masky byly prázdné, i když je letadlo na fotce dobře vidět. Vedlo to k následující změně.
- Přepočet na 8802 animací: asi 80 minut a 14 GB, pokud mají všechny fotku.

### Maska s celým letadlem (změna po zkoušce, 2026-12-29)

Renderer zapisuje do `render.z.png` i průhledný opar jako pevnou plochu, a maska proto vynechávala viditelná letadla. Ve vzorku
565 animací chyběla celá maska u 14 a víc než 5 % letadla u dalších 7. Na všech 23 snímcích, kde maska nebyla úplná, je
letadlo na fotce celé vidět.

- Maska už hloubku nepoužívá, ani pod M, ani v exportu. Letadla zakryjí jen jiná letadla.
- Letadlo za kopcem, budovou nebo hustým mrakem by v masce bylo celé. Ve vzorku takový případ nebyl.
- `render.z.jxl` se nemění: v místě oparu má dál jeho vzdálenost, ne vzdálenost letadla.

Oproti plánu: společný výpočet masky je v novém `core/frame_mask.py`. Fotky mají v PNG metadata o původu (blok `caBX`), která
se do JPEG XL nepřenášejí.
