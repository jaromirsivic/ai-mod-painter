# Implementační plán 29: Bend, dvě tlačítka a blikání vlastních bodů

Zdroj: zpráva v chatu z 2026-12-28, navazuje na plán 28.
Stav: **schválený a hotový 2026-12-28**.

## Cíl

Všechno se týká okna **Custom keypoints** (tlačítko **+**), poslední bod i obrázku:

1. Pod výběrem letadla bude posuvník **Bend**, který ohne 3D model od minima po maximum daného letadla.
2. Volba **Point / Sphere** se přesune nad přidávání.
3. Místo tlačítka se šipkou budou dvě tlačítka vedle sebe. Jejich názvy se řídí volbou Point / Sphere.
4. Po stisku prvního se nad modelem na 5 sekund ukáže výzva „Please click on the plane“.
5. Jeden stisk přidá jeden bod. Pro další se musí tlačítko stisknout znovu.
6. Po zavření okna budou vlastní body v obrázku blikat.

## Jak to bude vypadat

```text
|                                     | [airbus a380            v]     |
|      Please click on the plane      | Bend [-----o---------]  0.00°  |
|                                     | (o) Point   ( ) Sphere         |
|                                     | [Point on plane][Point to space]|
|          3D model letadla           | +----------------------------+ |
|                                     | | •  Custom 01               | |
```

Po volbě **Sphere** se tlačítka jmenují **Sphere on plane** a **Sphere to space**.

### Posuvník Bend

- Krok je 0,25° jako u klíčových bodů, vedle posuvníku je hodnota. Po otevření okna a po změně letadla začíná na 0°.
- U letadla, které se neohýbá, je zašedlý.
- Mění **jen 3D model v okně**. V obrázku se dál používá ohyb ze scény.
- Vlastní body na letadle se hýbou s modelem, body v prostoru zůstanou na místě.
- Kliknout jde i na ohnuté křídlo. Bod se přichytí k tomu místu na letadle, takže sedí při každém ohybu.

### Přidání na letadlo

- Výzva je tučná a žlutá s tmavým okrajem, nahoře uprostřed nad modelem. Zmizí po 5 sekundách, nebo dřív, když bod přidáš
  nebo přidávání zrušíš.
- Po přidání se tlačítko samo uvolní. Klik mimo letadlo nic nepřidá, tlačítko zůstane stisknuté a výzva se ukáže znovu.
- Zrušit jde dalším stiskem nebo Esc. Otáčení myší přidávání neruší.

### Blikání v obrázku

| Vlastní bod nebo sféra | Půl sekundy | Další půl sekundy |
|---|---|---|
| Bod je vidět | zelený | modrý |
| Bod zakrývá letadlo | oranžový | modrý |
| Bod je mimo obrázek | červený | modrý |
| Sféra | tyrkysová | modrá |

- První barvy jsou stejné jako u ostatních bodů a sfér. Sféry nemají zelenou, oranžovou ani červenou, protože u nich
  aplikace viditelnost nepočítá.
- Blikají všechny vlastní body a sféry, dokud jsou v paměti. Dokud je okno otevřené, neblikají.
- Body změněné ručně dál blikají fialově. Obojí bliká ve stejném rytmu.

## Co jsem ověřil

- **Rozsah ohybu** je v datech modelu. Všech 14 ohýbatelných letadel má −8° až 16°. Zbylých 11 (vrtulníky, Cessny, L 410,
  Eurostar, WT9) se neohýbá.
- **Skutečné scény** používají mnohem méně: ve vzorku asi 700 animací byl ohyb 0° až 4,5°.
- **Rychlost na A380:** nová poloha trojúhelníků trvá asi 2 ms a stínování 5 ms, posouvání tedy bude plynulé.
- Zjistit, které body letadlo zakrývá, trvá po změně ohybu asi 300 ms. Proto se to spočítá, až se posuvník zastaví.
- Dvě tlačítka s nejdelšími názvy se do panelu vejdou (asi 210 z 250 px).

## Kroky

### 1. Ohnutý model

- **Kde:** `core/keypoints.py` (`Mesh`, `KeypointLibrary`), `core/surface.py`.
- **Co:** rozsah ohybu modelu a jeho povrch při daném ohybu, počítaný přes numpy. Klik vrátí trojúhelník a místo v něm;
  z toho se spočítá poloha pro neohnuté křídlo, která se ukládá do paměti jako dnes.
- **Ověření:** testy rozsahu, modelu bez ohybu a kliku na ohnuté křídlo: bod leží pod myší při daném ohybu a po
  narovnání na stejném místě křídla.

### 2. Okno Custom keypoints

- **Kde:** `ui/custom_keypoints_dialog.py`, `ui/model_view.py`.
- **Co:** posuvník Bend, nové pořadí, dvě tlačítka s měnícími se názvy, uvolnění po přidání a výzva s časovačem 5 sekund.
- Při 99 bodech zešednou obě tlačítka. Bez OpenGL zešedne jen první.
- **Ověření:** testy pořadí prvků, názvů, jednoho bodu na jeden stisk, kliku mimo letadlo, Esc, zmizení výzvy a zašedlého
  posuvníku. Zkouška se skutečným OpenGL, protože v testech nefunguje.

### 3. Blikání

- **Kde:** `core/keypoints.py` (bod a sféra ponesou, že jsou vlastní), `ui/image_view.py`, `ui/main_window.py`.
- **Co:** barvy podle tabulky a společný časovač s ručně změněnými body. Při otevřeném okně je blikání vypnuté.
- **Ověření:** testy všech tří barev bodu, obrysu sféry, modré poloviny, klidu při otevřeném okně a toho, že ostatní body neblikají.

### 4. Dokumentace a kontroly

- `README.md`: kapitola Custom keypoints a barvy bodů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška na kopiích dvou animací s A380 z plánu 28: bod přidaný na křídlo ohnuté na 16° musí v obrázku ležet na stejném
  místě křídla.

## Rizika

- **Krajní ohyby.** U ATR 72, 737-800, Dash 8 a DHC-6 se poloha bodu na křídle při 16° ve zkoušce k plánu 28 lišila od
  klíčových bodů až o 0,2 až 0,4 m. Ve scénách je ohyb menší, takže i chyba bude menší.

## Předpoklady

- X, Y, Z v okně dál platí pro neohnuté křídlo, i když je posuvník jinde. Poloha je tak pro každý bod jen jedna.
- Výzva je stejná pro bod i sféru.
- V 3D okně mají body a sféry stejné barvy jako dnes a neblikají.

## Rozhodnuto

Odpovědi z 2026-12-28:

1. **Zakryté vlastní body** jsou oranžové jako ostatní, ne žluté.
2. **Sféry** blikají také, jejich obrys střídá tyrkysovou a modrou.

## Zkouška hotového

Na kopiích dvou animací s A380 (ohyb 3,4° a 0°), se skutečnými modely, OpenGL a dočasným nastavením:

- Body přidané na křídlo ohnuté na 16° leží v obou obrázcích 0 až 2 px od odpovídajících bodů modelu.
- Jeden krok posuvníku trvá na A380 asi 22 ms i s přečtením obrázku zpět.
- Při otevřeném okně body neblikají, po zavření ano. Na snímcích obou polovin se mění jen vlastní body a sféra.
- Klik na bod přesně na obrysu letadla může minout. Pak se nic nepřidá a výzva se ukáže znovu.
