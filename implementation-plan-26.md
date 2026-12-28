# Implementační plán 26: Auto Approve místo tlačítka Photo a odstranění prompty při zamítnutí

Zdroj: nahrávka Watch Me `20261226-211431` (9:21, celá) z 2026-12-26.
Stav: **schválený a hotový 2026-12-26**, necommitnutý.

## Cíl

1. Tlačítko **Photo** zmizí a na jeho místě bude **Auto Approve**.
2. Auto Approve projde šedé animace a podle obdélníků letadel každou buď schválí (zeleně, i s promptou, jako S),
   nebo označí ke smazání (červeně). Nic nesmaže.
3. Rozhodnutí pak projdeš a můžeš změnit. Když schválenou animaci zamítneš (D), její prompta zmizí z fronty.
   Když ji znovu schválíš (S), prompta se zase vytvoří.

## Pravidla

Obdélník je ten, který kreslí **Show rectangle**, včetně bodů změněných ručně. Posuzuje se každé letadlo, jehož
obdélník aspoň částečně zasahuje do obrázku. Animace projde, jen když projdou všechna. Animace, která v obrázku
žádné letadlo nemá, neprojde (rozhodnuto 2026-12-26) a souhrn ji vypíše jménem.

| Pravidlo | Výchozí hodnota | Kdy letadlo neprojde |
|---|---|---|
| Malé letadlo | 256 × 256 px | obdélník se do rozměru vejde (šířka i výška), ale není celý v obrázku |
| Overflow | 20 % | obdélník je větší a mimo obrázek je víc než 20 % jeho plochy |
| Max overflow top, right, bottom, left | 1000 px každý | obdélník na některé straně přesahuje obrázek o víc než limit |

Hodnota přesně na limitu projde. Platí pozdější verze z nahrávky: čtyři přesahy místo „maximálního obdélníku
o 50 % většího“ (2:29) a 1000 px místo 400 px (4:17).

### Zkouška na tvých datech

Pravidla jsem pustil nad `render_new`, jen pro čtení, s výchozími hodnotami:

| Animace | Projde | Neprojde | Bez letadla v obrázku |
|---|---|---|---|
| 806 neschválených | 613 | 189 | 4 |
| 1 628 náhodně vybraných už schválených | 1 490 | 138 (8,5 %) | 0 |

- Z neprošlých 189 jich 145 přesahuje jen procenta, 41 procenta i 1000 px a 3 jsou malá letadla na okraji.
- `13-58-32`, `13-58-52` i `13-59-06` (3 % mimo, 19 px vlevo) vyšly jako v nahrávce: OK.
- `13-58-27`, `13-58-45` a `13-58-48` už na disku nejsou. Podle snímků z nahrávky mají mimo obrázek zhruba 29 %,
  60 % (a asi 1 200 px vpravo) a 55 %, takže by neprošly, jak jsi říkal.
- `13-58-57`, o které jsi řekl „ke smazání“, na disku také není a neověřil jsem ji.
- **Výchozí pravidla jsou o něco přísnější než ty:** neprošlo by jimi 8,5 % vzorku, který už je schválený.
- Měření všech 806 animací trvalo 9 s, bez zobrazování. Proto se snímky během běhu zobrazovat nebudou.

## Jak to funguje dnes (ověřeno v kódu)

- **D promptu neodstraní.** Vezme zpět schválení a označí řádek červeně, ale soubor v `prompt_queue/to_process`,
  `prompt.md` i záznam v `ai-mod-config.json` zůstanou. Totéž platí pro palec a pro Delete Selected.
- **Přepínač je D, ne S.** Druhé D značku zruší. S vždy jen schvaluje.
- **Druhé S na zelené animaci něco dělá:** znovu náhodně vybere šablonu. Když má sezóna víc šablon (zima),
  může do fronty přidat druhou promptu pro stejný obrázek. Ve tvých datech se to zatím nestalo.

## Kroky

### 1. Odstranit Photo

- `ui/animation_panel.py`: tlačítko, signál `photo_toggled` a `is_photo_on`.
- `ui/main_window.py`: `_on_photo_toggled` a větev, která otevírá animaci na prvním snímku s fotkou.
- `core/prompt_queue.py`: `first_photo_frame`, který pak nikdo nepoužívá. Vrstva `render-photo.png` a Cycle zůstávají.
- **Ověření:** testy Photo se odstraní, animace se otevírají na stejném čísle snímku jako dnes s vypnutým Photo.

### 2. Odstranění prompty při zamítnutí

- `core/prompt_queue.py`: nová funkce smaže soubory animace z `to_process` (podle `queue_file` v záznamu) a
  `prompt.md`. Složky `processed` a hotové `render-photo.png` se nedotkne.
- `core/review.py`: záznam v `prompts` zůstane jako historie a dostane `removed_at`. Barevná značka nad posuvníkem
  pak zmizí.
- Volá se vždy, když animace přijde o schválení nebo dostane značku ke smazání: D, koš i odebrání palce. Smaže i
  promptu přidanou ručně přes Add. Delete Selected ji odstraní také, než smaže složku.
- Když soubor nejde smazat, stavový řádek to řekne.
- S na zelené animaci, která už promptu má, další nepřidá a jen přejde na další řádek. Jinou šablonu jde dál
  přidat přes Add.
- **Ověření:** testy S → D → S (soubor vznikne, zmizí, vznikne), palec, koš, chybějící soubor, prompta už
  zpracovaná, dvojí S.

### 3. Vyhodnocení pravidel: nový `core/auto_approve.py`

- Limity a čistá funkce, která z obdélníků a velikosti obrázku vrátí „projde“ nebo důvody zamítnutí.
- Obdélníky dodá `core/keypoints.py`, protože jen ten smí znát `scene.json` a klíčové body.
- Hodnotí se první snímek s `render.png`, stejně jako u Alt+S. Všech 806 zkoušených animací má jediný snímek.
- **Ověření:** testy každého pravidla na hranici i těsně za ní, více letadel, letadlo celé mimo obrázek.

### 4. Schválení s promptou bez otevřené animace

- Výběr sezóny, šablony a zápis prompty se z `main_window.py` přesune do funkce v `core`, kterou použije S,
  Alt+S i Auto Approve. Všechny tři se tak budou chovat stejně.
- **Ověření:** dosavadní testy S a Alt+S projdou beze změny (kromě dvojího S z kroku 2).

### 5. Dialog a průběh: nový `ui/auto_approve_dialog.py`

- Tlačítko mezi Reload a Delete Selected otevře modální okno uprostřed aplikace:

```text
Aircraft up to       [256] x [256] px must be entirely inside
Overflow             [20] % of the rectangle
Max overflow   top [1000]  right [1000]  bottom [1000]  left [1000] px

806 animations to approve
                                   [Auto Approve]  [Cancel]
```

- Počet se zjišťuje na pozadí. Přečíst schválení všech 19 450 animací trvalo 15 s, do té doby okno píše „Counting…“.
- Po spuštění se ukáže progress bar, počty schválených a zamítnutých a tlačítko **Stop**. Běží to ve vlákně, okno
  nezamrzne. Stop dokončí rozdělanou animaci a hotová rozhodnutí nechá.
- Na konci souhrn: schváleno, zamítnuto, bez prompty, neposouzeno (s důvodem) a jména
  animací označených ke smazání proto, že v obrázku nemají letadlo.
- Limity se pamatují do příštího spuštění.
- Bez složky s modely letadel tlačítko řekne, že ji je třeba nejdřív vybrat.
- **Ověření:** testy dialogu, běhu, Stop, filtru a více stránek. Pak ruční zkouška na kopii několika animací
  s vlastní složkou fronty, aby se nesáhlo na ostrá data.

### 6. Dokumentace a kontroly

- `README.md`: Photo pryč, nová kapitola Auto Approve, změna u D, S, palce a Delete Selected. `CLAUDE.md`: doplnit
  nový modul, pokud bude znát některé z vyjmenovaných jmen.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.

## Předpoklady

- Prochází se **všechny stránky**, ale jen animace, které propustí filtr. Zelené a červené se přeskočí.
- Animace, kterou nejde posoudit (chybí `scene.json` nebo model), zůstane šedá a souhrn ji vypíše.
- Když pro schválenou animaci nejde vytvořit prompta (třeba chybí `weather_time`), schválí se bez ní jako u S.

## Rizika

- **Fronta se zpracovává souběžně.** Když je prompta už zpracovaná nebo ji agent právě dělá, D ji nezastaví a fotka
  může vzniknout. `master_prompt.md` navíc počítá s tím, že soubor stejného jména v `processed` ještě není, takže
  znovu schválenou a už jednou zpracovanou promptu může přeskočit.
- **Obdélník je o pár pixelů menší než letadlo**, protože vede kolem klíčových bodů (na snímku v 5:01 z něj vyčnívá
  motor). Letadlo těsně u okraje tak může projít, i když je kousek uříznutý.
- **Hodně prompt najednou.** Jeden běh by teď do fronty přidal asi 613 souborů k dnešním 1 768.

## Rozhodnuto

1. **Animace bez letadla v obrázku** (teď 4) se označí ke smazání a souhrn je vypíše (2026-12-26).
2. **Červené značky** se ukládají do `ai-mod-config.json` každé animace jako `marked_for_deletion` a
   `marked_changed_at` (2026-12-26). Reload ani zavření aplikace je neruší. Delete Selected je vypnuté, dokud se po
   otevření složky nepřečtou značky všech stránek.
3. **Letadlo, které sahá až za kameru,** neprojde: jeho obdélník je ve skutečnosti větší, než jde spočítat.

## Zkouška hotového

Na kopii 57 neschválených animací s vlastní frontou: 40 schváleno a stejně tolik prompt ve frontě, 17 označeno ke
smazání, z toho 2 bez letadla. Trvalo to 1,1 s. Originály ani ostrá fronta se nezměnily.
