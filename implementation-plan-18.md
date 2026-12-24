# Implementační plán 18: názvy bodů pod kurzorem a polygony z bodů

Zdroj: nahrávka Watch Me `20261224-013657` z 2026-12-24 (celá, 2:18).
Stav: **návrh 2, schválený a implementovaný 2026-12-24**.

Výsledek na skutečných animacích (Cessna, A380, Twin Otter, dvě letadla, letadlo těsně u kamery):
polygony i tečky sedí na letadlech a tvar jdoucí za kameru se ořízne správně. Přepočet pěti polygonů
trvá 1 až 4 ms na snímek. Ořez je v novém souboru `core/clipping.py`, protože ho potřebuje jak rovina
kamery, tak okraj okna.

Změny proti návrhu 1 podle vašich odpovědí: okno Keypoints neblokuje hlavní okno a body polygonu
se kreslí jako tečky nad ním, i když nejsou zaškrtnuté.

## Cíl

1. **Názvy bodů:** když najedete myší na klíčový bod v obrázku, ukáže se bublinová nápověda s jeho
   názvem. Leží-li u kurzoru víc bodů, bude mít každý svůj řádek.
2. **Polygony:** v okně Keypoints přibude vpravo část, kde si z bodů naklikáte uzavřené polygony.
   U každého zvolíte barvu čáry a výplně včetně průhlednosti. Polygony se kreslí na letadlech
   v obrázku.

## Umístění

Pravá část okna podle červeného obdélníku v nahrávce (0:57), velikost okna zůstává 620 × 570 px:

```
Keypoints
┌───────────────────────────┬──────────────────────────────┐
│ [ ] COCKPITLEFT_0     [+] │ Polygons                     │
│ [ ] COCKPITLEFT_1     [+] │ ┌──────────────────────────┐ │
│ [x] NOSETIP           [+] │ │ ■ Polygon 1  (4 points)  │ │
│ [x] TAILTIP           [+] │ │ ■ Polygon 2  (3 points)  │ │
│ [ ] CABIN_0           [+] │ └──────────────────────────┘ │
│ …                         │ [New] [Delete]               │
│                           │ Points                       │
│                           │ ┌──────────────────────────┐ │
│                           │ │ 1  WINGLEFT_0            │ │
│                           │ │ 2  WINGLEFT_1            │ │
│                           │ └──────────────────────────┘ │
│                           │ [▲] [▼] [Remove]             │
│                           │ Line [■]      Fill [■]       │
└───────────────────────────┴──────────────────────────────┘
[All] [None]                                        [Close]
```

## Co ukázala skutečná data

Prošel jsem všech 18 modelů a náhodný vzorek 7 796 snímků (7 930 letadel). Kreslení jsem vyzkoušel
na prototypu mimo projekt.

| Co | Výsledek |
|---|---|
| Středy koulí `MOTORSPHERE_n` | vždy přesně na bodu `MOTOR_n` |
| Názvů na jednom místě u motoru | 2 až 8 (jednomotorové letadlo 8) |
| Nejvíc názvů do 8 px od kurzoru, letadlo přiblížené přes F1 | polovina letadel nejvýš 4, 90 % nejvýš 8 |
| Totéž při pohledu na celý obraz | polovina nejvýš 14, 90 % nejvýš 30, nejvíc 50 |
| Nápověda se všemi 60 názvy pod sebou | vysoká 960 px, ve třech sloupcích 320 px |
| Názvy, které některé modely nemají | jen `MOTOR_TAIL_0` až `_3` |
| Letadla jen s částí bodů za kamerou | 253 (3 %) |

Z toho plynou tři pravidla: dlouhá nápověda se rozdělí do sloupců, chybějící bod se v polygonu
přeskočí a polygon procházející kolem kamery se musí oříznout.

## Chování: názvy bodů

- Nápověda se ukáže hned, když je kurzor do **8 px na obrazovce** od středu bodu, při každém
  přiblížení stejně. Funguje i u červených bodů mimo obraz.
- Řádky jsou stejné názvy jako v okně Keypoints a ve stejném pořadí. Nad 20 názvů se rozdělí do
  sloupců, žádný se nevynechá.
- Ukazují se všechny **kreslené** body, tedy zaškrtnuté a body polygonů, a jen se zapnutým Show
  Keypoints. Funguje i s otevřeným oknem Keypoints.
- Koule se hlásí ve svém středu, ne po celé ploše. Jinak by zakrývala názvy bodů uvnitř.
- Stejný název od dvou letadel u sebe se napíše jednou.
- Při posunu, přiblížení nebo změně snímku se nápověda přepočítá, mimo body zmizí.

## Chování: polygony

- **New** založí polygon a vybere ho. **+** u názvu přidá bod na konec vybraného polygonu. Bez
  polygonu ho **+** nejdřív založí. Každý bod může být v jednom polygonu jen jednou.
- Čáry vedou v pořadí bodů 1 → 2 → 3 … a z posledního zpět k prvnímu. Pořadí mění ▲ a ▼.
- **Line** a **Fill** otevřou výběr barvy s RGB a alfou. Obrázek se mění už při ladění, Cancel
  vrátí původní barvu. Nový polygon dostane barvu z krátké palety: čáru plnou, výplň na 30 %.
- Čára je široká 2 px na obrazovce při každém přiblížení.
- Polygony jsou **společné pro všechna letadla a animace**, kreslí se na každém letadle zvlášť,
  uloží se hned a přežijí restart.
- Kreslí se, jen když je zapnuté **Show Keypoints**.
- **Body polygonu se kreslí i jako tečky, i když nejsou zaškrtnuté**, a nápověda na nich funguje.
  Tečka se ukáže hned po přidání prvního bodu. Barvy teček se nemění (zelená viditelný, oranžová
  zakrytý, červená mimo obraz).
- Zaškrtnutí se přidáním do polygonu nezmění. Odebraný bod bez zaškrtnutí z obrázku zmizí.
- Bod `MOTORSPHERE_n` v polygonu se kreslí jako tečka ve středu koule. Samotnou kouli dál řídí
  jen její zaškrtnutí.
- Pořadí odspodu: obrázek, polygony, koule, obdélník a **tečky úplně navrchu**. Pozdější polygon
  v seznamu leží nad dřívějším.
- Chybí-li modelu některý bod, spojí se sousední. Dva zbylé body dají čáru, jeden nic.
- Show rectangle, Mask a F1 až F6 se nemění.

## Kroky

### 1. Názvy a polygony v projekci (`core/keypoints.py`)

- `project` dostane navíc názvy bodů z polygonů: ty se vrátí jako tečky i odškrtnuté, včetně
  zjištění, zda je letadlo zakrývá. Obdélník se dál počítá ze všech bodů.
- `Projection.labels`: název a poloha každého kresleného bodu a středu koule, tedy i všech názvů,
  které leží na jednom místě.
- `project_polygon(...)`: body polygonu podle názvů pro každé letadlo, promítnuté do obrazu.
  Část za kamerou se ořízne ještě před promítnutím. Vrátí zvlášť plochu a zvlášť čáry, aby se
  podél řezu nekreslila čára, která v polygonu není.

**Ověření:** testy v `test_keypoints.py`: víc názvů v jednom bodě, koule, vynechané názvy,
odškrtnutý bod polygonu jako tečka, koule v polygonu jen jako tečka, stejný
obdélník, pořadí čar a uzavření, chybějící bod, dvě letadla, polygon zčásti a celý za kamerou.

### 2. Uložený tvar polygonu (`core/keypoint_polygons.py`, nový soubor)

- Neměnný záznam: názvy bodů, barva čáry a barva výplně (`#AARRGGBB`). Převod na JSON a zpět,
  vadný záznam se přeskočí a ostatní zůstanou.

**Ověření:** nový `test_keypoint_polygons.py`: zápis a čtení, prázdný text, vadný JSON, vadná barva.

### 3. Kreslení a nápověda (`ui/image_view.py`)

- `set_keypoints` dostane navíc názvy a polygony. Výplň a čára každého polygonu se kreslí jednou,
  takže se průhledná barva v rozích nesčítá.
- Body blízko kamery se promítnou až stovky tisíc px daleko, proto se tvar před kreslením ořízne
  těsně za okraj okna.
- Nápověda přes `QToolTip`, přepočet spolu se stávajícím sledováním kurzoru.

**Ověření:** testy v `test_image_view.py`: jeden název, víc řádků, sloupce, nic mimo bod, stejný
dosah při různém přiblížení, zmizení; barva čáry a průhledné výplně v pixelech, tečka nad
polygonem, polygon sahající daleko mimo obraz.

### 4. Okno (`ui/keypoints_dialog.py`)

- Pravá část podle nákresu, **+** u každého názvu a signál `polygons_changed`.
- Výběr barvy je `QColorDialog` se zapnutou alfou, změny posílá průběžně.
- Okno **neblokuje hlavní okno** a drží se nad ním. Dá se odsunout, takže při skládání polygonu
  můžete najíždět na body v obrázku, posouvat ho a přepínat snímky. Druhý stisk **…** ho
  vytáhne dopředu, změna složky s modely ho zavře.

**Ověření:** testy v `test_keypoints_dialog.py`: založení, přidání, pořadí, odebrání, smazání,
barva s alfou, Cancel, neaktivní tlačítka bez výběru, okno neblokuje; stávající testy políček.

### 5. Propojení a uložení (`ui/main_window.py`)

- Nový klíč nastavení `keypoint_polygons`, uložení při každé změně, překreslení obrázku.
- Zpráva „none is ticked“ se neukáže, když se kreslí aspoň jeden bod polygonu.

**Ověření:** testy v `test_main_window.py`: polygon se kreslí se Show Keypoints i bez zaškrtnutých
bodů a bez něj ne, nápověda na odškrtnutém bodu polygonu s otevřeným oknem, druhý stisk …
neotevře druhé okno, změna složky s modely ho zavře, polygon sleduje posuvník snímku a přežije
restart; vadné nastavení nevadí; klávesy aplikace nereagují na psaní v okně Keypoints.

### 6. Dokumentace a závěrečná kontrola

- `README.md`: část Keypoints a seznam plánů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Skutečná aplikace na vašich datech s odděleným nastavením: Twin Otter z nahrávky, A380, dvě
  letadla a letadlo těsně u kamery. Polygon křídla a trupu, nápověda u motoru.

## Rizika

- **Mnoho názvů u malého letadla:** při pohledu na celý obraz jsou body jen pár px od sebe a nápověda
  bude dlouhá. Pomůže F1 nebo odškrtnutí bodů.
- **Křížení:** při špatném pořadí bodů se čáry kříží. Vyplní se celá obkroužená plocha, pořadí
  spravíte ▲ a ▼.
- **Polygon neví o zakrytí:** kreslí se celý, i když leží na odvrácené straně letadla.
- **Ohnuté plochy:** body neleží přesně v rovině, takže výplň je plocha uvnitř nakreslených čar.
- **Ořez u kamery** jsem zatím ověřil jen výpočtem. Ve zkoušených snímcích ležel takový polygon mimo
  zobrazenou plochu, proto má vlastní testy.
- **Názvy na stejném místě:** nápověda u motoru vypíše jen názvy, které jsou zaškrtnuté nebo
  v polygonu, ne všechny, které tam leží.
- **Přejmenovaný bod v modelech** z polygonu vypadne a je potřeba ho přidat znovu.

## Předpoklady

- „Najde kurzorem“ v přepisu čtu jako „najede“, „jednotlivé vody“ jako „body“ a „barvu políčního“
  jako barvu polygonu.
- „Edges“ jsou čáry polygonu. Samostatné neuzavřené čáry nahrávka nepožaduje.
- „Skupiny polygonů“ znamenají víc polygonů, ne další úroveň seskupování.
- Polygony se nepojmenovávají, číslují se podle pořadí. Skrytí jednotlivého polygonu nahrávka
  nepožaduje, jde ho jen smazat.

## Otázky (rozhodnuto 2026-12-24)

1. **Má okno Keypoints dál blokovat hlavní okno?** Ne, aby šlo najet kurzorem na libovolný bod
   a přečíst si jeho název.
2. **Mají se body polygonu kreslit i jako tečky, když nejsou zaškrtnuté?** Ano, nad polygonem
   a s nápovědou.
3. **Mají se polygony kreslit jen se zapnutým Show Keypoints?** Ano.
