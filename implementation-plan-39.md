# Plán 39: Výška kamery, viditelné obdélníky a výšky letadel v promptu

Stav: **hotovo**, naprogramováno podle tohoto plánu. Výšky do starších renderů doplněné nejsou.

## Cíl

Prompt zařazený do fronty řekne modelu tři věci, které dnes nezná:

- jak vysoko nad terénem je kamera,
- kde v obraze je vidět každé letadlo (obdélník v pixelech),
- jak vysoko nad terénem každé z nich letí.

„Letadlo“ tu znamená letadlo i vrtulník.

## Kdy se upravený prompt použije

U **všech renderů, starších i nových**, ve chvíli, kdy se prompt zařazuje: při schválení přes **S** (i **Alt+S**), při
automatickém schválení (Auto Approve) a při ručním **Add**. Aplikace mezi staršími a novými rendery nerozlišuje.

Animací už schválených s promptem se změna nedotkne: **S** jim další prompt nepřidá a Auto Approve je přeskočí.

### Předpoklad: výšky ve starších renderech

Do `scene.json` starších renderů se doplní stejná pole jako v nových, `height_above_terrain_m` u `camera` a u každého
letadla v `aircraft[]`, se stejným významem a aspoň ve snímcích, které mají `render.png`. Tento plán doplnění
neobsahuje, patří k rendereru v `airplane-models-custom-engine`. Aplikace změněný `scene.json` načte sama.

Dokud výšky v některém renderu nejsou, prompt se zařadí s obdélníky a bez výšek a hláška to řekne. Zařazený prompt
se po doplnění sám nepřepíše, proto je lepší výšky doplnit dřív, než se starší rendery začnou schvalovat.

## Co je v datech

Ověřeno 1. 1. 2027 na `Output/render_new`:

| Údaj | Odkud | Stav |
|---|---|---|
| Výška kamery | `camera.height_above_terrain_m` v `scene.json` | v nových renderech, do starších se doplní |
| Výška letadla | `aircraft[].height_above_terrain_m` v `scene.json` | v nových renderech, do starších se doplní |
| Viditelný obdélník | obrázky jednotlivých letadel, stejný výpočet jako `rectangle` v indexu Exportu | ve všech zkoušených renderech, 8 až 53 ms na snímek |

- Výšky mají rendery zhruba od `2027-01-01-11-07-39`. V době měření to bylo 53 z 27 322 animací. Ze 60 náhodně
  vybraných starších je neměla žádná.
- Výška je nad holou zemí, bez budov a stromů. Letadlo se měří od hlavního podvozku, takže na dráze má 0 m.
- Mimo data terénu renderer zapíše `null`. Kamera pod terénem má výšku zápornou.

## Jak to bude v promptu vypadat

Skutečné hodnoty z `2027-01-01-11-10-26-LKPR-flyby`, `frame20`:

> Kamera je 731 m nad terénem. V obraze o velikosti 1672 × 941 px jsou vidět tato letadla (souřadnice v pixelech od
> levého horního rohu):
>
> - EV-97 Eurostar: vlevo 1270, nahoře 315, vpravo 1672, dole 416, výška 734 m nad terénem
> - Boeing 747-400 V2: vlevo 509, nahoře 88, vpravo 769, dole 165, výška 862 m nad terénem
>
> Podle výšek vystihni měřítko terénu, jemnost jeho detailů a vzdušný opar. Letadlo ve vzduchu nesmí mít na zemi
> kontaktní stín. Obdélníky jen určují, kde letadla jsou. Do obrázku nekresli je ani žádná čísla.

## Návrh

### Šablony

- Nová značka **`{CAMERA_AND_AIRCRAFT}`**. Nahradí ji první část ukázky, tedy věta o kameře a seznam letadel.
- Všech 64 šablon v `assets/prompts` dostane za odstavec s `{UTC_TIME}` stejný nový odstavec: značku a pod ní pokyny
  „Podle výšek vystihni…“. Zbytek textu se nemění.
- `assets/prompts_old` nechávám být.

### Pravidla pro hodnoty

| Případ | Co bude v promptu |
|---|---|
| Výška od 10 m | celé metry |
| Výška pod 10 m | jedno desetinné místo s čárkou, `2,7 m` |
| Letadlo, které vyjde mezi −0,05 a 0,05 m | `0 m` |
| Letadlo mimo obraz nebo celé zakryté jiným | není v seznamu |
| V obraze není žádné letadlo | jen věta o kameře |
| Výška chybí, je `null` nebo je kamera pod terénem | vynechá se jen tento údaj, obdélníky zůstanou |
| Není známý žádný údaj | odstavec se značkou se vypustí, aby v promptu nezůstala prázdná značka |
| Obrázky letadel chybí nebo nejdou přečíst | jen věta o kameře; prompt se zařadí a hláška řekne proč |

- Letadla jdou od nejbližšího, stejně jako barvy masky.
- Obdélník je jen to, co je opravdu vidět: oříznutý okrajem obrazu a bez částí zakrytých bližším letadlem. Budovy a
  mraky se neodečítají, stejně jako v Exportu. Body změněné ručně ho nemění.
- Obdélník se počítá ve velikosti `render.png`.

### Aplikace

1. **`core/keypoints.py`**: `Scene` dostane výšku kamery a `SceneAircraft` výšku letadla, obojí `float | None`.
   Čte je `read_scene`, názvy polí zůstanou jen tady.
2. **Nový `core/prompt_scene.py`**: ze snímku a modelů složí výšky, obdélníky (`frame_mask(...).rectangles`) a typy
   letadel. Je oddělený, protože potřebuje Qt a `prompt_queue.py` je bez něj.
3. **`core/prompt_queue.py`**: `fill_template`, `enqueue` a `add_prompt` dostanou tyto údaje jako další parametr a
   vyrobí z nich český text. Když není známý žádný údaj, vypustí odstavec se značkou. Název souboru ve frontě se nemění.
4. **`ui/main_window.py`**: **Add**, **S** i **Alt+S** jdou přes `add_prompt`, stačí doplnit jedno místo.
5. **`core/auto_approve.py`**: `apply_decisions` dostane složku s modely, aby znal pořadí letadel. Prompty z Auto
   Approve tak budou stejné jako z **S**.

Kopie `prompt.md` ve složce snímku bude mít nový text sama, je to tentýž soubor.

### Testy a dokumentace

- `test_keypoints.py`: výšky přečtené, chybějící, `null`.
- `test_prompt_queue.py`: každý řádek tabulky výše; každá ze 64 šablon má novou značku právě jednou v odstavci.
- Nový `test_prompt_scene.py`: dvě letadla, z nichž jedno část druhého zakrývá, a letadlo mimo obraz.
- `test_main_window.py` a `test_auto_approve.py`: S, Auto Approve i Add zapíšou stejný upravený text.
- Scéna bez výšek dá prompt s obdélníky a hlášku, že výšky chybí.
- `README.md` (Prompt queue) popíše značku a případy, kdy se odstavec vypustí. `CLAUDE.md` doplní, že výšky čte
  jen `core/keypoints.py`.
- Nakonec zařadím do dočasné fronty prompt pro tři skutečné rendery (starší, nový s jedním a nový s více
  letadly) a porovnám čísla se `scene.json`.

## Co se nemění

- Prompty, které už ve frontě čekají. Nový text dostanou jen po novém **Add**.
- Index Exportu a webový prohlížeč. Výšky do nich nepřidávám.

## Zbývá ověřit

Pokyny pod seznamem jsou můj návrh: samotná čísla by model mohl vzít jako něco, co má nakreslit. Účinek na výsledné
fotky ověřený není. Po naprogramování doporučuji porovnat pár snímků se starým a novým promptem.
