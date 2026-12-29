# Plán 33: Export do složek data a aircraft, index.json, jednotná velikost obrázků

Stav: **schválený a hotový 2026-12-29**, necommitnutý. Podklad: nahrávka Watch Me `20261229-105113` (11 minut).

## Cíl

Export přestane sypat složky animací přímo do zvolené složky. Vznikne tam uspořádaný dataset s rychlým indexem:

```
<složka exportu>/
  data/<animace>/          7 souborů jako dnes
  aircraft/<model>/        keypoints-simple.json, keypoints-description.json, mesh-simple.json
  index.json               souhrn všech exportovaných složek pro vyhledávání
  export-log.txt           zůstává tady, vedle data
```

Všechny exportované obrázky budou mít přesně 1672 x 941.

## Co ukázala data

Vzorky 1200 a 2500 náhodných animací z `render_new`:

| Zjištění | Důsledek pro plán |
|---|---|
| `camera.location` je **vždy `[0, 0, 0]`** a `camera.rotation` je jen vůči nadřazenému objektu | Skutečná poloha je v matici `camera.position`. Do indexu se musí počítat z ní, jinak by podle kamery nešlo hledat |
| `location` a `rotation` letadel jsou už vůči středu letiště | Převezmou se beze změny |
| Hlavní letadlo **není vždy první** v `scene.json` (určuje ho `target_slot`) | V indexu se přesune na první místo |
| U flyby je v `operation` hodnota `flight` (819 z 819) | Viz rozhodnutí 4 |
| `livery` má každé letadlo, je to objekt s `id` a `name` | Potisk umíme vyplnit vždy |
| `scale` je všude 1 | Vynechá se, jak jsi řekl |
| 92 z 1148 fotek má 1671 x 941, ostatní 1672 x 941; `render.z.png` má vždy 1672 x 941 | Doplňovat se bude hlavně fotka |
| Déšť `scene.json` neuvádí a slovo „rain“ není ani v žádném použitém promptu | Déšť se neindexuje. Oblačnost ale známe |
| Soubory pro `aircraft` má všech 25 modelů, dohromady 42 MB | Kopie použitých modelů bude rychlá a malá |

## Podoba index.json

Všechny hodnoty jsou skutečné, spočítané z této animace:

```json
{
  "version": "1.0.0",
  "folders": [
    {
      "path": "./data/2026-12-26-14-38-10-LKPR-takeoff",
      "original_folder_name": "2026-12-26-14-38-10-LKPR-takeoff",
      "tags": [1],
      "output_size_px": [1672, 941],
      "focus_rectangle": [492, 100, 890, 266],
      "airport": "LKPR",
      "camera": {
        "location": [-4904.021, 3051.057, 774.343],
        "rotation": [1.05972, 0.05745, -2.35807]
      },
      "weather": {
        "visibility_km": 82.646,
        "sampled_local_time": "2020-08-12T17:08+02:00"
      },
      "controls": {
        "Sun_azimuth_deg": 256.058,
        "Sun_elevation_deg": 30.308,
        "Cloud_type": 0,
        "Cloud_coverage_pct": 0,
        "Cloud_base_m": 697
      },
      "aircraft": [
        {
          "id": "aircraft-04",
          "model_id": "dhc 6 otter",
          "type": "DHC-6 Twin Otter",
          "operation": "takeoff",
          "livery": {"id": "avianca", "name": "AVIANCA"},
          "distance": 63.15,
          "rectangle": [492, 100, 890, 266],
          "location": [-4862.324, 3018.12, 755.469],
          "rotation": [0.0, 0.0512, -0.52391]
        }
      ]
    }
  ]
}
```

- **Souřadnice:** metry od středu letiště, x na východ, y na sever, z je nadmořská výška. Rotace jsou v radiánech v pořadí XYZ, stejně jako v `scene.json`.
- **`airport` a `id`** jsem přidal: bez letiště nejde poloha vyložit, `id` spojuje letadlo s `keypoints2d.json`.
- **`model_id`** je zároveň název složky v `aircraft`.
- **`distance`** je v metrech od kamery ke středu letadla, tedy stejná vzdálenost, podle které se řadí barvy masky.
- **`rectangle`** má stejný tvar jako `focus_rectangle`, ale jen pro viditelné pixely jednoho letadla. Obdélník přes všechna letadla je jejich sjednocení.
- **`controls`** (slunce a oblačnost) se jmenuje stejně jako ve `scene.json`, včetně názvů uvnitř. Význam čísel 0 až 3 v `Cloud_type` neznám, přebírám je beze změny. Pokrytí 0 % se objevuje u typů 0, 2 i 3, takže jasnou oblohu hledej podle `Cloud_coverage_pct`.

## Rozhodnutí, která jsi nechal na mně

1. **Název obdélníku:** `focus_rectangle` jako `[vlevo, nahoře, vpravo, dole]` v pixelech.
2. **Z čeho se počítá:** z masky, tedy z pixelů letadel, které jsou v obrázku opravdu vidět. Klíčové body by nezachytily třeba vrtule a sahaly by mimo obrázek. Když v obrázku žádné letadlo není, bude `null`.
3. **Která letadla v indexu budou:** jen ta, která mají v masce aspoň jeden pixel. Hlavní je první, další podle vzdálenosti od kamery. Když hlavní letadlo vidět není, bude první to nejbližší.
4. **`operation`:** `flight` se zapíše jako `flyby`, protože tak se jmenují složky a tak jsi to říkal. `scene.json` se nemění.
5. **`tags`:** jen čísla, například `[1, 4]`, bez tagů `[]`.
6. **Klíč záznamu:** `folders` zůstane pole. Záznam se pozná podle `original_folder_name`, ne podle `path`, takže přepis bude fungovat i po pozdějším přejmenování složek na hash.

## Kroky

### 1. Jednotná velikost obrázků

- `core/export.py`: nová funkce doplní obrázek na velikost z `output_size_px` ve `scene.json` (dnes vždy 1672 x 941; bez ní podle `render.z.png`). Opakuje poslední sloupec vpravo a poslední řádek dole.
- Použije se na fotku i hloubku. Maska a klíčové body se rovnou počítají v cílové velikosti.
- Obrázek větší než cíl se neořezává: animace se nevyexportuje a důvod bude v logu.
- Log uvede, kolik fotek se doplňovalo, a jmenovitě ty, kterým chybělo víc než 8 pixelů, protože tam by opakovaný okraj byl vidět.
- **Ověření:** testy pro 1671 x 941, 1672 x 900, menší v obou směrech, stejnou a větší velikost; původní pixely zůstanou beze změny.

### 2. Složka data

- `core/export.py`: animace se zapisují do `data/`, která se podle potřeby vytvoří. Log zůstává o úroveň výš.
- `ui/export_dialog.py`: počet složek, které se nahradí, se hledá v `data/`.
- **Ověření:** testy cest, nahrazení existující složky a toho, že v kořeni nevznikne nic navíc.

### 3. Údaje pro index

- `core/keypoints.py`: funkce, která ze `scene.json` přečte letiště, kameru (poloha a rotace z matice), počasí, slunce, oblačnost a letadla se vzdáleností a označeným hlavním. Pravidla o `scene.json` smějí být jen tady.
- `core/frame_mask.py` a `core/aircraft_mask.py`: obdélník viditelné plochy každého letadla podle jeho `id`.
- `core/export.py`: složí záznam složky. Vzniká ve stejném procesu jako export, takže se nic nečte dvakrát.
- **Ověření:** testy na dvě letadla s hlavním druhým, zakryté letadlo, letadlo mimo obraz, chybějící tagy a potisk. Rotace kamery převedená zpět na matici musí dát původní matici.

### 4. Zápis index.json

- Nový modul `core/export_index.py`: načtení, sloučení a zápis přes dočasný soubor, takže index nikdy nezůstane napůl zapsaný.
- Existující záznam téže složky se nahradí na svém místě, nový se přidá na konec, ostatní se nezmění.
- Zapisuje jen hlavní proces, průběžně zhruba každých 30 sekund a na konci, i po Stop nebo plném disku.
- Poškozený `index.json` nebo jiná hlavní verze než 1: export se nespustí a okno řekne proč. Soubor se nepřepíše.
- **Ověření:** testy prvního exportu, opakovaného exportu, exportu jiného rozsahu, Stop, poškozeného souboru a stejného výsledku z jednoho i více procesů.

### 5. Složka aircraft

- Hned na začátku exportu se zkopírují tři soubory pro každý model použitý ve zvolených animacích, ne pro všech 25.
- Existující složka modelu se odstraní a vytvoří znovu, stejně bezpečně jako u animací: nová nastoupí, až když je celá. Modely z dřívějších exportů zůstanou.
- Kontrola modelů při otevření okna bude nově hlídat i `keypoints-description.json`.
- **Ověření:** testy kopie, vynechání nepoužitého modelu, nahrazení se zbytkem starého souboru uvnitř a chybějícího popisu.

### 6. Dokumentace a zkouška

- `README.md` (struktura, `index.json`, velikosti), `CLAUDE.md` (kde smějí být nové názvy), docstringy.
- `ruff check`, `ruff format --check` a celá sada testů, rozdělená na souběžné části.
- Zkouška ve skutečné aplikaci asi na 100 animacích včetně fotek 1671 x 941 a scén se dvěma letadly, dvakrát po sobě: napoprvé index vznikne, podruhé se nesmí zdvojit. Nezávislý skript porovná index se `scene.json` a velikosti všech obrázků.

## Co dalšího by šlo indexovat

Vzdálenost, obdélník každého letadla, slunce a oblačnost jsou schválené a v ukázce výše. Zbylé návrhy v tomto plánu nejsou, dají se přidat později:

| Údaj | K čemu |
|---|---|
| zorný úhel kamery | teleobjektiv nebo široký záběr |
| podíl viditelných klíčových bodů | vyřazení zakrytých letadel |
| body upravené ručně (ano/ne) | výběr ověřených dat |

## Rizika a předpoklady

- **Dnešní export:** 40 složek přímo v `render_new_export` zůstane, kde je, a v indexu nebude. Export je nepřesouvá ani nemaže, smaž je prosím ručně.
- **Doplněný sloupec:** předpokládám, že fotkám 1671 x 941 chybí právě pravý sloupec. Pokud je generátor místo toho nepatrně zúžil, budou body vedle nejvýš o jeden pixel.
- **Velikost indexu:** odhadem 5 až 15 MB pro 8800 složek.
- **Ručně smazané složky:** když smažeš složku v `data`, její záznam v indexu zůstane do dalšího exportu téže animace.
- **Vlastní klíčové body** přidané v aplikaci jsou v `keypoints2d.json`, ale ne v `aircraft`, protože nejsou v souborech modelů.

## Odpovědi na otázky

1. Do složky se kopírují **jen modely použité** ve zvolených animacích.
2. Do indexu se přidají všechny **čtyři doporučené údaje**: vzdálenost, obdélník každého letadla, slunce a oblačnost.
3. Složka se jmenuje **`aircraft`**, bez „s“.

Žádná otázka nezůstává otevřená.

## Zkouška hotového

Skutečné okno aplikace, 100 vybraných animací z `render_new`, dva exporty po sobě do stejné složky:

- Exportovalo se 97 animací za 56 s, podruhé za 51 s. Zbylé 3 nemají `render-photo.png` a jsou v logu.
- Mezi nimi bylo 15 scén se dvěma letadly a 32 fotek menších než 1672 x 941. Všechny obrázky v datasetu mají 1672 x 941.
- Nezávislý skript porovnal všech 97 záznamů se `scene.json`, `tags.json` a maskou: poloha a rotace kamery i letadel, obdélník, potisk, operace, tagy a hlavní letadlo na prvním místě. Žádná odchylka.
- Druhý export záznamy nezdvojil, `index.json` je shodný bajt po bajtu.
- Ve složce `aircraft` je 19 modelů, přesně ty použité, a soubory jsou shodné s originály.
- Index má 84 kB na 97 složek, tedy asi 8 MB na 8800.

Nový modul je `core/export_index.py`. Každá složka má v `index.json` jeden řádek, aby byl soubor malý a dal se porovnávat.
