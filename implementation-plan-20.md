# Implementační plán 20: filtr animací

Zdroj: nahrávka Watch Me `20261224-143148` z 2026-12-24 (celá, 3:51).
Stav: **schválený a implementovaný 2026-12-24**.

Výsledek na 17 088 skutečných animacích (jen čtení): letiště a typ letu se filtrují hned, první
načtení údajů trvá 35–40 s, první měření velikostí dalších 17–20 s (odhad níže byl nižší, brzdí
hlavně disk) a další start s uloženým filtrem asi 2–4 s. Výběr podle data a času souhlasil se
`scene.json` u všech 400 namátkou vybraných animací.

Změna proti návrhu 1 podle vašich odpovědí: u Aircraft in image musí být na snímku všechny vybrané
typy, přibyly filtry **bez známky** a **počet letadel**. Filtry podle stavu a fotky se dělat nebudou.

## Cíl

Vedle Show rectangle přibude tlačítko **Filter**. Otevře modální okno, kde si vyberete, které animace
má levý seznam ukazovat: podle letiště, typu letu, typu a počtu letadel, velikosti hlavního letadla,
známky, data a času. Filtr si aplikace pamatuje i po restartu a oblíbené filtry půjdou uložit pod jménem.

## Tlačítko

Podle červených obdélníků v nahrávce (0:07 až 0:16). Show rectangle se zkrátí:

```
[        Show rectangle        ] [▽ Filter]
[        Show Keypoints        ] [   …    ]
```

- **Prázdný trychtýř:** filtr je vypnutý. **Plný trychtýř:** filtr je zapnutý.
- V nahrávce jste nejdřív řekl „record“ a hned to opravil na „filter“. Platí Filter.

## Okno

```
Saved filters: [ Ranní approach EGLL  v ] [Save as…] [Delete]
---------------------------------------------------------------
Airport            [x] All   [ ] EGLL  [ ] LKPR  [ ] LOWI  [ ] OMDB
Type               [x] All   [ ] approach  [ ] takeoff  [ ] flyby
Main aircraft      [x] All   seznam 18 typů se zaškrtávátky
Aircraft in image  [x] All   stejný seznam, na snímku musí být všechny vybrané
Aircraft count     [x] All   [ ] 1  [ ] 2  [ ] 3 or more
Main aircraft min. width [0] px   height [0] px     (0 = bez omezení)
Grade              [x] All   [ ] 1  [ ] 2  [ ] 3  [ ] None
Date               [ ] from [1. 2.] to [31. 3.]
Time               [ ] from [08:00] to [10:00]
---------------------------------------------------------------
Matches 214 of 17088                  [Clear]  [Cancel]  [Apply]
```

- **All** je výchozí a znamená bez omezení. Zaškrtnutím položky se All vypne, po odškrtnutí poslední
  se zase zapne.
- Uvnitř jednoho řádku stačí, když platí **jedna** z vybraných hodnot. Mezi řádky musí platit
  **všechno** najednou.
- Výjimka je **Aircraft in image**: na snímku musí být **všechny** vybrané typy, třeba Boeing 747
  společně s A380. Další letadla na snímku nevadí.
- **None** u Grade najde animace bez známky. Jde kombinovat, například None a 3.
- Nabídka letišť a typů letadel se bere z otevřené složky, nic není napevno.
- Počet odpovídajících animací se mění hned při klikání.
- **Clear** vrátí všechna pole na výchozí hodnoty. Seznam se změní po **Apply**, **Cancel** nechá
  původní filtr.
- **Save as…** uloží nastavená pole pod jménem, stejné jméno se po dotazu přepíše. Výběr uloženého
  filtru vyplní pole. Uložené filtry přežijí restart.

### Odkud se hodnoty berou

| Pole | Zdroj |
|---|---|
| Airport, Type | název složky animace, například `…-EGLL-approach` |
| Main aircraft | `scene.json`: letadlo, na které `target_slot` ukazuje jako na cíl záběru |
| Aircraft in image | `scene.json`: `type` všech letadel |
| Aircraft count | `scene.json`: počet letadel |
| Min. width, height | obdélník z klíčových bodů (stejný jako Show rectangle), jen část uvnitř obrázku |
| Grade | `tags.json` |
| Date, Time | `scene.json`: místní čas scény na letišti (`sampled_local_time`) |

- **Datum a čas jsou z nasimulované scény**, ne z doby renderování. Všechny složky jsou totiž
  z prosince 2026, takže váš příklad „mezi únorem a březnem“ dává smysl jen pro čas scény. Ten pokrývá
  celý rok a hodiny zhruba od 5 do 20.
- Rok je ve všech prověřených scénách 2020, proto se zadává jen den a měsíc. Rozsah může jít i přes
  Nový rok (1. 11. až 28. 2.) a čas přes půlnoc. Obě krajní hodnoty se počítají.

## Chování seznamu

- Stránky, šipky, A, D, S, známky i Alt+S pracují jen s vyfiltrovanými animacemi. Pod seznamem bude
  například `214 of 17088 animations`.
- **Seznam se při práci sám nemění.** Když filtrujete známku 1 a změníte ji na 2, řádek zůstane do
  dalšího Apply, Reload nebo Ctrl+R. Jinak by se přechod na další animaci rozbil.
- Otevřená animace zůstane vybraná, pokud filtru odpovídá. Jinak se otevře první nalezená.
- **Delete Selected smaže jen označené animace, které jsou ve filtru.** Okno s potvrzením napíše, kolik
  označených je skrytých. Ty zůstanou označené a nesmažou se.
- Když nic neodpovídá, seznam je prázdný a aplikace to napíše.
- Animace bez `scene.json` nebo s jiným názvem je vidět, dokud filtr nepotřebuje údaj, který jí chybí.

## Rychlost

Změřeno na vašich 17 088 animacích (jen čtením, 8 vláken):

| Co | Čas |
|---|---|
| Letiště a typ letu z názvu | okamžitě |
| Údaje ze všech `scene.json` | asi 11 s |
| Ověření, zda se `scene.json` změnily | asi 2 s |
| Známky všech animací | asi 0,5 s |
| Velikost letadla | 0,8 ms na animaci, tedy asi 13 s na všechny |

- Údaje se načtou na pozadí a uloží do mezipaměti na disku mimo data renderu. Dlouhé čekání je tak
  jen poprvé, při dalších startech se přečtou jen nové a změněné soubory.
- Velikost se počítá, až když ji filtr poprvé potřebuje, a uloží se také.
- Okno i seznam během načítání ukazují postup. Aplikace nezamrzne a seznam se ukáže, až je filtr
  spočítaný, aby v něm nebyly nesprávné animace.

## Kroky

### 1. Pravidla filtru (`core/animation_filter.py`, nový soubor)

- Neměnný `AnimationFilter` se všemi poli, `is_active()`, `matches(údaje)` a převod na JSON a zpět.
- Vadný uložený filtr se bere jako prázdný.

**Ověření:** nový `test_animation_filter.py`: každé pole zvlášť, kombinace, všechny vybrané
typy na snímku, bez známky, 3 a více letadel, chybějící údaje, rozsahy včetně krajních hodnot, přes Nový rok a přes půlnoc, uložení a načtení.

### 2. Údaje o animacích (`core/keypoints.py`, `core/prompt_queue.py`, nový `core/animation_index.py`)

- `keypoints.py`: čtení typů a počtu letadel, hlavního letadla a místního času ze `scene.json` a velikost
  hlavního letadla. `prompt_queue.py`: typ letu z názvu, vedle dnešního letiště.
- `animation_index.py`: načtení na pozadí po částech, postup, zrušení a mezipaměť na disku.

**Ověření:** testy na malých stromech: dvě letadla s cílem na druhém místě, chybějící a vadný
`scene.json`, změněný soubor se přečte znovu, poškozená mezipaměť se zahodí, zrušení při změně složky.

### 3. Okno filtru (`ui/filter_dialog.py`, nový soubor)

- Pole, počet nalezených, Clear, Cancel, Apply a uložené filtry podle návrhu výše.

**Ověření:** nový `test_filter_dialog.py`: chování All, počet, Clear, Cancel, uložení, přepsání
a smazání pojmenovaného filtru.

### 4. Seznam a tlačítko (`ui/animation_panel.py`, `ui/main_window.py`)

- Tlačítko s nakresleným trychtýřem a filtrovaný seznam vedle úplného.
- Uložení filtru a pojmenovaných filtrů do nastavení. Po startu se poslední filtr použije znovu.
- Delete Selected jen pro animace ve filtru.

**Ověření:** testy: plný a prázdný trychtýř, stránky a šipky ve filtru, známka řádek neskryje, Reload
ano, Alt+S, mazání se skrytými označenými, restart, žádná shoda, přepnutí složky během načítání.

### 5. Dokumentace a závěrečná kontrola

- `README.md` (nová část o filtru, levý panel) a `CLAUDE.md` (nová pravidla o názvech a `scene.json`).
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Skutečná aplikace s odděleným nastavením nad ostrými daty jen pro čtení: rychlost a namátková
  kontrola nalezených animací proti `scene.json`.

## Rizika

- **První načtení** po otevření velké složky trvá asi 11 s, po restartu počítače možná déle.
- **Velikost potřebuje složku s modely.** Bez ní, nebo když model chybí, velikost nejde zjistit. Pole
  se vypnou a okno napíše proč. Uložený filtr s velikostí pak nic nenajde a aplikace to vysvětlí.
- **Zapomenutý filtr:** po startu může být v seznamu méně animací, než čekáte. Upozorní na to plný
  trychtýř a počet pod seznamem.

## Předpoklady

- „IKO“ v nahrávce je kód letiště ICAO.
- **Hlavní letadlo:** `target_slot` jsem porovnal se vzdáleností cíle zapsanou ve scéně. Ve všech 23
  scénách se dvěma letadly ze vzorku 1 500 ukázal na správné letadlo. Víc letadel má jen 322 animací.
- Má-li animace víc obrázků, rozhoduje první z nich. Ve vašich datech má každá jeden.
- Šířka a výška jsou v pixelech původního obrázku (1672 × 941). Ve vzorku je polovina letadel užší než
  asi 150 px a nižší než asi 50 px.
- Animace bez `scene.json` nemá počet letadel, takže ji filtr podle počtu nenajde.
- Výběr víc typů v Aircraft in image najde jen snímky s víc letadly. Těch je 322, takže některé
  dvojice nemusí najít nic.

## Otázky (rozhodnuto 2026-12-24)

1. **Musí být na snímku všechny vybrané typy, nebo stačí jeden?** Všechny.
2. **Které další filtry přidat?** Bez známky a počet letadel. Stav (schválené, označené,
   nerozhodnuté) a fotka ne.
