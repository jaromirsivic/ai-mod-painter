# Implementační plán 27: Tic tacy, ikony bodů a výběr letadla v okně Keypoints

Zdroj: nahrávka Watch Me `20261228-005003` (6:34, celá) z 2026-12-28.
Stav: **schválený a hotový 2026-12-28**, necommitnutý.

## Cíl

Všechno se týká okna **Keypoints**, které otevírá tlačítko **…** vedle Show Keypoints:

1. U každého jména bude ikona: **tečka** pro bod, **koule** pro sféru.
2. Nad seznamem jmen přibude výběr **letadla**. Body, které vybrané letadlo nemá, budou zašedlé.
3. Vedle polygonů půjde vytvořit **tic tac**: obrys, který spojí právě dvě koule.
4. Koule, která je aspoň v jednom tic tacu, se v obrázku přestane kreslit. Místo ní se kreslí tic tac.

## Jak bude okno vypadat

```text
Saved keypoints [my_filter_v4            v] [Save as…] [Delete]

Aircraft [All                    v]   Polygons and tic tacs
[x] COCKPITLEFT_1          •  [+]     ▨ Polygon 1  (8 points)
[ ] COCKPITLEFT_2          •  [+]     ▨ Tic tac 1  (2 spheres)
[x] MOTOR_0                •  [+]     [New v]            [Delete]
[x] MOTORSPHERE_0          ◯  [+]         ├ Polygon
                                          └ Tic tac
                                      Points, joined in this order
```

### Výběr letadla

- První a výchozí položka je **All**: všechny body jsou povolené. Pod ní jsou letadla, která mají klíčové body (teď 19),
  pojmenovaná podle složky modelu.
- U bodu, který letadlo nemá, zešedne checkbox i **+**. Zaškrtnutí se nezmění a po návratu na All je zase vidět.
- Výběr jen pomáhá v okně. Nemění, co se kreslí, a neukládá se.

### Tic tac

- **New** otevře nabídku **Polygon** / **Tic tac**.
- Když je v seznamu vybraný tic tac, vlevo jdou použít **jen koule** (teď 13 z 69 jmen). Body zůstanou vidět, ale
  zešednou (změněno 2026-12-28 po vyzkoušení, původně se skrývaly).
- Po přidání dvou koulí **+** zešedne. **Remove** kouli odebere. **▲** a **▼** jsou vypnuté, na pořadí nezáleží.
- Nadpis dolního seznamu se změní na „Spheres, exactly two“.
- **Line…** a **Fill…** fungují stejně jako u polygonu.
- Polygon i tic tac jde pojmenovat v poli **Name** (přidáno 2026-12-28), hned po **New** nebo kdykoli později.
  Beze jména zůstane „Polygon 1“ nebo „Tic tac 1“.
- Obrys tvoří vnější oblouky obou koulí a dvě společné tečny. Vnitřní části kružnic se nekreslí.

## Co jsem ověřil

- Sféra se pozná podle poloměru v datech (`r > 0`), ne podle jména. Žádné jméno není v jednom modelu bod a v jiném koule.
- Obrys tic tacu je konvexní obal obrysů obou koulí. Dává přesně tvar z tvého náčrtu, i v perspektivě.
- Zkouška výpočtu na 600 náhodných scénách z `render_new` (612 letadel, tři dvojice: oba motory a kabina):

| Výsledek | Dvojic z 1 836 |
|---|---|
| Tic tac jde nakreslit | 1 624 (88 %), jeden průměrně za 0,14 ms |
| Letadlo některou kouli nemá | 149 |
| Koule sahá za kameru | 63 |

- U 113 z 1 624 jedna koule v obrázku úplně zakrývá druhou. Tic tac je pak jen obrys té větší, což je správně.

## Kroky

### 1. Druhy bodů a jména podle letadla

- **Kde:** `core/keypoints.py`, třída `KeypointLibrary`.
- **Co:** vrátí, která jména jsou koule, a pro každý model množinu jeho jmen. Model s nepoužitelným souborem se vynechá
  jako dnes.
- **Ověření:** testy s více modely, z nichž jeden nemá některé motory a jeden má vadný soubor.

### 2. Tic tac v datech

- **Kde:** `core/keypoint_polygons.py`, `core/keypoint_sets.py`.
- **Co:** nový typ vedle polygonu: nejvýš dvě jména koulí, barva obrysu a výplně. Polygony i tic tacy zůstanou v jednom
  seznamu v pořadí, v jakém vznikly. V JSON se tic tac pozná podle klíče `spheres` místo `points`.
- **Zápis polygonů se nemění**, takže tvých 11 polygonů a sety `my_filter_v1` až `v4` se načtou bez migrace.
- Rozdělaný tic tac s žádnou nebo jednou koulí se uloží také, jen se nekreslí.
- **Ověření:** testy uložení a načtení smíšeného seznamu, rozdělaného tic tacu a vadného záznamu (tři koule).

### 3. Výpočet obrysu a skrytí koulí

- **Kde:** `core/keypoints.py`; konvexní obal jako malá čistá funkce v `core/clipping.py`.
- **Co:** pro každé letadlo a tic tac vznikne plocha stejného typu, jakou mají polygony.
- Koule se skryje **jen na letadle, na kterém se její tic tac opravdu nakreslil**. Když druhá koule chybí nebo sahá za
  kameru, zůstane ta první jako dnes a z obrázku nic nezmizí.
- Tic tac se kreslí, i když jeho koule nejsou zaškrtnuté, stejně jako polygon.
- Popisek s názvem ve středu zaškrtnuté koule zůstane, i když se kreslí tic tac.
- **Zadní koule motoru** `MOTORSPHERE_BACK_<n>` se při ručním posunu bodu `MOTOR_<n>` posune o stejný kus jako přední
  `MOTORSPHERE_<n>`, i když v žádném tic tacu není. Velikost koulí se nemění a tic tac se jen posune, nenatočí.
- **Ověření:** testy posunu obou koulí, dvou stejných a různě velkých koulí, koule uvnitř druhé, chybějící koule, koule za kamerou, dvou
  letadel ve scéně a koule ve dvou tic tacech.

### 4. Kreslení

- **Kde:** `ui/main_window.py` (`_update_keypoints`). `ui/image_view.py` nejspíš beze změny, tic tac nakreslí kód
  polygonů: pod body, s vybranou barvou čáry i výplně.
- **Co:** opravit i hlášku „none is ticked“, aby se neukázala, když je vidět aspoň tic tac.
- **Ověření:** test okna, že tic tac je v obrázku a jeho koule ne. Cycle ho skrývá a ukazuje spolu s body.

### 5. Okno Keypoints

- **Kde:** `ui/keypoints_dialog.py`, volání v `ui/main_window.py` (`select_keypoints`).
- **Co:** ikony mezi jménem a **+** (kreslené v kódu, bez obrázkových souborů), výběr letadla, nabídka u New, nadpis
  „Polygons and tic tacs“ a chování pro tic tac popsané výše.
- **All** a **None** změní jen řádky, které nejsou zašedlé.
- Klik na už vybraný řádek v seznamu výběr zruší a vlevo se povolí všechna jména. Bez toho by se k bodům nedalo dostat,
  kdyby existovaly jen tic tacy.
- **Ověření:** testy ikon, zašednutí podle letadla a u tic tacu, limitu dvou koulí, All a None, zrušení výběru a uložení
  setu s tic tacem.

### 6. Dokumentace a kontroly

- `README.md`, kapitola Keypoints: ikony, výběr letadla, tic tac, kdy se koule nekreslí.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Ruční zkouška v aplikaci na `2026-12-06-11-15-06-EGLL-approach` z nahrávky: tic tac z `MOTORSPHERE_0` a
  `MOTORSPHERE_BACK_0`, obě barvy, restart aplikace.

## Rizika

- **Ručně posunutý motor.** Obě koule se posunou o stejný kus, ale tic tac se nenatočí. Když je motor v obrázku jinak
  natočený, posun to úplně nespraví.
- **Necommitnuté změny.** V pracovní složce je hotový, ale necommitnutý plán 26, který mění i `core/keypoints.py` a
  `ui/main_window.py`. Doporučuju ho commitnout, než se začne s tímto, jinak se obě změny smíchají.

## Předpoklady

- „Koule“ a „sféra“ znamenají totéž, „tiktak“ v přepisu je tic tac. V aplikaci bude anglicky **Tic tac**.
- Do polygonu půjde dál přidat i kouli (jako její střed), jako dnes.
- **+** bez vybraného řádku založí polygon, jako dnes.
- Obrys tic tacu se kreslí celý, i když ho zčásti zakrývá letadlo. Polygony se chovají stejně.

## Rozhodnuto

1. **Zadní koule motoru** se posouvá s ručně posunutým `MOTOR_<n>` o stejný kus jako přední (2026-12-28).
2. **Výběr letadla** ukazuje názvy složek modelů (`airbus a380`, `boeing 747 v2`). Hezčí názvy jsou jen ve scénách,
   ne u modelů.

## Zkouška hotového

Na kopii `2026-12-06-11-15-06-EGLL-approach` s dočasným nastavením a setem `my_filter_v4`: tři tic tacy (oba motory a
kabina) nahradily šest ze sedmi koulí, zůstala jen `COCKPIT_CENTER`. Po novém spuštění se načetlo všech 11 polygonů
i 3 tic tacy. Skutečné nastavení aplikace se nezměnilo.
