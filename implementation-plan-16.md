# Implementační plán 16: výběr zobrazených klíčových bodů

Zdroj: nahrávka Watch Me `20261224-004014` z 2026-12-24 (celá, 1:22).
Stav: **návrh 1, schválený a implementovaný 2026-12-24**.

Výsledek na skutečných datech (A320 a A380): odškrtnuté body zmizely, obdélník zůstal stejný a
výběr přežil ukončení a nové spuštění aplikace. První otevření okna trvalo 0,2 s, další 15 ms.
Obě otevřené otázky platí podle návrhu: výběr se projeví hned a obdélník se jím neřídí.

## Cíl

Vedle tlačítka **Show Keypoints** přibude tlačítko **…**. Otevře modální okno se seznamem
všech klíčových bodů a zaškrtávacím políčkem u každého. Show Keypoints pak kreslí jen
zaškrtnuté body. Na začátku jsou zaškrtnuté všechny a výběr přežije zavření aplikace.

## Umístění

Podle obdélníků v nahrávce (0:17 a 0:21). Show Keypoints se zúží, Show rectangle nad ním
zůstane přes celou šířku:

```
[          Show rectangle          ]
[     Show Keypoints     ] [   …   ]
```

Tlačítko **…** bude široké asi 50 px jako v nákresu, Show Keypoints zabere zbytek řádku.

Okno (0:29 až 0:44) se otevře uprostřed okna aplikace, velké zhruba 620 × 570 px:

```
Keypoints
┌──────────────────────────────┐
│ [x] COCKPITLEFT_0            │
│ [x] COCKPITLEFT_1            │
│ [ ] CABIN_0                  │
│ …                            │  (posuvník)
└──────────────────────────────┘
[All] [None]             [Close]
```

## Co ukázala skutečná data

Prošel jsem `keypoints-simple.json` všech 18 modelů, které ho v `D:\git\airplane-models\model3d` mají.

| Co | Výsledek |
|---|---|
| Názvy bodů | `NOSETIP`, `WINGLEFT_0`, `MOTOR_0`…, ne „Keypoint 0“ |
| Bodů na model | 56, 58 nebo 60 |
| Různých názvů celkem | 60, z toho 4 koule `MOTORSPHERE_0` až `_3` |
| Názvy se mění podle ohybu křídla | ne |
| Přečtení všech souborů (8 MB) | 0,1 s |
| Modely, kde víc názvů leží na stejném místě | 16 z 18 |

Poslední řádek má viditelný důsledek. Dvoumotorové letadlo má `MOTOR_0` a `MOTOR_1` ve
stejném bodě, jednomotorové tam má všechny čtyři. Bod proto zmizí, až když jsou odškrtnuté
**všechny** názvy, které na něm leží.

## Chování

- Seznam obsahuje **skutečné názvy** bodů ze všech modelů ve složce s modely, každý jednou.
- Výběr je **společný pro všechna letadla a animace**.
- Zaškrtnutí se projeví a uloží **hned**. Když je Show Keypoints zapnuté, obraz za oknem se
  rovnou překreslí. Okno zavře Close nebo Esc.
- Tlačítko **…** samo Show Keypoints nezapíná.
- **Show rectangle a Mask se nemění**: obdélník i střed letadla se dál počítají ze všech bodů.
- Bez složky s modely se zobrazí stejná výzva jako u Show Keypoints. Když ve složce žádné body
  nejsou, okno se neotevře a zpráva řekne proč.
- Když není zaškrtnutý žádný bod, nic se nekreslí a stavový řádek to napíše.

## Kroky

### 1. Názvy bodů a filtr (`core/keypoints.py`)

- `KeypointLibrary.names()`: názvy ze všech modelů bez opakování. Pořadí určí model s nejvíce
  body, chybějící názvy z ostatních se přidají na konec. Vadný soubor jednoho modelu se
  přeskočí.
- `project(..., skip=frozenset())`: body a koule s názvem ve `skip` se nevrátí. Obdélník se dál
  počítá ze všech bodů. Přeskočený název nesmí skrýt jiný zaškrtnutý na stejném místě.

**Ověření:** testy v `test_keypoints.py`: sjednocení a pořadí názvů, vadný model, vynechaný bod
a koule, stejný obdélník s filtrem i bez něj, dvě jména jedné koule.

### 2. Okno (`ui/keypoints_dialog.py`, nový soubor)

- Modální `QDialog` s posuvným seznamem políček pod sebou a tlačítky All, None a Close.
- Dostane názvy a odškrtnuté body, při každé změně pošle signál s novou množinou odškrtnutých.
  All a None pošlou jediný signál.

**Ověření:** nový `test_keypoints_dialog.py`: výchozí stav, odškrtnutí, All, None, zavření Esc.

### 3. Tlačítko (`ui/animation_panel.py`)

- Show Keypoints a nové **…** v jednom řádku, nový signál `select_keypoints_clicked`,
  popisek „Choose which keypoints are drawn“.

**Ověření:** test, že obě tlačítka leží na jednom řádku, **…** vpravo a Show Keypoints je širší.

### 4. Propojení a uložení (`ui/main_window.py`)

- Otevření okna, překreslení při změně a předání výběru do `project`.
- Nový klíč nastavení `unticked_keypoints`. Ukládají se **odškrtnuté** názvy, takže nový bod
  v modelech bude sám od sebe vidět. Uloží se jako text JSON, protože `QSettings` nevrací
  spolehlivě prázdný a jednoprvkový seznam. Nečitelná hodnota znamená vše zaškrtnuté.
- Ukládá se při změně, ne až při zavření, takže výběr přežije i pád aplikace.

**Ověření:** testy v `test_main_window.py`: odškrtnutý bod se nekreslí, obdélník zůstane stejný,
nové okno se stejným nastavením si výběr pamatuje (nic, jeden i všechny odškrtnuté), výzva bez
složky s modely, zpráva při prázdném výběru.

### 5. Dokumentace a závěrečná kontrola

- `README.md`: popis levého panelu, část Keypoints, seznam plánů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Skutečná aplikace na vašich datech: odškrtnout `CABIN_*`, zavřít, znovu otevřít a zkontrolovat
  snímkem obrazovky dvoumotorové letadlo a A380. Použije se oddělené nastavení, vaše se nezmění.

## Rizika

- **Body na stejném místě** (viz výše): odškrtnutí samotného `MOTOR_0` u dvoumotorového letadla
  nic viditelně nezmění.
- **Zakrytý obraz:** okno leží uprostřed, takže může letadlo zakrývat. Dá se odsunout.
- **Přejmenování bodů v modelech:** přejmenovaný bod bude znovu zaškrtnutý.

## Předpoklady

- „Show Keeper Points“ v přepisu je Show Keypoints. „Keypoint 0, Keypoint 1“ beru jako příklad,
  ne jako požadované popisky.
- „Uprostřed obrazovky“ je střed okna aplikace. U maximalizovaného okna je to prakticky totéž.
- Ukládá se výběr bodů. Show Keypoints samo zůstává po spuštění vypnuté jako dosud.
- Tlačítka **All** a **None** v nahrávce nejsou. Přidávám je kvůli 60 políčkům.

## Otázky (rozhodnuto podle návrhu)

1. **Má se výběr projevit hned, nebo až po potvrzení OK?** Navrhuji hned, s jediným tlačítkem
   Close. S OK a Cancel by šlo změny zahodit, ale výsledek by byl vidět až po zavření okna.
2. **Má se Show rectangle řídit jen zaškrtnutými body?** Navrhuji ne: obdélník má ukazovat celé
   letadlo.
