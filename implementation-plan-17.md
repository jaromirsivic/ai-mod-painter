# Implementační plán 17: přiblížení na letadlo klávesami F1 až F6

Zdroj: nahrávka Watch Me `20261224-011319` z 2026-12-24 (celá, 3:41).
Stav: **návrh 1, schválený a implementovaný 2026-12-24**.

Výsledek na pěti skutečných animacích (Cessna, A380 přes okraj, dvě letadla, tři letadla, letadlo
těsně u kamery): kolem obdélníku zůstalo na každé straně aspoň 10 % místa, jen u posledního je
obdélník podle plánu oříznutý. Vyhledání letadel trvá asi 1 ms na snímek. Zobrazení si pamatuje
přesný střed, protože zaokrouhlení na celé body by se při dlouhém přibližování sčítalo.
Všechny tři otevřené otázky platí podle návrhu.

## Cíl

Nad obrázek přibude šest tlačítek **F1** až **F6** se stejnými klávesami. Stisknuté tlačítko
přiblíží obraz na dané letadlo tak, že kolem jeho obdélníku zůstane na každé straně aspoň 10 %
volného místa. Zůstane zamáčknuté, takže se na letadlo přiblíží i každý další obrázek. Aby to
šlo i u letadel přesahujících obraz, půjde nově přibližovat a posouvat i do šedé plochy kolem.

## Umístění

Podle obdélníků v nahrávce (0:15 až 0:28) do volného místa mezi ovládáním ostření a výběrem
promptu, ve dvou řadách:

```
[ ] ──●── 100 m         [F1] [F2] [F3]        [convert_summer ▾] [Add] [◨]
    ──●── 80 – 125 m    [F4] [F5] [F6]
```

## Chování

**Číslování.** Letadlo 1 je **nejblíž kameře**, stejně jako barva 0 v masce. Počítají se jen
letadla, jejichž obdélník zasahuje do obrazu. Tlačítka bez letadla jsou neaktivní.

**Přiblížení.** Obdélník je ten, který kreslí Show rectangle, ale nemusí být zapnutý. Vystředí se
a zvětší tak, aby se vešel do prostředních 80 % šířky i výšky plochy pro obraz.

**Zamáčknutí.** Zamáčknuté je nejvýš jedno tlačítko.

| Akce | Výsledek |
|---|---|
| Stisk jiného tlačítka | Přepne na jiné letadlo |
| Stisk zamáčknutého | Uvolní ho a ukáže celý obrázek |
| Další animace, snímek nebo přehrávání | Přiblíží se na letadlo stejného čísla |
| Nový obrázek takové letadlo nemá | Ukáže se celý, volba se pamatuje pro další obrázky |
| Kolečko nebo tažení myší | Platí do dalšího obrázku, tlačítko zůstane zamáčknuté |
| Změna velikosti okna | Přiblížení se přepočítá, pokud ho mezitím nezměnila myš |

Po spuštění aplikace není zamáčknuté nic, stejně jako u Photo nebo Mask.

**Šedá plocha.** Kolečko přibližuje vždy k místu pod kurzorem, i když je mimo obrázek. Obrázek
půjde posunout i mimo střed, klávesa **F** ho vrátí celý doprostřed. Posuvníky na okraji zmizí,
protože by s volným posunem neukazovaly nic užitečného a měnily by velikost plochy.

## Co ukázala skutečná data

Náhodný vzorek ze složky `render_new`:

| Co | Výsledek |
|---|---|
| Snímky s 1 / 2 / 3 letadly | 5 315 / 91 / 1 z 5 407, víc než 3 nikde |
| Letadla v obraze podle obdélníku a podle souborů `aircraft-NN` | shoda ve všech 5 407 |
| Obdélník přesahuje obraz | 1 007 z 8 822 letadel (11 %) |
| Přesahuje o víc než dvojnásobek obrazu | 107 z 8 822 (1,2 %) |

Poslední řádek jsou letadla těsně u kamery. Některé jejich body vyjdou stovky i tisíce šířek
obrazu daleko a po přiblížení na celý obdélník by z obrázku zbyla tečka. Obdélník se proto pro
přiblížení **ořízne na dvojnásobek obrazu na každou stranu**.

Prototyp posunu do šedé plochy, 8 kroků kolečka s kurzorem vedle obrázku:

| | Dnes | Prototyp |
|---|---|---|
| Posun bodu pod kurzorem | 478 px | 2 px |
| Okraje u obdélníku přesahujícího obraz | jedna strana mimo plochu | 10 % a víc na všech stranách |

## Kolize s F5

**F5 je dnes Reload.** Navrhuji přesunout Reload na **Ctrl+R** a F5 dát letadlu 5. Tlačítko
Reload v levém panelu zůstane beze změny.

## Kroky

### 1. Obdélníky letadel podle vzdálenosti (`core/keypoints.py`)

- Nová funkce vrátí obdélníky letadel zasahujících do obrazu, od nejbližšího. Použije stávající
  `project` a `aircraft_distances`, nečte `mesh-simple.json`.

**Ověření:** testy na pořadí, letadlo mimo obraz, za kamerou a bez dat modelu.

### 2. Volný posun a přiblížení na obdélník (`ui/image_view.py`)

- Plocha pro posun se rozšíří kolem obrázku a posuvníky se vypnou.
- `fit()` se bude řídit obrázkem, ne celou plochou. Nová `fit_rect(rect, margin)`.
- Přepočet při změně velikosti, dokud přiblížení nezmění myš.

**Ověření:** testy, že bod v šedé ploše zůstane pod kurzorem, okraje jsou aspoň 10 %, i když
obdélník přesahuje obraz, a F ukáže celý obrázek uprostřed.

### 3. Tlačítka (`ui/master_bar.py`)

- Šest zamačkávacích tlačítek ve dvou řadách, nejvýš jedno zamáčknuté, a signál se zvoleným
  číslem. Popisek „Zoom to aircraft 1, the nearest one (F1)“.

**Ověření:** testy rozmístění, přepínání, uvolnění a neaktivních tlačítek.

### 4. Propojení a klávesy (`ui/main_window.py`)

- Po zobrazení nového obrázku se zjistí jeho letadla, nastaví tlačítka a obraz přiblíží. Pouhá
  změna vrstev, masky nebo ostření přiblížení nemění.
- Klávesy F1 až F6 fungují v celém okně, i s kurzorem v textovém poli. Reload na Ctrl+R.
- Bez složky s modely nebo bez `scene.json` jsou tlačítka neaktivní.
- Rozhoduje vždy zobrazený snímek, ne posuvník klíčových bodů.

**Ověření:** testy kláves i kliknutí, přechodu mezi animacemi, chybějícího letadla a návratu k
němu, ručního zoomu a Ctrl+R.

### 5. Dokumentace a závěrečná kontrola

- `README.md`: lišta nad obrázkem, zoom, tabulka zkratek, zmínky o F5, seznam plánů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` ve dvou souběžných částech.
- Skutečná aplikace na vašich datech: malá Cessna (`2026-12-06-07-54-34-EGLL-approach`), A380
  přes okraj (`2026-12-06-07-55-26-EGLL-approach`), snímek se dvěma a se třemi letadly a jedno
  letadlo těsně u kamery. Změří se okraje a uloží snímky obrazovky.

## Rizika

- **Volnější posun:** obrázek menší než plocha se už nebude sám držet uprostřed. Vrátí ho F.
- **Podvozek a vrtule** nejsou klíčové body, takže můžou obdélník mírně přesahovat, jako u
  Cessny v nahrávce. Vejdou se do desetiprocentního okraje, pokud je přesah malý.
- **Šířka okna:** tlačítka přidají liště asi 120 px. Na vašem monitoru je tam místa dost, úzké
  okno bude mít o to větší nejmenší šířku.
- **Přehrávání** se zamáčknutým tlačítkem přepočítá zoom u každého snímku a obraz může poskakovat.

## Předpoklady

- „Přizumuje letadlo číslo 1“ beru jako nejbližší letadlo, protože tak už čísluje maska.
- 10 % se počítá zvlášť ze šířky a zvlášť z výšky plochy pro obraz.
- „Další tlačítka budou disablovaná“ (3:23 až 3:33) platí pro všechna čísla bez letadla.

## Otázky (rozhodnuto podle návrhu)

1. **Kam přesunout Reload z F5?** Navrhuji Ctrl+R.
2. **Co ukázat po uvolnění tlačítka?** Navrhuji celý obrázek. Druhá možnost je nechat přiblížení,
   jaké je.
3. **Stačí u letadel těsně u kamery oříznutý obdélník?** Navrhuji ano. Týká se asi 1 % letadel,
   která se pak neukážou celá.
