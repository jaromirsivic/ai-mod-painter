# Implementační plán 28: Klávesy K a R, vlastní body na 3D modelu

Zdroj: nahrávka Watch Me `20261228-041134` (5:11, celá) z 2026-12-28.
Stav: **schválený a hotový 2026-12-28**.

## Cíl

1. Klávesa **K** přepíná Show Keypoints, klávesa **R** přepíná Show rectangle. Obě jsou napsané na tlačítkách.
2. Nové tlačítko **+** mezi **↺** a **…** otevře velké okno s 3D modelem letadla.
3. V tom okně půjde na letadlo nebo do prostoru přidat až 99 vlastních bodů a sfér `Custom 01` až `Custom 99`.
4. Vlastní body se pak v obrázcích kreslí jako ostatní klíčové body. Jsou jen v paměti: po zavření aplikace zmizí.

## Klávesa R

**R** dnes vrací ruční změny bodů ve snímku a stejně se jmenuje i tlačítko vedle Show Keypoints. Nově:

- **R** přepíná Show rectangle.
- Vrácení ručních změn dostane **Shift+R** a jeho tlačítko místo „R“ ukáže **↺**. Dál se nejdřív zeptá.

## Jak to bude vypadat

```text
[ Show rectangle (R)              ] [ Filter ]
[ Show Keypoints (K)      ] [ ↺ ] [ + ] [ … ]
```

```text
+- Custom keypoints ----------------------------------------------+
|                                     | [airbus a380          v]  |
|                                     | [Add point on plane | v]  |
|                                     | (o) Point   ( ) Sphere    |
|                                     | +-----------------------+ |
|          3D model letadla           | | •  Custom 01          | |
|     tažení myší otáčí, kolečko      | | ◯  Custom 02          | |
|             přibližuje              | | •  Custom 03          | |
|                                     | |          ...          | |
|                                     | +-----------------------+ |
|                                     | [Delete]          3 / 99  |
|                                     | Type    Sphere            |
|                                     | X [ 30.99 ] m             |
|                                     | Y [-25.70 ] m             |
|                                     | Z [  4.28 ] m             |
|                                     | Radius [ 1.00 ] m         |
+-----------------------------------------------------------------+
```

- **Okno** je modální, zabere většinu hlavního okna a jde roztáhnout i zmenšit. Panel vpravo má stálou šířku.
- **Výběr modelu** nabídne modely, které mají low poly model v JSON. Otevře se na hlavním letadle zobrazeného snímku,
  když je známé.
- **Otáčení:** tažení levým tlačítkem. Klik bez tažení neotáčí, takže se přidávání a otáčení nepoperou.
- **Add point on plane** (výchozí): tlačítko zůstane stisknuté a každý klik na letadlo přidá bod přesně na povrch.
  Vypne ho další stisk nebo Esc. Klik mimo letadlo nic nepřidá.
- **Add point to space** (v nabídce šipky): menší okno s X, Y, Z, u sféry i Radius, a s tlačítkem OK.
- **Point / Sphere** určuje, co se přidá. Nová sféra má poloměr 1 m a střed v místě kliknutí.
- **Seznam** zabírá zbytek výšky. Vybraný bod je v modelu zvýrazněný a dole jdou měnit X, Y, Z a u sféry Radius.
  **Type** je jen ke čtení, protože jsi přepínání typu v 3:20 vzal zpět.
- Každá změna platí hned. Zavření okna body nechá, zavření aplikace je zahodí.

## Co jsem ověřil

- **Low poly model z JSON** je `mesh-simple.json` ve složce každého modelu. Má ho 25 modelů, 9 až 60 tisíc trojúhelníků.
  Aplikace ho už čte kvůli zakrytým bodům.
- **Kreslení přes OpenGL** funguje bez nové závislosti, Qt ho má v sobě. Zkouška na tvém počítači v 1190 × 820:

| Model | Trojúhelníků | Načtení | Jeden obrázek | Nalezení místa pod myší |
|---|---|---|---|---|
| airbus a380 | 59 774 | 81 ms | 0,1 ms | 10 ms |
| cessna 182 | 9 816 | 14 ms | 0,1 ms | 1,5 ms |

- Kreslení A380 bez OpenGL trvalo 211 ms na obrázek. Na plynulé otáčení je to moc.
- **Ohyb křídla:** konec křídla A380 se při největším ohybu zvedne o 5 m. Vlastní bod na křídle se proto musí hýbat
  s ním. Zkusil jsem posouvat bod podle nejbližšího trojúhelníku a porovnal to s 224 pohyblivými klíčovými body 14 modelů:
  212 vyšlo do 5 cm, 221 do 30 cm, nejhorší 41 cm (ATR 72).

## Kroky

### 1. Klávesy K a R

- **Kde:** `ui/main_window.py` (`_key_action`), `ui/animation_panel.py`.
- **Co:** K a R udělají totéž co klik na tlačítko. Držení klávesy nepřepíná dokola, v textovém poli se píše písmeno
  a v Cycle, kdy tlačítka na klik nereagují, neudělají nic. Shift+R vrátí ruční změny.
- Hláška o chybějící složce modelů si dnes bere titulek z textu tlačítka. Zůstane bez „(K)“ a „(R)“.
- **Ověření:** testy obou kláves včetně držení, textového pole, Cycle a chybějící složky; úprava testů, které dnes
  používají R pro vrácení změn.

### 2. Data vlastních bodů

- **Kde:** nový `core/custom_keypoints.py`, bez Qt a bez souborů.
- **Co:** pro každý model až 99 bodů v paměti: jméno, X, Y, Z, poloměr a jestli je bod na letadle, nebo v prostoru.
- Souřadnice jsou v metrech jako u ostatních bodů, pro neohnuté křídlo: X od přídě k ocasu, Y doprava, Z nahoru.
- Nový bod dostane číslo o jedna vyšší než nejvyšší použité. Mezery po smazaných se zaplní, až když dojde 99.
- Body přežijí Reload i jinou složku s animacemi. Jiná složka modelů je zahodí, protože patří k jejím modelům.
- **Ověření:** testy číslování, limitu 99 pro každý model zvlášť a mazání.

### 3. Vlastní body v obrázku

- **Kde:** `core/keypoints.py` (`KeypointLibrary`, `project`, `project_polygons`, `project_tic_tacs`).
- **Co:** vlastní body se přidají k bodům modelu. Fungují pak samy v okně **…** (zaškrtnutí, polygony, tic tacy),
  v barvách viditelnosti a v popiscích.
- **Myší v obrázku se posunout nedají.** Ruční posun se ukládá do `keypoints2d-manual.json`, takže by po novém spuštění
  posunul jiný bod se stejným jménem. Poloha se mění v okně **+**.
- Odškrtnutí vlastního bodu v okně **…** se také neuloží. Polygon nebo tic tac s vlastním bodem se uloží jako dnes, ale
  po novém spuštění se tento bod vynechá, dokud nevznikne jiný se stejným jménem.
- Bod přidaný **na letadlo** se posouvá s ohybem křídla. Bod přidaný **do prostoru** zůstane přesně tam, kde jsi řekl.
- **Nepočítají se** do Show rectangle, filtru, Auto Approve, masky, vzdáleností ani F1 až F6. Jinak by jeden bod
  v prostoru zvětšil obdélník a změnil, co Auto Approve schválí.
- **Ověření:** testy bodu na ohnutém křídle, bodu v prostoru, toho, že se nic neuloží, a shodných obdélníků a výsledků
  Auto Approve s vlastními body i bez nich.

### 4. 3D pohled

- **Kde:** nový `core/orbit.py` (otáčení, přiblížení, paprsek pod myší, numpy, bez Qt), `core/surface.py` (průsečík
  s modelem a nejbližší trojúhelník) a nový
  `ui/model_view.py` (`QOpenGLWidget`).
- **Co:** stínovaný model, vlastní body a sféry v barvách z obrázku, vybraný zvýrazněný. Kolečko přibližuje.
- Když OpenGL na počítači nejde spustit, okno to napíše. Body do prostoru a úpravy čísel půjdou dál.
- **Ověření:** testy výpočtů v `core/orbit.py`: klik na známé místo vrátí jeho souřadnice, i po otočení, a z více průsečíků
  vybere nejbližší. Samotné kreslení ověřím ručně, protože v testovacím prostředí OpenGL nefunguje (vyzkoušeno).

### 5. Okno Custom keypoints

- **Kde:** nový `ui/custom_keypoints_dialog.py`, tlačítko v `ui/animation_panel.py`, otevření v `ui/main_window.py`.
- **Co:** okno popsané výše a malé okno pro bod do prostoru. Bez složky modelů **+** řekne, že se má nejdřív vybrat.
- Po změně se překreslí obrázek. Je-li otevřené okno **…**, dostane nový seznam jmen.
- Při 99 bodech přidávání zešedne.
- **Ověření:** testy pořadí tlačítek, přidání na letadlo a do prostoru, bodu a sféry, úpravy čísel, mazání, přepnutí
  modelu a limitu 99.

### 6. Dokumentace a kontroly

- `README.md`: kapitola Keypoints, tabulka kláves a panel vlevo.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Ruční zkouška v aplikaci: bod na konci křídla A380, sféra na motoru a bod v prostoru, pak kontrola
  ve snímcích s různým ohybem.

## Rizika

- **Ztráta práce.** Pád nebo zavření aplikace smaže všechny vlastní body bez varování. To plyne z rozhodnutí 3.
- **Hodně bodů na velkém modelu.** Nalezení nejbližšího trojúhelníku trvá asi 13 ms na bod, u 99 bodů na A380 tedy přes
  sekundu. Spočítá se jen jednou a zapamatuje.

## Předpoklady

- „Čistovat“ v přepisu je „číslovat“, „plane“ je letadlo. Texty v aplikaci zůstanou anglicky.
- Z obou názvů, které v nahrávce zazněly, beru pozdější: **Add point on plane**.
- Tlačítko **Delete** jsi neřekl, ale bez něj by se špatně přidaný bod nedal odstranit.
- Model se v okně ukazuje s neohnutým křídlem a kreslí se v něm jen vlastní body.
- Nový bod je hned zaškrtnutý, takže se kreslí, jakmile je zapnuté Show Keypoints.

## Rozhodnuto

Odpovědi z 2026-12-28:

1. **Klávesa R** přejde na Show rectangle. Vrácení ručních změn má Shift+R a tlačítko ↺.
2. **99 bodů** platí pro každý model zvlášť. `Custom 01` může být na A380 něco jiného než na Cessně, ale zaškrtnutí a
   polygony v okně **…** platí podle jména pro všechna letadla.
3. **Nic se neukládá**, vlastní body jsou zatím jen v paměti.
4. **Show rectangle a Auto Approve** vlastní body ignorují.

## Zkouška hotového

Na kopiích dvou animací s A380 (ohyb 3,4° a 0°), se skutečnými modely, OpenGL a dočasným nastavením:

- Bod na konci křídla, bod na přídi, sféra na motoru a bod v prostoru se přidaly a v obou obrázcích leží na svých místech.
- Obdélník se bodem v prostoru nezvětšil. V nastavení ani ve složce modelu po nich nic nezůstalo.
- Okno se s A380 otevře asi za půl sekundy, jeden obrázek při otáčení trvá asi 3 ms.
- Zkouška našla chybu, kterou testy ještě nehlídaly: nová sféra měla poloměr 0,01 m místo 1 m. Je opravená a má test.
- Navíc proti plánu: prostřední tlačítko myši model posouvá.
