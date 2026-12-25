# Implementační plán 21: Kapské Město, Lanzarote a Curych

Zdroj: chat z 2026-12-25.
Stav: **schválený a implementovaný 2026-12-25**.

Výsledek: na 17 skutečných renderech (6 z Lanzarote, 6 z Curychu, 5 z Kapského Města, jednomu z nich bylo
datum přepsané na červenec) vybralo S vždy správné období a Filter nabídl všechna tři letiště.
Skutečné fotky podle nových šablon se zatím negenerovaly.

## Cíl

1. Animace z letišť FACT, GCRR a LSZH mají v seznamu promptů vlastní šablony.
2. **S** (i **Alt+S**) u nich vybere počasí, které odpovídá místu a ročnímu období.

## Co se objeví kde

- **Seznam promptů** vpravo na liště ukazuje šablony pro letiště otevřené animace. Letiště pozná
  z názvu složky, například `…-LSZH-approach`. Tady stačí přidat tři kódy a tři složky šablon.
- **Filter → Airport** bere letiště z otevřené složky. Nová letiště se tam ukážou sama, jakmile
  v ní budou jejich rendery. Kód se nemění.
- V `Output/render_new` zatím žádný render z těchto tří letišť není (17 088 animací, jen EGLL, LKPR,
  LOWI a OMDB).

## Počasí podle letiště

| | Lanzarote (GCRR) | Kapské Město (FACT) | Curych (LSZH) |
|---|---|---|---|
| Vzor | Dubaj | Dubaj, ale s vlastními texty a **obrácenými obdobími** | Innsbruck |
| Sníh | nikdy | ve městě ne, na Stolové hoře výjimečně poprašek | lehký i hluboký |
| Déšť po S | jen v zimě | jen v zimě | jen v zimě |
| Zima je | prosinec až únor | **červen až srpen** | prosinec až únor |
| Počet šablon | 8 | 8 | 10 |

### Proč Kapské Město není úplně jako Dubaj

- **Leží na jižní polokouli.** `season_of` dnes počítá období jen pro severní. Bez úpravy by S
  v lednu, uprostřed suchého léta, vybíralo zimní šablony s deštěm a v červenci horké léto.
- **Zima je tam deštivá a zelená, léto suché.** Pravidlo „déšť jen v zimě“ proto po obrácení období
  sedí a není potřeba měnit.
- Krajina není poušť: vinice, pole, nízké keře (fynbos), hory a moře. Texty o písku a palmách
  z Dubaje se nehodí.

## Změny

### `core/prompt_queue.py`

- `AIRPORT_PROMPT_FOLDERS`: `FACT` → `cape_town`, `GCRR` → `lanzarote`, `LSZH` → `zurich`.
- `SOUTHERN_AIRPORTS = frozenset({"FACT"})`.
- `season_of(month, airport)` posune u jižních letišť měsíc o šest. Tím se prohodí léto se zimou
  i jaro s podzimem.
- Popis modulu: nová pravidla pro polokouli.

### `ui/main_window.py`

- S předá do `season_of` kód letiště otevřené animace. Nic dalšího se nemění, Alt+S používá stejnou cestu.

### Šablony v `assets/prompts` (26 nových souborů)

Společné odstavce (pokyn pro ImageGen, přesné obrysy, materiály, závěr) se převezmou beze změny.
Nový je vždy odstavec o místě, město v odstavci o pouličních lampách a odstavec o období.

| Složka | Odstavec o místě | Odstavec o období |
|---|---|---|
| `zurich` | Letiště v Kloten, pole, lesy a vesnice, město u Curyšského jezera, za dobré viditelnosti Alpy na obzoru | Stejný jako u Innsbrucku, Prahy a Londýna |
| `lanzarote` | Letiště u oceánu, bílé nízké domy, tmavá sopečná půda, lávová pole a kužely sopek | Vegetace je řídká po celý rok. Zima je mírná, po dešti místy zelený nádech. Léto suché. Žádný sníh |
| `cape_town` | Letiště na rovině Cape Flats, hustá nízká zástavba, Stolová hora, moře, vinice | Zima mírná, zelená a vlhká. Jaro s květy. Léto suché, tráva vybledlá do žluta. Podzim začíná zelenat, vinice žloutnou |

- `lanzarote` a `cape_town`: `spring`, `summer`, `autumn` (každé i s `_light_rain`), `winter_no_snow`,
  `winter_light_rain`.
- `zurich`: navíc `winter_light_snow` a `winter_deep_snow`. S vybírá ze čtyř zimních šablon se stejnou
  šancí, takže hluboký sníh dostane asi čtvrtina zimních snímků, stejně jako u ostatních měst.
- Zmíněné prvky (jezero, Alpy, Stolová hora, moře) šablona popisuje vždy s „pokud jsou v záběru“, aby je
  generátor nepřidával.
- Texty `cape_town` výslovně uvedou jižní polokouli, aby si datum v `{UTC_TIME}` a období neodporovaly.
- Sníh na Stolové hoře se nepřidává.

### Testy

- Kódy FACT, GCRR a LSZH vedou do svých složek.
- `season_of`: všech 12 měsíců pro severní i jižní letiště.
- S u FACT: leden vybere `convert_summer`, červenec zimní šablonu bez sněhu nebo s deštěm.
- Dubaj, Lanzarote a Kapské Město nemají žádnou šablonu se sněhem, Curych má lehký i hluboký.
- Test „každé město má šablonu pro každé období se všemi zástupnými texty“ nové složky zahrne sám.

### Dokumentace

- README: tabulka letišť, období na jižní polokouli, letiště bez sněhu.
- CLAUDE.md: seznam kódů letišť a pravidlo polokoule patří do `core/prompt_queue.py`.

## Ověření

1. `uv run ruff check`, `uv run ruff format --check`, `uv run pytest` (dnes projde všech 512 testů).
2. Skutečné rendery všech tří letišť (z jejich výroby, u Kapského Města případně nové) dát do dočasné složky
   a v aplikaci zkontrolovat seznam promptů, S a Filter. Prompty z téhle zkoušky půjdou do dočasné
   fronty, ne do `prompt_queue`.
3. Vygenerování skutečných fotek není součástí. Texty šablon je dobré doladit podle prvních výsledků.

## Commit

Jeden commit s kódem, šablonami, testy, dokumentací a tímto plánem. `assets/prompts_old/`
a `assets/scripts/` zůstanou mimo.
