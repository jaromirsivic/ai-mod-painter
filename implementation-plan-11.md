# Implementační plán 11: druhé táhlo pro snímek klíčových bodů

Zdroj: nahrávka Watch Me `20261221-014554` z 2026-12-21 (0–110 s), po commitu `b265179`
("Add Alt+S: S over every gray row of the page"). Odpovědi na otázky jsou z chatu
2026-12-21.
Stav: **návrh 2, schválený a implementovaný 2026-12-21.**

## Cíl

Pod posuvníkem snímků přibude druhé táhlo. Vybírá se jím snímek, z jehož `scene.json` se
kreslí klíčové body. Obrázek se přitom nemění.

- Druhé táhlo je **vidět vždy**. **Povolené** je jen při zapnutém **Show Keypoints**,
  jinak je zakázané.
- Na **horním táhle** (to stávající) je dál snímek, který je právě na obrázku.
- **Druhé táhlo** nabízí všechny snímky animace, které mají `scene.json`. Patří k nim
  i snímky bez obrázků. Na dnešních datech `render_new` má obrázky jen `frame20`, ale
  `scene.json` má všech 40 snímků. Výchozí pozice je snímek, který je zobrazený.
- **Táhne se horním táhlem** (nebo se snímek změní jinak) a klíčové body jsou zapnuté:
  druhé táhlo se samo posune na stejný snímek. Klíčové body tak patří k obrázku.
- **Táhne se jen druhým táhlem:** obrázek zůstane, jak je, a kreslí se klíčové body
  z jiného snímku.
- **Zobrazený snímek nemá `scene.json`:** nic se nekreslí a stavový řádek řekne proč.

Jak jsem nahrávku pochopil: v 7–23 s jste nejdřív chtěl táhlo pod tlačítkem Show
Keypoints. V 22,7 s jste to vzal zpět („to beru zpět“) a od 28 s ho umístil pod první
táhlo (obdélník #6 a později #13 na obrazovce 2 pod posuvníkem). Platí to druhé umístění.
„scéne.json“ v přepisu čtu jako `scene.json`.

## Jak je to teď

- `core/library.scan_animation` zná jen snímky, které obsahují obrázek. Snímky, kde je jen
  `scene.json`, v `Animation.frames` nejsou. Proto horní posuvník na `render_new` ukazuje
  `frame20 (1 / 1)`. To tak musí zůstat (CLAUDE.md: složkový model je univerzální).
- `MainWindow._update_keypoints` čte `scene.json` snímku `_shown_index` a promítá ho do
  velikosti zobrazeného obrázku. NDC −1..1 pokrývá celý render, takže projekce
  z jiného snímku stejné animace sedí na stejnou plochu obrázku.
- `MasterBar` je jeden vodorovný řádek. `slider_box` (max. 400 px) drží proužek značek,
  posuvník a stejně vysokou mezeru pod ním. Popisek vpravo ukazuje `frame20  (1 / 1)`.

## Kroky

### 1. `core/keypoints.py`: seznam snímků se `scene.json`

- Nová funkce `scene_frames(animation_folder: Path) -> list[tuple[str, Path]]` vrátí
  podsložky animace, které obsahují `scene.json`. Řadí je přirozeně stejně jako snímky
  (`library.natural_key`). Složku, kterou nejde přečíst, přeskočí. Když nejde vypsat
  samotná animace, vrátí prázdný seznam.
- Pravidlo, které závisí na `scene.json`, tak zůstane jen v tomto modulu (CLAUDE.md).
  `library.py` se nemění.
- Docstring modulu doplním o druhé táhlo.
- **Ověření:** testy v `tests/test_keypoints.py`: řazení `frame2` před `frame10`, složka
  bez `scene.json` vynechaná, snímek jen se `scene.json` (bez obrázků) zahrnutý,
  neexistující složka dá `[]`.

### 2. `ui/main_window.py`: skenování

- `_scan` vrátí ve vlákně i `scene_frames(path)`. U `render_new` jde o 40 dotazů `stat`.
  Na síťovém disku by to v GUI vlákně zdržovalo.
- `_on_scanned` si uloží `self._scene_frames` a předá jména do `MasterBar`. Při
  `_close_animation` se seznam vyprázdní.

### 3. `ui/master_bar.py`: druhý řádek s táhlem

- Rozvržení `MasterBar` předělám na `QGridLayout`. Řádek 0 zůstane, jak je. Řádek 1
  dostane `keypoint_slider` (obyčejný `QSlider`, `pageStep` 1, tracking zapnutý) ve
  sloupci `slider_box`. Má tedy stejné x i šířku jako horní posuvník. Ve sloupci popisku
  bude `keypoint_label`, např. `keypoints: frame7  (8 / 40)`.
- Řádek 1 je **vidět vždy**. Táhlo je povolené jen tehdy, když jsou zapnuté klíčové body
  a animace má aspoň jeden snímek se `scene.json`. Jinak je zakázané.
- Bez snímků se `scene.json` popisek říká `keypoints: no scene.json`. Bez otevřené
  animace je popisek prázdný.
- Nové API (stejný vzor jako u horního posuvníku):
  - `set_keypoint_frames(names)`
  - `set_keypoint_frame(index)`: posune táhlo bez signálu
  - `keypoint_frame()`
  - `set_keypoints_on(bool)`: povolí nebo zakáže táhlo (s ohledem na prázdný seznam)
  - signál `keypoint_frame_changed(int)`
- Druhé táhlo nedostane vlastní klávesy. Ovládá se myší, šipky dál posouvají horní táhlo
  (a tím i druhé).
- **Ověření:** test, že řádek 1 leží pod horním posuvníkem se stejným levým okrajem
  a šířkou, že je táhlo při vypnutých klíčových bodech zakázané a po zapnutí povolené,
  a že bez snímků se `scene.json` zůstane zakázané i při zapnutých klíčových bodech.

### 4. `ui/main_window.py`: chování

- Nový stav `self._keypoint_index: int | None`, což je index do `_scene_frames`.
- **Zapnutí Show Keypoints** povolí táhlo a nastaví ho na zobrazený snímek
  (`_sync_keypoint_frame()`). **Vypnutí** táhlo zakáže a smaže body.
- **`_sync_keypoint_frame()`**: najde jméno snímku `_shown_index` v `_scene_frames`
  a posune na něj táhlo bez signálu. Volá se v `_refresh` po zobrazení nového snímku,
  tedy při tažení horním táhlem, šipkách, přehrávání, skoku Photo, výběru animace
  a reloadu. Když zobrazený snímek `scene.json` nemá, `_keypoint_index` bude `None`.
  Táhlo zůstane stát, kde bylo, nic se nekreslí a stavový řádek řekne
  `Keypoints: no scene.json in frame…` (stejná zpráva jako dnes).
- **Tah druhým táhlem** (`keypoint_frame_changed`) nastaví `_keypoint_index`
  a zavolá jen `_update_keypoints()`. Snímek ani obrázek se nemění.
- **`_update_keypoints`** čte scénu ze snímku `_scene_frames[_keypoint_index]` místo
  `_animation.frames[_shown_index]`. Velikost pro projekci dál bere ze zobrazeného obrázku.
  Ostatní zůstává (poznámky do stavového řádku, mazání staré zprávy).
- Popisek druhého táhla se nijak nezvýrazňuje, když ukazuje jiný snímek než obrázek.
  Stačí jméno snímku v popisku.
- **Ověření** v `tests/test_main_window.py`, se stromem, kde má `frame0` obrázek
  i `scene.json` a `frame1` jen `scene.json` (jako `render_new`):
  - Před zapnutím klíčových bodů je táhlo vidět, ale zakázané.
  - Po zapnutí je povolené, má 2 snímky a stojí na `frame0`.
  - Táhnu druhým táhlem na `frame1`: `shown_index` zůstane 0, obrázek je stejný,
    body jsou na pozicích scény `frame1`.
  - Animace se dvěma snímky s obrázky: posun horního táhla posune i druhé a body
    odpovídají novému snímku. Totéž při přehrávání.
  - Horním táhlem na snímek s obrázkem, ale bez `scene.json`: nic se nekreslí
    a stavový řádek říká proč.
  - Animace bez `scene.json`: táhlo je zakázané i při zapnutých klíčových bodech.
  - Vypnutí klíčových bodů táhlo zakáže a smaže body.
  - Stávající testy klíčových bodů musí projít beze změny.

### 5. Dokumentace

- README, oddíl **Keypoints** a řádek **Bar above the image** v tabulce: druhé táhlo,
  kdy je povolené, co nabízí a jak se obě táhla chovají k sobě.
- Docstringy modulů `master_bar.py`, `main_window.py` a `keypoints.py`.

### 6. Kontroly a commit

- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Ručně na `D:\git\airplane-models-custom-engine\Output\render_new`: zapnout klíčové body,
  projet druhým táhlem `frame0`–`frame39` nad obrázkem `frame20` a ověřit, že body na
  `frame20` sedí na letadle.
- Jeden commit, až po vašem schválení.

## Rizika

- **Záměna snímků:** body z jiného snímku vypadají správně, ale nepatří k obrázku. Jediné
  vodítko je jméno snímku v popisku druhého táhla (zvýraznění jste nechtěl).
- **Výška lišty** vzroste trvale o jeden řádek (táhlo je vidět vždy), takže plocha
  obrázku bude o tento řádek nižší i bez klíčových bodů.
- **Mřížka místo HBoxu** může posunout prvky lišty o pár pixelů. Hlídá to stávající test
  zarovnání značek (`MarkStrip` počítá offset vůči posuvníku).

## Předpoklady

1. Do seznamu patří **každá podsložka animace se `scene.json`**, i když nemá obrázky.
   Kontroluje se jen existence souboru, ne jeho obsah. Vadný `scene.json` se ukáže až při
   kreslení, ve stavovém řádku.
2. Velikost obrázku pro projekci je velikost zobrazeného obrázku. Všechny snímky jedné
   animace mají stejnou kameru (projekční matici).
3. Pozice druhého táhla se neukládá do nastavení. Po otevření jiné animace začíná na
   zobrazeném snímku.

## Rozhodnutí (chat 2026-12-21)

1. **Zobrazený snímek bez `scene.json`:** nic nekreslit a ve stavovém řádku napsat proč.
2. **Druhé táhlo je vidět vždy, povolené jen při zapnutém Show Keypoints**, jinak je
   zakázané.
3. **Vlastní klávesy pro druhé táhlo:** ne.
4. **Zvýraznění popisku**, když ukazuje jiný snímek než obrázek: ne.
