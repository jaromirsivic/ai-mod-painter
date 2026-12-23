# Implementační plán 15: barevná maska letadel

Zdroj: nahrávka Watch Me `20261223-234500` z 2026-12-23 (celá, 4:00) a vaše odpovědi
z 2026-12-24.
Stav: **návrh 4, schválený a implementovaný 2026-12-24**.

Výsledek na sedmi skutečných animacích: pořadí a barvy odpovídají plánu, výpočet masky i se
zakrytím trvá 7 až 19 ms na snímek, takže zůstal v hlavním vlákně. Letadlo částečně za terénem
nebo budovou se nenašlo ani v dalších 1 231 snímcích, tento případ ověřují jen testy. Letadlo
v řídkém mraku může mít v masce roztřepené díry (`2026-12-19-10-22-03-LKPR-approach`).

Změny proti návrhu 3: o zakrytí rozhoduje jen `render.z.png`, porovnání barev renderu se
scénou bez letadel se nepoužije. Pořadí a barvy zůstávají podle vzdálenosti středu od kamery.

## Cíl

Do panelu Layers přibude tlačítko **Mask** s klávesou **M**. Po zapnutí se přes obrázek
zobrazí maska: každé letadlo ve snímku je vyplněné jednou vlastní barvou, vše ostatní je
průhledné. Druhé stisknutí masku skryje.

- Maska se skládá ze souborů jednotlivých letadel, například `aircraft_aircraft-15_sun.png`.
- Průhlednost (alfa kanál) zůstává z původního souboru, mění se jen barva.
- Barvy jsou z pevné palety 25 barev s indexy 0 až 24. **Nejbližší letadlo má index 0**,
  vzdálenější 1 a tak dále.
- Kreslí se **od nejvzdálenějšího po nejbližší**, takže bližší letadlo zakryje vzdálenější.
- **Část letadla, před kterou je podle `render.z.png` něco jiného, v masce není.**
- Maska existuje jen v paměti a počítá se až při zobrazení. Na disk se nic neukládá.

## Umístění

Podle šipky v nahrávce (0:07) na pravý okraj hlavičky panelu:

```
Layers [Default ▾]                [Mask (M)]
```

## Jak se určí pořadí

1. Číslo v názvu souboru (`aircraft-15`) se spáruje s `aircraft[].id` v `scene.json`.
2. Střed letadla je střed kvádru kolem všech jeho bodů z `keypoints-simple.json` (složka
   s modely, kterou už používá Show Keypoints). Do scény ho převede `aircraft[].position`.
3. Vzdálenost se měří od `camera.position` ke středu, v metrech přímou čarou.

Samotné `aircraft[].position` střed není: leží u přídě na úrovni země, u A380 38,7 m od
středu. Použije se jen jako náhrada, když data modelu chybí.

**Kontrola na skutečných datech:** 74 snímků s více letadly z náhodného vzorku 4 295 animací.

| Co | Výsledek |
|---|---|
| Soubor letadla bez odpovídajícího `id` ve scéně | 0 |
| Pořadí podle středu jiné než podle Z-map | 0 ze 74 |
| Pořadí podle `position` jiné než podle Z-map | 0 ze 74 |
| Snímky, kde se letadla překrývají | 5, ve všech je vpředu to správné |
| Nejmenší rozdíl vzdáleností dvou letadel | 62 m |

## Jak se pozná zakrytá část

Bod letadla se skryje, když má `render.z.png` v tom bodě menší vzdálenost než letadlo
(rozdíl větší než 1 m). Vzdálenost letadla v bodě je v jeho vlastním `.z.png`.

**Známý důsledek:** mraky a mlha se do `render.z.png` zapisují jako pevná překážka, často jen
1 až 8 m od kamery. Letadlo za nimi proto v masce nebude, ani když je v renderu vidět. Na
vzorku 604 snímků (687 letadel) by z masky úplně zmizelo 23 letadel a dalších 9 z více než
poloviny, dohromady asi 5 %.

Letadlo částečně schované za kopcem nebo budovou jsem ve vzorku nenašel, takže tento případ
na skutečném snímku ověřený není.

## Kroky

### 1. `core/layer_presets.py`: která vrstva je letadlo

- Nová funkce vrátí soubory letadel ve snímku spolu s jejich `id` (`aircraft-15`).
- Letadlo je PNG, jehož jméno obsahuje `aircraft-` a číslo a nekončí na `.z.png`.
  `render_aircraft.png` tedy letadlo není.
- Vrátí i soubory potřebné pro zakrytí: `.z.png` letadla a `render.z.png`.
- **Ověření** v `tests/test_layer_presets.py`: jména z nahrávky, velikost písmen, vyloučení
  `render_aircraft.png` a `.z.png`, snímek bez letadel.

### 2. `core/keypoints.py`: vzdálenost středu od kamery

- Nová funkce vrátí pro každé `id` vzdálenost středu letadla v metrech. Použije hotové čtení
  `scene.json` a modelů včetně jejich mezipaměti.
- Bez složky s modely nebo bez dat modelu vezme místo středu `aircraft[].position`.
- **Ověření** v `tests/test_keypoints.py`: posunutá a otočená scéna se známou vzdáleností;
  střed jiný než `position`; chybějící model; chybějící `scene.json`.

### 3. Nový modul `core/aircraft_mask.py`: paleta a kreslení

- Bez jmen souborů a bez widgetů. Dostane obrázky seřazené podle vzdálenosti a vrátí masku.
- **Zakrytí** se počítá pro každé letadlo jen v obdélníku kolem něj, podle postupu výše:
  - poloprůhledné body na obrysu nemají vlastní vzdálenost, řídí se sousedním bodem;
  - když některý z obou souborů chybí nebo nejde přečíst, letadlo zůstane celé;
  - vzdálenosti jiné velikosti se přizpůsobí bez míchání sousedních hodnot.
- Přebarvení je stejné jako dnešní červená maska (`red_mask` v `core/compositor.py`), jen
  s libovolnou barvou. Funkce se zobecní, aby kód nebyl dvakrát.
- **Paleta** 25 pevných barev, co nejvzdálenějších v barevném prostoru Lab. První barvy se
  liší nejvíc, protože většina snímků má jedno nebo dvě letadla:

  | Index | Barvy |
  |---|---|
  | 0–4 | `#FF0000` `#3C0FFF` `#00FF00` `#1ED2FF` `#696900` |
  | 5–9 | `#FF78D2` `#78FFB4` `#F0F000` `#0069E1` `#962D2D` |
  | 10–14 | `#FF00FF` `#FF9600` `#FFE1A5` `#009600` `#007869` |
  | 15–19 | `#784B78` `#FF0069` `#D2C3FF` `#871EA5` `#E19696` |
  | 20–24 | `#1E78B4` `#B4D25A` `#FF785A` `#A50069` `#96F0E1` |

- Obrázek jiné velikosti se přizpůsobí jako u ostatních vrstev.
- **Ověření** v `tests/test_aircraft_mask.py`: 25 různých barev; nejbližší má index 0 a je
  navrchu; zachovaná alfa; průhledné okolí; jiná velikost. Pro zakrytí: letadlo zpola za
  překážkou; celé za překážkou; překážka až za letadlem; okraje; chybějící soubor.

### 4. `ui/layers_panel.py`: tlačítko

- Přepínací tlačítko **Mask (M)** vpravo v hlavičce, tooltip, vlastní signál.
- Zapnutí masky nemění vrstvy ani režim Default / Custom.
- Tlačítko nesmí převzít mezerník, který spouští přehrávání.
- **Ověření** v `tests/test_layers_panel.py`: přepnutí, signál, nezměněný režim.

### 5. `ui/main_window.py`: zapojení

- **M** funguje v celém okně jako A, D a S. V textových polích se píše normálně.
- Maska se kreslí **přes viditelné vrstvy**. Je až nad simulací zaostření, takže zůstane
  ostrá; klíčové body a obdélníky jsou nad ní.
- Při zapnuté masce se obrázky letadel a soubory pro zakrytí načítají na pozadí i pro sousední snímky, i když jsou
  jejich vrstvy skryté. Přehrávání na ně počká.
- V paměti zůstává jen poslední maska, aby se při změně vrstev nepočítala znovu.
- Po startu je maska vypnutá. Při přechodu na jiný snímek nebo animaci zůstává, jak byla.
- Když něco chybí, obrázek se zobrazí dál a důvod je ve stavovém řádku:
  - žádné letadlo ve snímku: maska je prázdná;
  - chybí nebo nejde přečíst `scene.json`: letadla se obarví v pořadí podle názvu;
  - letadlo chybí ve scéně: bere se jako nejvzdálenější;
  - nečitelný obrázek letadla se vynechá;
  - chybí soubor pro zakrytí: letadla se ukážou celá.
- Když je některé letadlo zakryté celé, stavový řádek to napíše, aby prázdná maska nevypadala
  jako chyba.
- **Ověření** v `tests/test_main_window.py`: tlačítko i M; druhé stisknutí vrátí přesně
  původní obrázek; skryté vrstvy; změna snímku a animace; zaostření; psaní „m“ do pole
  s cestou; všechny případy, kdy něco chybí; na disku nic nepřibude.

### 6. Dokumentace

- `README.md`: tlačítko, klávesa M v tabulce zkratek, krátká část o masce, odkaz na tento plán.
- `CLAUDE.md`: k pravidlům o jménech doplnit vzor `aircraft-<číslo>`; zůstává jen
  v `core/layer_presets.py`. `scene.json` se dál čte jen v `core/keypoints.py`.

### 7. Závěrečná kontrola

- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- V aplikaci:
  - `2026-12-06-08-07-05-EGLL-approach` z nahrávky;
  - `2026-12-14-22-43-34-OMDB-approach` a `2026-12-15-00-22-17-OMDB-approach` s překryvem;
  - `2026-12-18-21-57-14-EGLL-takeoff` se třemi letadly;
  - `2026-12-19-13-47-48-LKPR-flyby`: letadlo za mlhou v masce není a stavový řádek to píše.
- Najít snímek s letadlem částečně za terénem nebo budovou a zkontrolovat ho.
- Změřit čas masky se zakrytím.
- Commit až po vašem schválení.

## Rizika

- **Pořadí platí pro celé letadlo, ne pro jednotlivé body.** U dvou letadel těsně vedle sebe
  nebo do sebe zasahujících by mohlo být vpředu to nesprávné. Ve vzorku se to nestalo.
- **Barva patří k pořadí, ne k letadlu.** Když se v animaci s více snímky dvě letadla vymění
  v pořadí vzdálenosti, vymění si i barvy.
- **Letadlo viditelné skrz mlhu nebo mraky v masce chybí**, celé nebo zčásti (asi 5 % letadel
  ve vzorku). Pokud masky poslouží jako podklad pro trénování, bude letadlo na obrázku bez
  masky.
- **Fotka se nemusí krýt s maskou.** `render-photo.png` vzniká z renderu pomocí AI, obrysy se
  mohou o kousek lišit.
- **Rychlost:** zkušební kreslení trvalo 17 ms pro dvě letadla a 24 ms pro tři (medián, bez
  načítání souborů a bez zakrytí). Zakrytí čas prodlouží a změří se. Kdyby zdržovalo okno,
  výpočet se přesune na pozadí jako u zaostření.

## Předpoklady

1. Letadla se stejnou vzdáleností se seřadí podle čísla v názvu.
2. Kdyby letadel bylo víc než 25, barvy se opakují od indexu 0 a stavový řádek to oznámí.
   Ve vzorku byla nejvýš tři.

## Rozhodnuto

1. **Pořadí a barvy:** podle vzdálenosti středu letadla od kamery, nejbližší má index 0,
   kreslí se od nejvzdálenějšího. Z-mapy pořadí neovlivňují.
2. **Maska se kreslí přes obrázek.**
3. **Zakryté části letadla v masce nemají být** a rozhoduje o nich jen `render.z.png`.

Žádná otázka nezůstává otevřená.
