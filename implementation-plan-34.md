# Plán 34: Webový prohlížeč exportovaného datasetu (viewer.html)

Stav: **hotovo** (29. 12. 2026), všech 8 kroků. Podklad: nahrávka Watch Me `20261229-114919` (10 minut).

## Cíl

Export přidá k datům statickou webovou stránku `viewer.html`. Kdo dostane složku s datasetem, otevře ji dvojklikem a prohlíží animace podobně jako v AI Mod Painteru. Stránka je jen pro čtení, nic nemaže, neschvaluje a do datasetu nezapisuje. Funguje bez internetu a bez instalace.

```
<složka exportu>/
  viewer.html              kopie z html/
  viewer/
    js/  css/  img/        kopie z html/viewer/
    data/                  vytvoří export, viz „Proč soubory .js“
      index.js
      folders/<animace>.js
      models/<model>.js
  data/  aircraft/  index.json  export-log.txt     beze změny
```

## Co ukázala zkouška prohlížečů

Zkusil jsem stránku otevřenou přímo ze složky, se skutečnými soubory z exportu:

| | Firefox 162 (tvůj výchozí) | Chrome 159 | Brave 159 | Edge 159 |
|---|---|---|---|---|
| Zobrazí `.jxl` | ano | ano | ano | **ne** |
| Načte `index.json` | **ne** | **ne** | **ne** | **ne** |
| Načte data ze souboru `.js` | ano | ano | ano | ano |
| Moduly JavaScriptu (`type="module"`) | ne | ne | ne | ne |
| Uloží data v prohlížeči (`localStorage`) | ano, i po restartu | ano, i po restartu | ano, restart nezkoušen | ano, i po restartu |
| Cookies | ano | ne | ne | ne |

Z toho plyne:

1. **Proč soubory `.js`:** prohlížeče stránce ze složky zakazují číst JSON. Export proto stejný obsah uloží ještě jednou jako `.js`, ten číst smí. `index.json` zůstává hlavním souborem datasetu, `index.js` je jeho kopie pro prohlížeč.
2. **Obrázky se nekopírují ani nepřevádějí.** Stránka zobrazuje přímo `render-photo.jxl`, `render.z.jxl` a `mask.jxl`. Přepnutí obrázku bude rychlé, dekódování trvalo 22 až 159 ms.
3. **V Edge obrázky nepůjdou.** Stránka to pozná a napíše, ať ji uživatel otevře ve Firefoxu nebo Chromu.
4. **Vlastní body a polygony uložit jde**, viz rozhodnutí 1. Na tvoji otázku z konce nahrávky je tedy odpověď ano, jen ne přes cookies, ale přes `localStorage`.

## Podoba stránky

```
┌───────────────┬─┬──────────────────────────────┬─┬──────────────┐
│ složka   tagy │ │                              │ │[General][Info]│
│ složka   tagy │ │                              │ ├──────────────┤
│ složka   tagy │◂│       render-photo.jxl       │▸│ (–) mask     │
│ …             │ │                              │ │ (o) photo    │
│               │ │                              │ │ (o) render.z │
│               │ │                              │ │ Rectangle  R │
│               │ │                              │ │ Keypoints K + … │
│ ‹  [ 3 ] / 88 ›│ │                              │ │ Auto Focus F │
└───────────────┴─┴──────────────────────────────┴─┴──────────────┘
```

**Levý panel**
- Názvy složek a jejich tagy, bez palce a koše. Nahoře není žádné menu ani cesta.
- Dole stránkování jako v aplikaci: 100 řádků na stránku, `‹ ›` a pole s číslem stránky (Enter skočí, Esc vrátí).
- Klik na řádek zobrazí jeho `render-photo.jxl`. Šipky ↑ a ↓ jdou na předchozí a další složku, i přes hranici stránky.

**Skrývání panelů:** uprostřed vnitřní hrany každého panelu je stále viditelné tlačítko se šipkou. Po sbalení zůstane u okraje okna a panel zase rozbalí.

**Obrázek:** kolečko zoomuje kolem kurzoru, tažení posouvá. Meze zoomu a chování mimo obrázek jsou stejné jako v aplikaci.

**Pravý panel, karta General**

| Prvek | Klávesa | Chování |
|---|---|---|
| Vrstvy shora: `mask.jxl`, `render-photo.jxl`, `render.z.jxl` | M (maska) | Jen očko, bez tlačítka R pro zčervenání. Maska je na začátku vypnutá, ostatní zapnuté. Hloubka je pod fotkou, uvidíš ji po vypnutí fotky |
| Show rectangle | R | Obdélník kolem každého letadla, zelený nebo žlutý jako v aplikaci |
| Show Keypoints | K | Body se stejnými barvami a názvy pod kurzorem |
| **+** | | Okno s 3D modelem, viz níže |
| **…** | | Výběr zobrazených bodů, polygony a tic tacy s barvami, uložené sady |
| Auto Focus | F | Přesně jako F6: přiblíží všechna letadla, zůstane zapnuté i pro další složky, další stisk ukáže celý obrázek |

**Pravý panel, karta Info:** údaje o zobrazené složce z `index.json`, jen ke čtení. Nahoře letiště, místní čas ve scéně, dohlednost, slunce a oblačnost. Pod tím pro každé letadlo typ, potisk, operace a vzdálenost od kamery, hlavní letadlo první. Co scéna neuvádí, se vynechá. Zvolená karta zůstane i po přepnutí složky.

**Okno +:** otáčení, posun a zoom modelu, ohyb křídel, bod nebo koule kliknutím na letadlo nebo zadáním X, Y, Z, změna a smazání. Po zavření se bod kreslí na všech letadlech toho modelu ve všech složkách a bliká modře, jako v aplikaci.

## Rozhodnutí

1. **Vlastní body, polygony, tic tacy a výběr bodů se ukládají do prohlížeče.** Zůstanou tam i po zavření stránky. Tlačítko **Forget all** je po potvrzení smaže. Platí jen pro daný prohlížeč a počítač; po přesunutí složky nebo vymazání dat prohlížeče se mohou ztratit. Do datasetu se nic nezapíše.
2. **Mantine ano, s jedním důsledkem.** Mantine je pro React a musí se sestavit nástrojem Vite. Zdrojový kód proto bude v nové složce `viewer-src/` a do `html/` se uloží jen hotový výsledek. Složka `html/` se tak dá celá zkopírovat a nepřibalí se do ní zdrojáky. Výsledek bude v gitu, takže Node.js potřebuje jen ten, kdo viewer mění. Export ani příjemce datasetu ho nepotřebují. Na tomto počítači je Node.js 23.3, což pro Vite 8 stačí.
3. **3D okno bez další knihovny.** Aplikace už má vlastní ovládání kamery a jednoduché vykreslení modelu, přepíšu je do WebGL2. Bude se chovat stejně.
4. **Polohy bodů v obrázku a jejich viditelnost se berou z exportu, nepočítají se znovu.** Ruční opravy bodů tak platí i tady. Znovu se promítají jen body přidané ve vieweru. Export k bodům přidává i jejich polohu na letadle, aby koule, tic tacy a polygony s bodem za kamerou měly přesně stejný tvar jako v aplikaci (upřesněno při implementaci).
5. **Obdélník a Auto Focus dostanou hodnoty z aplikace.** `focus_rectangle` v `index.json` vychází z viditelných pixelů masky, kdežto R a F6 z klíčových bodů. Aby se viewer choval „úplně stejně“, export uloží do `folders/<animace>.js` i obdélníky z bodů.
6. **Texty jsou anglicky**, jako v aplikaci.

## Kroky

### 1. Kostra vieweru

- `viewer-src/`: TypeScript, React 19, Mantine 9, Vite 8. Sestavení vytvoří `html/viewer.html`, `html/viewer/js/`, `css/` a `img/`, jako jeden běžný skript bez modulů a bez odkazů na internet.
- Struktura zdrojů: `data/` (jediné místo s názvy souborů datasetu), `geometry/` (výpočty bez vazby na React), `state/`, `components/`, `model3d/`.
- **Ověření:** sestavená prázdná stránka se třemi částmi se otevře dvojklikem ve Firefoxu a Chromu.

### 2. Export dat pro viewer

- Nový modul `core/export_viewer.py`: zkopíruje obsah `html/` a zapisuje soubory do `viewer/data/`.
- `core/export.py`: na začátku exportu zkopíruje viewer, pro každou animaci zapíše `folders/<animace>.js` (body, obdélníky, kamera, polohy a ohyb letadel) a pro každý použitý model `models/<model>.js`.
- `core/export_index.py`: s každým zápisem `index.json` zapíše i `index.js`.
- Opakovaný export nahradí stránku i data dotčených animací, data ostatních zůstanou.
- Chybí-li sestavený viewer, data se vyexportují a souhrn i log to řeknou.
- **Ověření:** testy v `tests/test_export.py` a novém `tests/test_export_viewer.py`: obsah `.js` odpovídá JSON, druhý export nic nezdvojí, cizí soubory zůstanou, názvy s mezerou, `#` a `%` fungují.

### 3. Levý panel, obrázek a skrývání panelů

- Seznam s tagy, stránkování, šipky, zobrazení vrstev, zoom a posun.
- Srozumitelná hláška, když chybí `index.js`, složka byla smazána nebo prohlížeč neumí JPEG XL.
- **Ověření:** testy stránkování a zoomu; ručně proti aplikaci na stejné složce.

### 4. Karta General: vrstvy, obdélník, body, Auto Focus

- Očka, klávesy M, R, K, F. Klávesy nefungují při psaní do pole.
- **Ověření:** testy porovnají barvy, obdélníky a výřez Auto Focus s hodnotami, které pro stejné scény spočítá aplikace.

- Karta Info s údaji z indexu.
- **Ověření:** test s jedním letadlem, se dvěma a s chybějícími údaji.

### 5. Okno „…“: body, polygony, tic tacy a sady

- Přepis pravidel z `core/keypoint_polygons.py` a `core/keypoint_sets.py`, včetně pořadí kreslení od nejvzdálenějšího.
- **Ověření:** testy na stejných příkladech jako v Pythonu.

### 6. Okno „+“: 3D model a vlastní body

- Přepis `core/orbit.py`, `core/surface.py`, `core/occlusion.py` a potřebné části `core/keypoints.py` (ohyb, promítnutí, zakrytí). Model se načte až při otevření okna nebo když pro něj existuje vlastní bod.
- **Ověření:** Python vytvoří vzorové výsledky ze skutečných scén a modelů. Viewer se od nich smí lišit nejvýš o 0,01 px a ve viditelnosti vůbec.

### 7. Ukládání do prohlížeče

- Jeden záznam s verzí v `localStorage`; poškozený se ignoruje. Když prohlížeč ukládání zakáže, vše funguje do zavření stránky a viewer to napíše.
- **Ověření:** testy, a zavření a otevření Firefoxu i Chromu.

### 8. Dokumentace a zkouška na skutečných datech

- `README.md` (viewer, jak ho sestavit, nové soubory v exportu) a `CLAUDE.md` (kde smí být názvy souborů, nové kontroly `npm run check` a `npm test`).
- Export asi 100 skutečných animací včetně scén se dvěma letadly a otevření ve Firefoxu a Chromu. Snímky vieweru porovnám s aplikací.
- Index s 8800 složkami: vytvořím ho zkusmo a změřím start stránky, cíl do 2 sekund.
- Všechny kontroly: `ruff check`, `ruff format --check`, `pytest` a testy vieweru.

## Rizika

| Riziko | Co s tím |
|---|---|
| Starší prohlížeč neumí JPEG XL. Ověřil jsem jen verze v tabulce, nejnižší nutnou neznám; Safari jsem nezkoušel | Stránka to při startu vyzkouší a napíše |
| Na disk D: přibude místo | Asi 5 kB na animaci (kolem 50 MB na 8800) a do 50 MB za modely. Proti zhruba 14 GB dat je to málo |
| Výpočty budou dvakrát, v Pythonu a TypeScriptu, a mohou se rozejít | Společné vzorové výsledky v testech; změna jen na jedné straně test shodí |
| Do repozitáře přibude hotový výsledek a stovky vývojových balíčků | Balíčky (`node_modules`) v gitu nebudou, verze zamkne `package-lock.json` |

## Předpoklady

- „F6“ v nahrávce je přiblížení na všechna letadla, ne simulace zaostření kamery.
- „Na všech těch modelách“ znamená na všech letadlech stejného modelu, jako v aplikaci.
- Pořadí vrstev je pevné, bez přetahování.
- Body ve vieweru nejdou posouvat myší, protože je jen pro čtení.
- 40 animací, které už v `render_new_export` máš, se musí vyexportovat znovu, jinak pro ně viewer nebude mít data.

## Odpovědi na otázky

1. Stačí Firefox, Chrome a Brave. V Edge se jen zobrazí hláška.
2. Vpravo bude vedle General i karta Info s letištěm a dalšími údaji.
3. Mantine ano. Node.js slouží jen k sestavení, k prohlížení ani k exportu není potřeba.

## Výsledek zkoušky

Export 100 skutečných animací s 18 modely, z toho 30 se dvěma nebo více letadly, do složky s mezerou, `%` a `#` v názvu.

| Co | Výsledek |
|---|---|
| Body, koule, polygony a tic tacy proti aplikaci (7011 bodů, 1100 tvarů, včetně vlastních bodů) | největší rozdíl 0,0005 px, viditelnost všude stejná |
| Obrázek vieweru vedle obrázku z aplikace (jedna složka se dvěma letadly) | výřez, obdélníky, body a barvy na pohled stejné |
| Chrome 159, Firefox 162 a Brave 159: seznam, šipky, stránkování, vrstvy, zoom, karty, panely, okna … a +, uložené sady, Forget all | v pořádku, bez chyb v konzoli |
| Uložené body a polygony po zavření a otevření prohlížeče | zůstaly ve všech třech |
| Start s 8800 složkami (`index.js` 8 MB) | 0,25 s ve Firefoxu, 0,27 s v Chromu, 0,37 s v Brave |

Prohlížeče běžely bez okna a ovládal je skript.
