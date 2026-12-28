# Implementační plán 31: Koule, polygony a tic tacy od nejvzdálenějšího

Zdroj: zpráva v chatu z 2026-12-28, navazuje na plány 18 a 27.
Stav: **schválený a hotový 2026-12-28**, necommitnutý.

## Cíl

Koule, polygony a tic tacy se v obrázku budou kreslit podle vzdálenosti od kamery: nejvzdálenější první, nejbližší
nahoře. Pořadí, v jakém je uživatel zadal, už o překrývání nerozhoduje.

## Jak je to dnes

1. Polygony a tic tacy v pořadí ze seznamu v okně Keypoints, každý postupně na všech letadlech.
2. Nad nimi všechny koule z modelů, pak koule přidané uživatelem.
3. Nad tím obdélníky letadel a úplně nahoře tečky bodů.

Koule je tedy vždy nad polygonem, i když leží za ním. Změní se kroky 1 a 2, krok 3 zůstane.

## Výpočet

Střed tvaru ve 3D:

| Tvar | Střed |
|---|---|
| Polygon | průměr x, y a z všech jeho bodů |
| Tic tac | průměr středů jeho dvou koulí, tedy střed úsečky mezi nimi |
| Koule | její vlastní střed |

- Středy se převedou do souřadnic scény (matice letadla) a vzdálenost je přímá vzdálenost od `camera.position` v metrech.
- Všechny tvary **všech letadel** ve snímku jdou do jednoho pole, které se seřadí sestupně podle vzdálenosti.
- Každý tvar se nakreslí celý, výplň i obrys, a teprve pak další. Bližší tvar tak překryje i obrys vzdálenějšího.

## Pravidla pro zvláštní případy

- **Bod, který model nemá:** do průměru nevstupuje, stejně jako se dnes vynechá z polygonu.
- **Polygon ze dvou bodů:** je to jen čára bez výplně, řadí se ale stejně podle svého středu.
- **Polygon zčásti za kamerou:** průměr se počítá ze všech jeho bodů, ne z oříznutého tvaru.
- **Bod posunutý ručně:** posun je jen v obrázku a hloubku neurčuje. Vzdálenost se proto počítá z původní polohy
  v modelu a pořadí se při tažení nemění.
- **Stejná vzdálenost** (po zaokrouhlení na 6 desetinných míst): platí dnešní pořadí, tedy seznam z okna a koule nad ním.
- **Koule v tic tacu** se samostatně nekreslí, jako dnes.

## Kroky

### 1. Vzdálenost u tvarů

`src/ai_mod_painter/core/keypoints.py`

- `Area` dostane pole `distance`. Vyplní ho `project_polygons` a `project_tic_tacs`.
- Nová třída `Sphere` (`outline`, `distance`, `is_custom`). `Projection.spheres` bude jeden seznam těchto objektů
  a `custom_spheres` zmizí.
- Společná pomocná funkce spočítá průměr bodů a jeho vzdálenost od kamery.
- **Ověření:** testy vzdálenosti polygonu, tic tacu a koule, chybějícího bodu, otočeného a zvětšeného letadla a ručně
  posunutého bodu.

### 2. Jedno seřazené pole

`src/ai_mod_painter/ui/main_window.py`, `src/ai_mod_painter/ui/image_view.py`

- `_update_keypoints` složí polygony, tic tacy a koule do jednoho seznamu a seřadí ho.
- `ImageView.set_keypoints` dostane místo `spheres`, `polygons` a `custom_spheres` jediný seznam `shapes` a kreslí ho
  v daném pořadí. Samo o vzdálenostech nerozhoduje.
- Barvy, tloušťky čar, ořez u okraje obrazovky a modré blikání přidaných koulí zůstanou stejné.
- **Ověření:** testy barvy pixelu v překryvu: bližší polygon nad koulí, bližší koule nad polygonem, dva polygony zadané
  v opačném pořadí, tvary dvou letadel. Dále test, že blikání přidané koule nemění pořadí.

### 3. Dokumentace a kontroly

- `README.md`: kapitola Keypoints (polygony, tic tacy, koule). Úvodní komentáře obou modulů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška na skutečném snímku s polygonem křídla a tic tacy motorů, porovnání před a po.

## Mimo rozsah

- Okno **Custom keypoints** s 3D modelem: polygony ani tic tacy nekreslí. Jeho koule zůstanou v pořadí ze seznamu.
- Pořadí polygonů v okně Keypoints dál půjde vidět v seznamu a uloží se, jen neurčuje překrývání.

## Rizika

- **Jeden střed na celý tvar je zjednodušení.** U velkého polygonu, který sahá zblízka daleko (křídlo), může střed ležet
  za motorem nebo před ním jinak, než jak se tvary opravdu překrývají v daném místě. Pořadí se pak může mezi snímky
  animace přepnout.
- **Průhledné výplně.** Nové tvary mají výplň 30 % a koule 10 %, takže vzdálenější tvar bude skrz bližší dál vidět.
  Nejvíc se změna projeví na obrysech a u neprůhledných výplní.

## Zkouška hotového

Na 40 skutečných snímcích z `render_new` (z každé desáté animace jeden) s uloženými polygony a tic tacy uživatele:

- Pořadí kreslení se oproti dřívějšku změnilo ve všech 40.
- Porovnání před a po na A380 (`2026-12-06-07-55-26-EGLL-approach`, `frame20`): oranžový trojúhelník kokpitu (23,2 m)
  je nově nad koulí (24,4 m) a nad trupem (48,9 m), dřív byl pod oběma. Jinak vypadá snímek stejně.
