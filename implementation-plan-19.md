# Implementační plán 19: známka obrázku (tags.json)

Zdroj: nahrávka Watch Me `20261224-112547` z 2026-12-24 (celá, 1:33).
Stav: **návrh 2, schválený a implementovaný 2026-12-24**.

Výsledek na kopii čtyř skutečných animací: známky zadané klávesami české klávesnice (+, ě, š) se
uložily vedle `scene.json`, přežily restart a klávesa 0 (é) známku i soubor smazala. První zobrazení
stránky trvá 0,2 až 0,3 s, dříve jen čtení schválení trvalo asi 0,7 s. Řádky seznamu se nově
přizpůsobí i úzkému panelu, aby kvůli nové ikoně nepřibyl vodorovný posuvník.

Změna proti návrhu 1 podle vašich odpovědí: po zadání známky se přejde na další animaci. Tvar
souboru a přesun 100 % na Ctrl+1 platí podle návrhu.

## Cíl

Obrázky dostanou tagy. Prvním tagem je **známka kvality** `grade` s hodnotou 1, 2 nebo 3. Zadává se
klávesami **1**, **2** a **3**, klávesa **0** ji smaže. Známka je vidět v seznamu animací vedle ikony
palce a ukládá se do nového souboru `tags.json` ve složce obrázku, vedle `scene.json`.

## Umístění

Podle červeného čtverce v nahrávce (0:15) hned vlevo od palce:

```
| 2026-12-06-07-55-50-EGLL-approach        👍 🗑 |   bez známky
| 2026-12-06-07-56-04-EGLL-approach    [2] 👍 🗑 |   se známkou
```

Známka je číslice v zaobleném rámečku velkém jako ikona (18 × 18 px). Místo pro ni je vyhrazené
vždy, takže se název při zadání známky neposune. Bez známky zůstane prázdné.

## Co ukázala skutečná data

Prošel jsem 16 022 ze 17 088 animací v `render_new`.

| Co | Výsledek |
|---|---|
| Obrázků v animaci | vždy právě jeden (ze 40 složek snímků) |
| `scene.json` ve složce obrázku | vždy |
| Existující `tags.json` | žádný |
| První přečtení 100 malých souborů (jedna stránka) | asi 0,7 s, v osmi vláknech 0,1 s |
| Vaše klávesnice | anglická i česká QWERTY |

Jeden řádek seznamu tedy odpovídá jednomu obrázku.

## Chování

- **1, 2, 3** uloží známku obrázku, který je právě zobrazený ve vybrané animaci. Nová známka
  nahradí starou. **0** známku smaže.
- Funguje horní řada kláves i numerická klávesnice. Na **české klávesnici** stačí stisknout klávesu
  s číslicí **bez Shiftu**, i když píše +, ě, š nebo é. Shift nevadí.
- Klávesy platí v celém okně kromě textových polí, kde se dál píše (cesta, číslo stránky).
- Po uložení se **přejde na další animaci** stejně jako u kláves A, D a S, i přes konec stránky. Na
  poslední animaci výběr zůstane. Totéž platí pro **0**, protože i A a D přecházejí dál, když
  schválení nebo označení ruší.
- Zadaná známka je hned vidět na řádku, ze kterého se odešlo. Oprava: šipka nahoru a správná
  číslice.
- Držení klávesy uloží známku jen jednou, aby se neoznámkovalo víc animací za sebou.
- Když se známka neuloží (chyba zápisu, vadný soubor), výběr zůstane a stavový řádek napíše proč.
- Známka je nezávislá na schválení a označení ke smazání. Barva řádku se nemění.
- Než se animace načte, klávesa nic neuloží, nepřejde dál a stavový řádek to napíše.
- Během Alt+S číslice dávku jen zastaví, stejně jako ostatní klávesy.
- Známky přežijí restart. Reload a Ctrl+R je načtou znovu ze souborů.
- Má-li animace víc obrázků, každý má vlastní `tags.json` a řádek ukáže známku prvního
  oznámkovaného. Ve vašich datech to nenastává.

### Klávesa 1 je už obsazená

Dnes přepíná zobrazení na 100 %. To se **přesune na Ctrl+1** a v menu View zůstane.

### Soubor

`<animace>/frame20/tags.json`, vedle `scene.json`:

```json
[
  {"name": "grade", "value": 2}
]
```

- Podle nahrávky je to **pole tagů**, takže další tagy půjdou přidat jako další položky.
- Cizí tagy v souboru zůstanou zachované. Po smazání posledního tagu se smaže i soubor.
- Soubor, který nejde přečíst nebo má jiný tvar, aplikace **nepřepíše** a napíše to.
- Zápis je přes dočasný soubor, takže při pádu nezůstane napůl zapsaný.

## Kroky

### 1. Čtení a zápis tagů (`core/tags.py`, nový soubor)

- `read_grade(frame_folder)`: 1 až 3, nebo nic.
- `write_grade(frame_folder, grade)`: uloží nebo smaže známku podle pravidel výše.
- `animation_grade(animation_folder)`: známka pro řádek. Hledá `tags.json` ve složkách snímků bez
  procházení obrázků.

**Ověření:** nový `test_tags.py`: uložení, změna, smazání, zachování cizích tagů, zmizení souboru,
vadný soubor zůstane beze změny, neplatná hodnota, víc snímků.

### 2. Zobrazení v seznamu (`ui/animation_panel.py`)

- Nová hodnota řádku a její vykreslení vlevo od palce, název se zkrátí dřív.
- Schválení i známky celé stránky se načtou v osmi vláknech. První zobrazení stránky by tak mělo být
  rychlejší než dnes, i když se čte dvakrát víc souborů.

**Ověření:** testy v `test_main_window.py`: poloha vedle palce, číslice v pixelech, prázdné místo bez
známky, stejná poloha názvu, klik na palec a koš funguje dál, známka po přepnutí stránky a Reload.

### 3. Klávesy (`ui/main_window.py`)

- 0 až 3 mezi klávesy celého okna. Číslice se pozná podle fyzické klávesy, aby fungovala česká
  klávesnice.
- 100 % na Ctrl+1.
- Po úspěšném uložení výběr další animace stejnou cestou jako A, D a S.
- Chyba zápisu jde do stavového řádku, řádek seznamu ani výběr se nezmění.

**Ověření:** testy: 1 až 3, přepsání, 0 se známkou i bez ní, česká klávesnice, numerická klávesnice,
Shift, přechod na další animaci, přes konec stránky a na poslední, známka na správném řádku po
přechodu, držená klávesa, psaní do pole stránky, nenačtená animace, Alt+S, chyba zápisu,
Ctrl+1 a nezměněné přiblížení po klávese 1.

### 4. Dokumentace a závěrečná kontrola

- `README.md`: levý panel, soubory, které aplikace píše, nová část o tagách, klávesové zkratky, seznam
  plánů. `CLAUDE.md`: tvar `tags.json` patří jen do `core/tags.py`.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Skutečná aplikace na **kopii** několika vašich animací, aby zkouška nezapsala známky do ostrých dat.
  Rychlost stránky změřím na ostrých datech jen čtením.

## Rizika

- **Nový soubor v datech renderu:** aplikace dosud píše jen do složky animace, teď poprvé i do složky
  obrázku. Když renderer nebo jiný nástroj složku snímku vytvoří znovu, známka zmizí.
- **Delete Selected** smaže se složkou i známku.
- **Zvyk na klávesu 1:** kdo ji používá pro 100 %, omylem uloží známku a přejde dál. Vrátí ji
  šipka nahoru a klávesa 0.
- **S také přechází dál:** kdo chce obrázek oznámkovat i schválit přes S, musí se po jedné z kláves
  vrátit šipkou nahoru.
- **Fyzické klávesy** se poznají podle kódů Windows. Na jiném systému by fungovaly číslice podle
  rozložení, u české klávesnice tedy se Shiftem.

## Předpoklady

- „Vedle ikony ruky“ je palec nahoru, „scéne .json“ je `scene.json` a „tag s .json“ je `tags.json`.
- „Uživatel označí daný obrázek“ znamená vybrat řádek v seznamu animací.
- Na pořadí známek nezáleží, aplikace jen ukládá číslo. Všechny známky vypadají stejně.
- Známka se zadává jen klávesnicí. Filtrování ani řazení podle známky nahrávka nepožaduje.

## Otázky (rozhodnuto 2026-12-24)

1. **Vyhovuje tvar souboru?** Ano, pole `[{"name": "grade", "value": 2}]`.
2. **Má se po zadání známky přejít na další animaci?** Ano.
3. **Může se 100 % přesunout z klávesy 1 na Ctrl+1?** Ano.
