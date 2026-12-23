# Implementační plán 14: simulace zaostření fotoaparátu

Zdroj: nahrávka Watch Me `20261223-221559` z 2026-12-23 (celá, 2:12).
Stav: **návrh 1, schválený a implementovaný 2026-12-23** (všechny tři otázky: ano).

Výsledek na snímku z nahrávky: náhled 0,07 až 0,1 s, tedy asi 11 náhledů za sekundu při tažení,
plná kvalita 0,27 až 0,4 s. Odchylky od plánu: rozsah má jemnější krok u malých hodnot, aby
výchozích 1,25 nebylo hned u levého kraje; po přepnutí snímku se nejdřív ukáže náhled a hned
po něm plná kvalita.

## Cíl

Na horní lištu přibude zaškrtávací políčko a dva posuvníky. Když je políčko zaškrtnuté,
obrázek vypadá, jako by ho fotoaparát zaostřil jen na určitou vzdálenost: tato oblast je
ostrá a vše před ní a za ní se plynule rozostřuje.

- **Horní posuvník:** vzdálenost, na kterou je zaostřeno, od 1 m do nekonečna, logaritmicky.
- **Dolní posuvník:** jak velká oblast kolem této vzdálenosti je ostrá.
- Vzdálenost každého bodu se bere z `render.z.png`. Bez něj jsou ovladače neaktivní.

Soubory na disku se nemění, jde jen o zobrazení.

## Umístění

Volné místo mezi popiskem snímku a výběrem promptu, jak je zakresleno v nahrávce:

```
◧ ▶ ──●───────── frame20 (1 / 1)               ☐ ─────●───── 133 m         [convert_summer ▾] [Add] ◨
    ─────●────── keypoints: frame20 (21 / 40)    ──●──────── 106 – 166 m
```

Políčko je jen jedno, **vlevo** od horního posuvníku. Pravé jste v nahrávce škrtli (1:05 až 1:16).

## Jak se bude ostřit

1. **Ostrá oblast.** Pro vzdálenost zaostření `S` a rozsah `q` je ostré vše od `S / q` do
   `S × q`. Pro 133 m a `q` = 1,25 je to 106 až 166 m. Oblast tak roste se vzdáleností,
   stejně jako u skutečného objektivu.
2. **Síla rozostření.** Uvnitř oblasti je nulová. Za ní roste jako `1 − (S × q) / d`, před ní
   jako `(S / q) / d − 1`, kde `d` je vzdálenost bodu. To je tvar, který má i skutečný objektiv.
   Nejvyšší poloměr je 0,84 % šířky obrázku (14 px při šířce 1672).
3. **Rozostření kruhem** v lineárním světle, aby se světla letadla a dráhy rozpila do
   světlých kotoučků, a ne do šedi. Spočítá se několik stupňů a pro každý bod se mezi nimi
   plynule přechází. Velké poloměry se počítají ve zmenšeném obrázku.
4. **Hrany.** Ostré letadlo se nerozpije do rozmazaného pozadí. Naopak rozmazané popředí
   přes ostrou oblast přesahuje, jako na fotografii.

Skutečný objektiv by na stovky metrů měl ostré skoro všechno. Síla je proto záměrně
zesílená, jinak by posuvníky nebylo na obrázku poznat.

## Co ukázala zkouška

Prototyp mimo repozitář, snímek z nahrávky (1672 × 941, letadlo ve vzdálenosti 133 m), tento
počítač. Vyzkoušel jsem zaostření na letadlo, na popředí a na 2,5 km.

| Varianta | Čas na snímek |
|---|---|
| OpenCV, plná velikost | 0,30 až 0,45 s |
| OpenCV, poloviční velikost (náhled) | 0,05 až 0,08 s |
| Jen NumPy, první neoptimalizovaná verze, plná / poloviční velikost | 7,7 s / 1,2 s |

- Při zaostření na letadlo jsou jeho hrany čisté, bez závoje kolem trupu a křídel.
- Ze 150 náhodných animací měla každá právě jeden snímek s `render.z.png`. Ve 140 z nich měly
  Z-mapa, render i fotka stejnou velikost, ve zbylých 10 se Z-mapa musí přepočítat.
- Vzdálenosti (bez oblohy): medián 1,8 km, 5 % bodů do 61 m, 10 % nad 10 km. Obloha má
  v Z-mapě nekonečno.

## Kroky

### 0. Příprava

- V pracovní kopii je necommitnutý plán 13, který mění i `master_bar.py` a `main_window.py`.
  Nejdřív ho commitnout, aby se obě změny nesmíchaly.
- `pyproject.toml`, `uv.lock`: přidat `numpy` a `opencv-python-headless`.
- **Ověření:** `uv sync`, start aplikace a všechny dnešní testy projdou.

### 1. `core/depth.py`: celá Z-mapa najednou

- Nová funkce vrátí vzdálenosti všech bodů v metrech jako pole; průhledný bod je nekonečno.
- **Ověření** v `tests/test_depth.py`: stejné hodnoty jako `distance_cm` včetně nekonečna
  a `FF FF FF`.

### 2. Nový modul `core/focus.py`: výpočet

- Bez jmen souborů a bez widgetů:
  - převod polohy posuvníku na vzdálenost (1 m až 10 km logaritmicky, poslední poloha je ∞)
    a na rozsah `q` (1,05 až 20, také logaritmicky);
  - `refocus(image, depth, focus, spread) -> QImage` podle postupu výše, včetně průhlednosti.
- Z-mapa jiné velikosti se přizpůsobí obrázku bez míchání sousedních hodnot.
- **Ověření** v `tests/test_focus.py`: krajní polohy posuvníků; ostrá oblast zůstane beze
  změny; bližší i vzdálenější body se rozostří a s odstupem stále víc; ostrý objekt nepronikne
  do pozadí; obloha; zaostření na ∞; jiná velikost Z-mapy; průhledné body.

### 3. `ui/master_bar.py`: ovladače

- Políčko, dva posuvníky a popisky s hodnotami (`133 m`, `106 – 166 m`, `∞`), tooltipy a signály.
- Ovladače jsou **vždy vidět**. Políčko je aktivní, jen když má snímek `render.z.png`,
  posuvníky navíc jen při zaškrtnutém políčku. Lišta tak při přepínání snímků neposkakuje.
- Políčko nesmí převzít mezerník, který spouští přehrávání.
- **Ověření** v `tests/test_main_window.py`: umístění, stavy aktivní a neaktivní, popisky,
  mezerník; ruční kontrola úzkého okna s oběma panely.

### 4. `ui/main_window.py`: zapojení

- Rozostří se **výsledný obrázek složený z viditelných vrstev**. Klíčové body a obdélníky se
  kreslí až nad ním, takže zůstanou ostré.
- Výpočet běží na pozadí. Při tažení se ukazuje náhled v poloviční velikosti, po puštění
  posuvníku se dopočítá plná. Platí jen poslední požadavek; starší výsledek se zahodí, i když
  se mezitím změní snímek, animace nebo vrstvy.
- Při zapnutém ostření se na Z-mapu čeká a načítá se dopředu i pro sousední snímky. Když ji
  nejde přečíst, zobrazí se obrázek bez ostření a důvod ve stavovém řádku.
- Přehrávání počká na dopočítání snímku a žádný nevynechá, takže může být pomalejší než 10 fps.
- Stavový řádek ukazuje barvu bodu tak, jak je na obrazovce; vzdálenost se nemění.
- Po startu je políčko vypnuté, zaostřeno je na 100 m a `q` = 1,25. Do ukončení aplikace
  zůstávají hodnoty stejné i při přechodu na jinou animaci.
- **Ověření** v `tests/test_main_window.py`: zapnutí a vypnutí vrátí přesně původní obrázek;
  změna posuvníku; snímek bez Z-mapy; rychlé přepnutí snímku během výpočtu; vadná Z-mapa;
  přehrávání.

### 5. Dokumentace

- `README.md`: ovladače, význam rozsahu, nové závislosti a odkaz na tento plán.
- `CLAUDE.md` se nemění: jméno `render.z.png` zůstává jen v `core/layer_presets.py`.

### 6. Závěrečná kontrola

- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- V aplikaci na snímku z nahrávky: letadlo, popředí a terminál, plynulost tažení. Navíc
  několik dalších animací, i s Z-mapou jiné velikosti a s letadlem před oblohou.
- Commit až po vašem schválení.

## Rizika

- **Fotka se nemusí přesně krýt se Z-mapou.** `render-photo.png` vzniká z renderu pomocí AI.
  Kde se obrysy liší, může být kolem objektu tenký ostrý nebo rozmazaný lem.
- **Průhledné a rozmazané věci** (vrtule, kužel světla) mají v Z-mapě vzdálenost toho, co je
  za nimi, a rozostří se podle toho.
- **Velikost instalace** vzroste asi o 140 MB (OpenCV 117 MB, NumPy 21 MB).
- **Rychlost** je změřená na počítači s 32 vlákny. Na slabším bude nižší.
- **Úzké okno:** na liště přibude další obsah, posuvníky se proto budou zmenšovat.

## Předpoklady

1. „Zobrazí nebo enablují“ čtu jako: vždy viditelné, bez Z-mapy neaktivní.
2. Používá se jen `render.z.png`, ne Z-mapy jednotlivých letadel nebo scény.
3. Rozostřený obrázek se nikam neukládá.

## Otevřené otázky (zodpovězené: 3× ano)

1. **Smí přibýt OpenCV a NumPy?** Doporučuji ano. Bez OpenCV byl náhled v první verzi asi
   1,2 s, takže tažení by nebylo plynulé.
2. **Má rozsah růst se vzdáleností?** Doporučuji ano (`S / q` až `S × q`). Druhá možnost je
   pevný počet metrů, například ± 20 m; ten je ale u 1 m obrovský a u 5 km nepoznatelný.
3. **Stačí pevná síla rozostření?** Navrhuji 14 px při šířce 1672. V nahrávce jsou jen dva
   posuvníky, třetí pro sílu proto nepřidávám.
