# Plán 37: Prompta a její počasí uložené u snímku

Stav: **hotovo**, naprogramováno podle tohoto plánu.

## Cíl

Když se animace schválí a její prompta jde do `prompt_queue/to_process`, uloží se do složky snímku, pro který je,
vedle `render.png` a budoucího `render-photo.png` dva soubory:

- `<animace>/<snímek>/prompt.md`: stejný soubor jako ve frontě,
- `<animace>/<snímek>/custom_weather.json`: jaké roční období, srážky a sníh si prompta vyžádala.

## Jak to funguje dnes (ověřeno v kódu a na datech)

- Kopie prompty už vzniká, ale o úroveň výš: `<animace>/prompt.md`. Například
  `2026-12-30-21-30-09-LSZH-flyby/prompt.md` je bajt po bajtu stejný jako soubor ve frontě, ve složce `frame20`
  není nic.
- Animace má jen jednu kopii. Když přidáš promptu dvěma snímkům, zůstane jen ta poslední.
- **S**, **Alt+S**, **Add** i **Auto Approve** ukládají přes jedinou funkci `add_prompt`, maže jediná `withdraw`.
  Palec nahoru jen schvaluje, promptu nevytváří. To se nemění.
- `prompt.md` u animace nečte aplikace ani skripty fronty, jen se zapisuje a maže.
- Počasí z prompty se neukládá nikde. Dá se jen odvodit z názvu šablony v `ai-mod-config.json`. `weather`
  v `scene.json` popisuje render, ne to, co přidala prompta.

## Návrh

Kopii prompty **přesunout** ze složky animace do složky snímku, ne psát obě. K ní přibude `custom_weather.json`.
Oba soubory vznikají, přepisují se a mizí společně.

| Situace | Co se stane |
|---|---|
| S, Alt+S, Add, Auto Approve | soubor ve frontě a ve složce snímku `prompt.md` a `custom_weather.json` |
| Další prompta pro stejný snímek | oba soubory se přepíšou, platí poslední |
| Prompty pro víc snímků | každý snímek má svou promptu i své počasí |
| D, koš, odebrané schválení, zamítnutí v Auto Approve | oba soubory zmizí ze všech snímků, které podle logu promptu mají |
| Složka snímku nejde zapsat | prompta ve frontě zůstane a hláška řekne, který soubor chybí |

### Podoba `custom_weather.json`

```json
{
  "season": "winter",
  "precipitation": null,
  "snow_cover": "deep",
  "snow_depth_cm": {"min": 50, "max": null},
  "prompt": "convert_winter_deep_snow"
}
```

| Klíč | Hodnoty | Význam |
|---|---|---|
| `season` | `spring`, `summer`, `autumn`, `winter`, `null` | období z názvu šablony, `null` když v něm není |
| `precipitation` | `light_rain`, `null` | srážky, které prompta přidala |
| `snow_cover` | `none`, `light`, `deep`, `null` | sníh na zemi; `none` je výslovné „bez sněhu“ |
| `snow_depth_cm` | `{"min", "max"}`, `null` | hloubka podle textu prompty; `null` uvnitř je neomezená mez |
| `prompt` | název šablony bez `.md` | odkud údaje jsou |

`null` znamená, že to prompta neurčuje a platí render. Všech pět klíčů je v souboru vždy. Klíč `frame` z prvního
návrhu odpadl, snímek určuje složka.

| Šablona | `precipitation` | `snow_cover` | `snow_depth_cm` |
|---|---|---|---|
| `convert_spring`, `_summer`, `_autumn` | `null` | `null` | `null` |
| tytéž s `_light_rain` | `light_rain` | `null` | `null` |
| `convert_winter_no_snow` | `null` | `none` | `null` |
| `convert_winter_light_rain` | `light_rain` | `none` | `null` |
| `convert_winter_light_snow` | `null` | `light` | `{"min": null, "max": 10}` |
| `convert_winter_deep_snow` | `null` | `deep` | `{"min": 50, "max": null}` |

Soubor říká, co si prompta **vyžádala**, ne co je na hotové fotce opravdu vidět.

## Kroky

### 1. Počasí z názvu šablony

- Nový `core/custom_weather.py`: název a podoba `custom_weather.json`, zápis přes `write_atomically`. Jen tady,
  stejně jako má `tags.json` svůj `core/tags.py`.
- `core/prompt_queue.py`: nová `weather_of(template)`, která z názvu šablony udělá hodnoty podle tabulky výše.
  Patří sem, protože slova v názvech šablon smí znát jen tento modul. Jsou tu i meze sněhu 10 a 50 cm.

### 2. Ukládání a mazání

`core/prompt_queue.py`

- `copy_to_animation` → `copy_to_frame`, `ANIMATION_PROMPT_NAME` → `FRAME_PROMPT_NAME`. Obsah funkce se nemění,
  jen dostane složku snímku.
- `add_prompt` zapíše log, `prompt.md` a `custom_weather.json`, v tomto pořadí. Chybová hláška rozliší log (složka
  animace) a oba soubory (složka snímku).
- `withdraw` smaže oba soubory u každého snímku s neodebranou promptou v `ai-mod-config.json`. Pořadí zůstane:
  fronta, soubory u snímků, nakonec log, takže po chybě jde spustit znovu.

`core/review.py`

- Nová `queued_frames` vedle `queued_files`: jména snímků z logu, každé jednou. Pustí jen prosté jméno složky, ne
  cestu ani `..`, aby poškozený log nemohl smazat soubor jinde.

`ui/main_window.py`: jen popis u `add_prompt`. Auto Approve se nemění.

### 3. Testy

- `test_custom_weather.py`: podoba souboru, všech pět klíčů, přepsání staršího.
- `test_prompt_queue.py`, počasí: `weather_of` pro každý řádek tabulky a pro šablonu bez období. Projde i všechny
  skutečné šablony v `assets/prompts`: název s `rain` nebo `snow` musí být rozpoznaný a text šablon se sněhem musí
  obsahovat stejné centimetry jako kód. Úprava hloubky jen na jednom místě tak shodí test.
- `test_prompt_queue.py`, soubory: kopie je ve snímku a je stejná jako soubor ve frontě; dva snímky mají každý svou
  promptu i počasí; `withdraw` smaže obojí a cizí soubory ve snímku bez záznamu nechá; jméno `..` v logu nic
  nesmaže; chybějící snímek `withdraw` nezastaví; při nezapsatelném souboru zůstane prompta ve frontě a hláška
  jmenuje soubor i snímek.
- `test_review.py`: `queued_frames`.
- `test_main_window.py`, `test_auto_approve.py`: dnešní kontroly `prompt.md` přejdou na složku snímku, přibude
  `custom_weather.json` a ověření, že u animace nevznikne ani jeden.
- `test_compress.py`: Compress oba soubory ve snímku nechá.

### 4. Dokumentace a kontroly

- `README.md`: seznam souborů, které aplikace zapisuje, a sekce Prompt queue s podobou `custom_weather.json`.
- `CLAUDE.md`: jméno `prompt.md` patří jen do `core/prompt_queue.py`, jméno a podoba `custom_weather.json` jen do
  `core/custom_weather.py`, slova o sněhu v názvech šablon jen do `core/prompt_queue.py`.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška v aplikaci na kopii jedné animace a s dočasnou frontou: S vytvoří oba soubory ve snímku, D je smaže.

## Dopady

| Kde | Dopad |
|---|---|
| Seznam snímků a vrstev | žádný, čtou se jen obrázky |
| Compress | žádný, ve snímku maže jen PNG, oba soubory zůstanou |
| Export | žádný, zapisuje pevný seznam souborů a tyto v něm nejsou |
| Zpracování fronty | žádný, bere soubory jen z `to_process` |

## Předpoklady

- **Starší animace se nepřevádějí.** Jejich `<animace>/prompt.md` zůstane ležet, aplikace ho už nepoužije ani
  nesmaže a do snímku se nedoplní, ani `custom_weather.json`. Pravidla projektu převody nepíšou. Název použité
  šablony u nich zůstává v `ai-mod-config.json`.
- **Zamítnutí smaže oba soubory i po zpracování prompty**, stejně jako dnes `prompt.md`. Když se pak animace
  schválí jen palcem, zůstane hotová fotka bez `custom_weather.json`. Název šablony je dál v `ai-mod-config.json`.
- **Export počasí z prompty není součástí tohoto plánu.** Později může přibýt jako `custom_weather` vedle dnešního
  `weather`, aby se nemíchalo počasí z renderu s tím z prompty.

## Rozhodnuto

- `prompt.md` bude jen u snímku, ve složce animace už ne.
- `custom_weather.json` bude také u snímku, ne u animace.
- Hloubka sněhu se ukládá, i když je tím v kódu i v textu šablon. Shodu hlídá test.
