# Implementační plán 24: Klávesy A, Ctrl+A, R a C, rychlejší blikání a režim Cycle

Zdroj: nahrávka Watch Me `20261225-235513` (3:10, celá) z 2026-12-25,
doplněná o odpovědi na otevřené otázky (klávesa C).
Stav: **schválený a implementovaný 2026-12-26**.

Změna 2026-12-26 po první verzi (commit `bbc4567`): jiné pořadí fází a fáze bez bodů trvají vteřinu.
Tabulka a kroky níže už popisují nový stav.

Výsledek první verze: na kopiích dvou skutečných animací (`2026-12-06-07-58-45` a `07-59-03-EGLL-approach`) proběhly čtyři fáze
ve správném pořadí po 495 až 504 ms a přepnutí trvalo asi 3 ms. V pauze ve fázi 3 i 4 fungoval výběr všech
52 bodů, jejich posun a Ctrl+Z, ve fázi 3 i R. Zkouška běžela v okně mimo obrazovku se simulovanou myší a klávesami, ručně
v aplikaci to vyzkoušené není.

Odchylka od návrhu: v pauze ukazuje combo box jen **Paused**. Delší „Cycle (paused)“ se do něj nevešlo a širší
combo box by roztáhl celý panel vrstev.

## Cíl

1. Klávesa **A** nebude dělat nic.
2. **Ctrl+A** vybere všechny body všech letadel ve snímku.
3. Ručně změněný bod bude blikat rychleji, barva se změní **každou půlvteřinu**.
4. Klávesa **R** udělá totéž co tlačítko **R** vedle Show Keypoints, včetně dotazu.
5. V combo boxu vedle nadpisu Layers přibude za Custom položka **Cycle**. Střídá čtyři pohledy:

| Fáze | Obrázek | Keypoints | Rectangle | Trvá |
|---|---|---|---|---|
| 1 | jen `render.png` | ne | ne | 1 s |
| 2 | jen `render-photo.png` | ne | ne | 1 s |
| 3 | jen `render-photo.png` | **ano** | ne | 0,5 s |
| 4 | jen `render.png` | **ano** | ne | 0,5 s |

Po fázi 4 následuje zase fáze 1. Celé kolo trvá 3 vteřiny.

6. Klávesa **C** Cycle pozastaví a dalším stiskem zase rozjede. Když se zastaví ve fázi 3 nebo 4, kdy jsou
   body vidět, dají se body **upravovat**.

Původně zmíněné nové tlačítko (1:01) se dělat nebude, v 1:07 ho nahradila položka v combo boxu.

## Výchozí stav

- **A** dnes schválí vybranou animaci (nebo schválení zruší) a přejde na další. **R** samotné nedělá nic,
  Ctrl+R je Reload.
- Změněný bod bliká po vteřině (`DOT_BLINK_MS = 1000`).
- Combo box má Default a Custom. Změna oka, R nebo pořadí ho přepne na Custom.

## Kroky

### 1. Klávesa A: `ui/main_window.py`

- Schvalování na A zmizí i s funkcemi, které pak nikdo nepoužije (`approve_and_next`,
  `toggle_approved_selected`).
- Klávesu musí aplikace dál zachytit a zahodit. Jinak by ji dostal prvek, na který se naposledy kliklo: ověřil
  jsem, že combo box po stisku A přeskočí na položku od „a“, takže by se potichu změnil vybraný prompt.
- V textovém poli se „a“ píše dál. Běžící Alt+S klávesa A už nezastaví.
- **Ověření:** testy, že A nezmění schválení, výběr animace ani prompt a že v textovém poli píše. Testy, které
  dnes schvalují přes A, se přepíšou na D nebo na palec.

### 2. Ctrl+A: `ui/main_window.py`

- Vybere všechny nakreslené body letadel, která alespoň částí zasahují do obrázku, i ty jejich body, které leží
  vedle něj. Vybrané body pak jdou společně táhnout, skrýt nebo resetovat jako dnes.
- Letadlo celé mimo obrázek a body odškrtnuté v okně Keypoints se nevyberou, protože nejsou vidět.
- Funguje ve stejnou chvíli jako úpravy myší: Show Keypoints zapnuté, posuvník bodů na zobrazeném snímku,
  nic se nepřehrává. V Cycle jen při pozastavení s viditelnými body (krok 8). Jinak neudělá nic.
- V textovém poli Ctrl+A dál označí text.
- **Ověření:** testy na jedno a dvě letadla, letadlo přes okraj, letadlo mimo obrázek, odškrtnutý bod, vypnuté
  Show Keypoints a textové pole.

### 3. Rychlejší blikání: `ui/image_view.py`

- `DOT_BLINK_MS` na 500: půl vteřiny vlastní barva, půl vteřiny fialová.
- **Ověření:** upravený stávající test.

### 4. Klávesa R: `ui/main_window.py`, `ui/animation_panel.py`

- Zavolá stejnou funkci jako tlačítko, takže se objeví stejné okno „Reset all manual changes of keypoints in …?“.
- Když ve snímku není co resetovat, tlačítko je šedé a ani klávesa nic neudělá.
- Ctrl+R zůstane Reload. Nápověda tlačítka zmíní klávesu R.
- **Ověření:** testy na Yes, No, snímek bez změn, textové pole a Ctrl+R.

### 5. Pořadí fází: `core/layer_presets.py`

- Čtyři fáze budou zapsané tady, protože jména `render.png` a `render-photo.png` smí podle CLAUDE.md znát jen
  tento modul. Bez Qt.
- Funkce vrátí pro daný snímek fáze a viditelnost vrstev. Pořadí vrstev nemění, takže obrázek zachová velikost
  a při přepínání neposkočí.
- Fáze, jejíž obrázek ve snímku chybí, se vynechá. Bez `render-photo.png` se tedy střídá jen `render.png` bez
  bodů a s body.
- **Ověření:** testy na oba obrázky, jen jeden, žádný a na strom s jinými jmény.

### 6. Položka Cycle: `ui/layers_panel.py`

- Třetí položka combo boxu a signál, že si ji uživatel vybral.
- Oči v seznamu ukazují právě zobrazenou fázi.
- Kliknutí na oko nebo R a přetažení vrstvy Cycle ukončí a přepne na Custom. Zůstane to, co bylo zrovna vidět,
  s touto změnou.
- **Ověření:** testy panelu na výběr položky a na přechod do Custom.

### 7. Běh cyklu: `ui/main_window.py`

- Časovač: 1000 ms ve fázi bez bodů, 500 ms ve fázi s body. Výběr Cycle začne fází 1, až když jsou oba obrázky načtené.
- Otevření jiné animace Cycle nevypne, běžící cyklus v ní začne zase fází 1. Dnešní návrat na Default platí
  dál jen pro Custom.
- Oba obrázky i body se připraví předem a časovač je jen prohazuje. Nesmí při každé fázi znovu načítat snímek:
  mezi tím by klávesa S a tagy hlásily „is still loading“ a Alt+S by dostávalo falešné zprávy o novém snímku.
- Tlačítko Show Keypoints se rozsvěcí ve fázích 3 a 4, Show rectangle je zhasnuté. Na obě se během
  cyklu nedá kliknout a po jeho konci se vrátí do stavu před ním.
- Dokud cyklus běží, body se nedají upravovat, takže nefunguje ani R, Ctrl+A a Ctrl+Z. Paměť pro Ctrl+Z ale
  přežije běh cyklu i návrat z něj, dokud je zobrazený stejný snímek.
- Návrat: **Default** nastaví výchozí vrstvy, **Custom** vrátí vrstvy tak, jak byly před cyklem.
- Přehrávání, posun snímků, zoom, F1 až F6, S, D, tagy a Alt+S fungují i během cyklu.
- Když chybí složka s modely nebo `scene.json`, obrázky se střídají bez bodů a stavový řádek řekne proč. Když
  chybí oba obrázky, zůstanou výchozí vrstvy a stavový řádek to také řekne.
- **Ověření:** testy na pořadí fází a jejich délku, přechod na jinou animaci, návrat do Default a Custom,
  obnovení tlačítek, chybějící obrázky, tag a S během cyklu, zavření okna.

### 8. Pozastavení klávesou C: `ui/main_window.py`, `ui/layers_panel.py`

- **C** zastaví cyklus v právě zobrazené fázi, další **C** ho rozjede. Zobrazená fáze pak trvá ještě
  celou svou dobu a pokračuje se další.
- **Pozastaveno ve fázi 3 nebo 4:** body jdou upravovat stejně jako mimo Cycle, tedy myší, nabídkou pravého
  tlačítka, Ctrl+A, R (klávesa i tlačítko) a Ctrl+Z. Změněné body dál blikají.
- **Pozastaveno ve fázi 1 nebo 2:** obrázek stojí, body nejsou vidět a upravovat není co.
- Po rozjetí se úpravy hned projeví ve fázích 3 a 4. Výběr bodů se zruší. Rozdělaný tah myší se stiskem C
  zahodí, jako dnes při spuštění přehrávání.
- Combo box při pozastavení ukazuje **Paused**, aby bylo poznat, proč se obraz nemění.
- Šipky a otevření jiné animace pauzu nezruší: nový snímek se ukáže ve stejné fázi, takže jde upravovat body
  jednu animaci za druhou. Když v něm obrázek té fáze chybí, ukáže se druhý, body zůstanou zapnuté nebo vypnuté.
- Nový výběr Cycle v combo boxu pauzu zruší a začne fází 1.
- Mimo Cycle klávesa C nic neudělá, ani nepřepne prompt (stejný důvod jako u A). V textovém poli píše, podržená
  platí za jeden stisk a za běhu Alt+S jen zastaví Alt+S jako ostatní klávesy.
- **Ověření:** testy na pauzu v každé ze čtyř fází, posun bodu, Ctrl+A, R a Ctrl+Z v pauze, úpravu viditelnou
  po rozjetí, zákaz úprav za běhu, přechod na jinou animaci v pauze a C mimo Cycle.

### 9. Cycle s Camera focus a maskou: `ui/main_window.py`

- Se zapnutým Camera focus se rozostří oba obrázky předem a výsledek se drží, dokud se nezmění snímek nebo
  posuvník. Jinak by se v každé fázi počítal znovu.
- Maska se řídí svým tlačítkem jako dosud. Když je zapnutá, kreslí se přes všechny fáze.
- **Ověření:** test, že se rozostření počítá pro každý obrázek jen jednou, a test s Mask a Mask 2.

### 10. Dokumentace

- README: tabulka zkratek (A pryč, přibude R, C a Ctrl+A), rytmus blikání, popis Cycle a zmínky o A
  v ostatních kapitolách. Text v hlavičkách dotčených modulů.
- CLAUDE.md se nemění.

### 11. Celkové ověření

1. `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` (testy po částech souběžně).
2. Na **kopii** animace z nahrávky (`2026-12-06-07-58-45-EGLL-approach`): posunout bod a sledovat blikání, Ctrl+A
   a společný posun, R s odpovědí No a Yes.
3. Zapnout Cycle, porovnat snímky obrazovky všech čtyř fází s tabulkou nahoře a změřit jejich délku.
4. Pozastavit klávesou C ve fázi 3, posunout bod, vrátit ho Ctrl+Z, posunout znovu a rozjet. Totéž ve fázi 4.
5. Přejít na jinou animaci za běhu i v pauze, vrátit se do Default a Custom.

## Rizika

- **Schvalování z klávesnice:** bez A zbývá S, které navíc přidá prompt do fronty. Schválit bez promptu nebo
  schválení zrušit půjde jen myší na palec.
- **Souběh dvou časovačů:** blikání bodu a Cycle mají stejný rytmus. Změněný bod bude ve fázi 3 nejspíš ve
  své barvě a ve fázi 4 fialový.
- **Trefit fázi s body:** jsou vidět vteřinu v kuse ze tří (fáze 3 a 4), takže C stačí stisknout během ní.
  Kdo ji mine, stiskne C ještě dvakrát.
- **Největší zásah jsou kroky 7 a 8**, protože sahají na zobrazování snímku. Hlídají je stávající
  testy vrstev, masky, rozostření a přehrávání.

## Předpoklady

- „Render foto“ je `render-photo.png`.
- Ctrl+A bere i body vedle obrázku, pokud jejich letadlo do obrázku zasahuje.
- Cycle se neukládá, po startu aplikace je vždy Default.
- Pauza vydrží i při přechodu na jiný snímek nebo animaci, dokud ji nezruší C.

## Rozhodnuto

1. **Přechod na jinou animaci:** Cycle zůstane zapnutý.
2. **Úpravy bodů v Cycle:** za běhu ne. Klávesa C cyklus pozastaví, a když jsou body vidět, jdou upravovat.
   Další C ho zase rozjede.

Otevřené otázky nezbývají.

## Commit

Jeden commit s kódem, testy, dokumentací a tímto plánem, až o něj požádáš. `assets/prompts_old/`
a `assets/scripts/` zůstanou mimo.
