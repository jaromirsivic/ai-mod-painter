# Implementační plán 25: Prompta, která sama otaguje obrázky známkou 1, 2 nebo 3

Zdroj: nahrávka Watch Me `20261226-021333` (12:34, celá) z 2026-12-26.
Stav: **schválený 2026-12-26, kroky 1 až 5 hotové**. Ostrý běh (krok 6) čeká na tvůj souhlas, zatím se
nezměnil žádný tag.

Změny při schválení:

- Prompta je v `prompt_queue/tag_prompt.md`, ne jako skill. Složka `prompt_queue/` je v `.gitignore`, takže
  se necommituje. Vzory jsou proto v `assets/tag_examples/`.
- **Při více letadlech v obrázku platí nejhorší známka.** Každé letadlo má vlastní srovnávací obrázek a
  známku, nejhorší z nich vybere `apply`. Letadlo, které není vidět ani na renderu (třeba za mrakem), se
  nepočítá.

## Výsledek zkoušky

32 ručně otagovaných obrázků (24 jedniček, 8 dvojek), naslepo:

| | Shoda | Poznané dvojky | Jedničky označené jako 2 |
|---|---|---|---|
| Sonnet | **27 z 32** | 4 z 8 | 1 z 24 |
| Opus | 24 z 32 | 5 z 8 (jedna jako 3) | 4 z 24 |

- Sonnet splnil hranici 27 přesně, Opus ne. Rozdíl o dva stupně nebyl žádný.
- **Prompta přesto používá Opus** (rozhodnuto 2026-12-26). Sám označil jako nejisté 7 ze svých 8 chyb, Sonnet jen
  1 z 5, takže po ruční kontrole nejistých obrázků zbývá méně chyb.
- Po zkoušce se zpřesnilo pravidlo o vrtuli: v masce stojí, na fotce se může točit, a do známky se nepočítá.
- **Není to silný důkaz.** Kdo by dal všude jedničku, měl by 24 z 32. Samotné pravidlo „posun od 1,7 % je 2“ by
  mělo 28 z 32. Sonnet poznal právě ty čtyři dvojky, které prozradí i to číslo.
- Čtyři dvojky Sonnet označil za jedničky: `2026-12-11-11-41-53`, `12-13-18`, `15-09-21` a `15-11-18`. První
  dvě jsou vedle asi o pixel, třetí má malý světlý detail u nosu, čtvrtá o kousek kratší pravé křídlo.
- Rozpoznání trojek zkouška neověřila, žádná v ní nebyla.

## Cíl

Vznikne prompta, kterou pustíš v Claude Code (Opus nebo Sonnet). Zeptá se na uložený filtr, najde v něm
obrázky bez tagu 1, 2 a 3, rozdá je subagentům a ti jim podle tvých pravidel přidělí známku:

| Známka | Význam |
|---|---|
| **1** | Letadlo na `render-photo.png` sedí na místě, kde je na `render.png`. |
| **2** | Úplně nesedí, nebo má drobný artefakt, ale ručním posunem bodů se to dá spravit. |
| **3** | Nepoužitelné: většina bodů je mimo obrázek, nebo si AI vymyslela kus letadla. |

Už otagované obrázky zůstanou beze změny. Keypointy se neposouvají.

## Co jsem ověřil na tvých datech (jen čtením)

- `my_filter_v01` (EV-97 Eurostar, aspoň 50 × 50 px) vybere **234 animací**, každá má jeden snímek s obrázky.
- Tag má **42**: 27 jedniček, 12 dvojek, 3 trojky. Bez tagu je **192**. Z nich jedna
  (`2026-12-23-15-26-00-EGLL-takeoff`) nemá `render-photo.png`, takže oznámkovat jde **191**.
- Aplikaci není třeba spouštět ani simulovat. Uložené filtry, výběr i body jdou načíst jejím vlastním kódem.
- Masku nahradí obrys z `render_aircraft.png` nakreslený přes `render-photo.png`. Na zkušebních
  obrázcích jsou posun i vymyšlené kusy křídel dobře vidět.

Na 42 ručně otagovaných obrázcích jsem zkusil dvě měření:

| Měření | Známka 1 | Známka 2 | Známka 3 |
|---|---|---|---|
| Podíl bodů hlavního letadla uvnitř obrázku | 88–100 % | 100 % | 18 %, 54 % a 100 % (vymyšlená křídla) |
| Posun celého letadla vůči jeho velikosti | 0–1,6 % | 0–4 % | nerozhoduje |

- Posun **od 1,7 %** mělo 6 z 12 dvojek a žádná jednička.
- Zbylých 6 dvojek měření nepozná (artefakt, posun jen části letadla). **Proto musí obrázky vidět
  model, čísla mu jen pomůžou.**
- Mezi 191 neotagovanými má posun od 1,7 % 20 obrázků. Pod 60 % bodů uvnitř nemá žádný, dva mají 68 a 84 %.

## Kroky

### 1. Zápis známky: `core/tags.py`

- Nová funkce přidá známku jen tehdy, když obrázek v okamžiku zápisu nemá 1, 2 ani 3. Jinak nic nezmění a
  řekne to. Tagy 4 až 9 a cizí záznamy v `tags.json` zůstanou.
- Dnešní `toggle_tag` se nehodí: druhé spuštění by tag zase sebralo.
- **Ověření:** testy na prázdnou složku, existující známku, tag 5, cizí záznam a poškozený soubor.

### 2. Příkazy pro agenta: nový modul `src/ai_mod_painter/tagging.py`

Spouští se přes `uv run python -m ai_mod_painter.tagging …`, bez okna. Výstup je JSON.

| Příkaz | Co udělá |
|---|---|
| `filters` | Vypíše uložené filtry a u každého počet animací a obrázků bez známky. |
| `prepare --filter <jméno> --out <složka>` | Pro každý obrázek bez známky vyrobí srovnávací obrázek a změří obě čísla. Rozdělí je do dávek po 24 a vypíše, co přeskočil a proč. |
| `prepare … --check` | Totéž pro obrázky, které už známku **mají**, ale známku neprozradí. Slouží ke zkoušce. |
| `apply --out <složka>` | Zkontroluje výsledky a zapíše známky funkcí z kroku 1. Do složky uloží záznam: obrázek, známka, důvod. |

- Srovnávací obrázek je pro každé letadlo zvlášť a má čtyři části: výřez letadla z `render.png`, stejný výřez z `render-photo.png`, ten samý
  s obrysem z `render_aircraft.png` a celý snímek s vyznačeným letadlem.
- Malá letadla se zvětší bez vyhlazení, aby byly vidět jednotlivé pixely.
- Fotka s jiným rozměrem (některé mají 1671 místo 1672 px) se roztáhne na rozměr renderu.
- `apply` odmítne známku mimo 1 až 3 a obrázek, který v dávce nebyl. Chybějící výsledky vypíše.
- Jména obrázků se berou z `core/layer_presets.py`, scéna z `core/keypoints.py`, takže pravidla
  z `CLAUDE.md` platí dál.
- **Ověření:** testy na malém umělém stromu: výběr podle filtru, přeskočení známkovaných, chybějící fotka,
  jiný rozměr, `--check` bez prozrazení známky, dvojí `apply`.

### 3. Vzorové obrázky: `assets/tag_examples/`

Deset srovnávacích obrázků z nahrávky i s tvým důvodem. Uloží se do repozitáře, takže se nezmění, ani když
rendery smažeš.

| Známka | Animace | Důvod z nahrávky |
|---|---|---|
| 1 | `2026-12-06-09-03-52-EGLL-approach` | sedí, pár bodů pod obrázkem nevadí |
| 1 | `2026-12-06-15-07-44-EGLL-takeoff` | trochu posunuté, ještě v toleranci |
| 1 | `2026-12-11-14-36-53-LKPR-takeoff` | velké letadlo, posun je vůči němu malý |
| 2 | `2026-12-06-14-46-43-EGLL-takeoff` | ocas o pár pixelů výš, na hraně 1 a 2 |
| 2 | `2026-12-11-05-56-01-EGLL-flyby` | malé letadlo, posun je na něj velký |
| 2 | `2026-12-11-05-57-40-EGLL-flyby` | drobný vymyšlený artefakt (viz otázka 1) |
| 2 | `2026-12-11-14-13-08-LKPR-flyby` | asi 5 px na velmi malém letadle |
| 3 | `2026-12-16-12-52-57-OMDB-flyby` | drtivá většina bodů mimo obrázek |
| 3 | `2026-12-16-22-29-35-OMDB-takeoff` | maska sedí, ale spousta bodů je mimo |
| 3 | `2026-12-18-00-33-55-LOWI-takeoff` | vymyšlené kusy křídel a ocasu |

### 4. Prompta: `prompt_queue/tag_prompt.md`

- Spustíš ji v Claude Code větou „Postupuj podle prompt_queue/tag_prompt.md“, nebo její text vložíš do chatu.
- Je anglicky, s tebou mluví česky.

### 5. Zkouška na tvých známkách

- Subagenti naslepo oznámkují **32** ručně otagovaných obrázků (42 bez deseti vzorů), jednou Sonnet a jednou
  Opus. Nic se nezapíše.
- Navržená hranice: shoda aspoň u 27 z 32 a nikde rozdíl o dva stupně. Když vyhoví oba, použije se Sonnet.
- Neshody ti ukážu i s důvody. Podle nich se upraví pravidla, nebo zjistíš, že bys známku změnil ty.
- Ve zkoušce nebude žádná trojka, všechny tři jsou mezi vzory.

### 6. Ostrý běh a dokumentace

- Prompta na `my_filter_v01`: 191 obrázků, 8 dávek. **Hotovo 2026-12-26:** 117× známka 1, 67× 2 a 7× 3,
  z toho 57 nejistých s tagem 4. Původních 42 známek je beze změny.
- Po běhu projdeš v aplikaci trojky a nejisté obrázky. Nové tagy se ukážou po **Reload**.
- README: kapitola Tags dostane význam známek 1 až 3 a odstavec o promptě (hotovo).
- **Ověření:** `my_filter_v01` s tagem None ukáže jen animaci bez `render-photo.png`, původních
  42 souborů `tags.json` je beze změny a druhé spuštění nic nezapíše. K tomu `uv run ruff check`,
  `uv run ruff format --check` a `uv run pytest`.

## Co bych ještě upravil

- **Srovnávací obrázek místo tří souborů.** Subagent by jinak u 70pixelového letadla v obrázku
  1672 × 941 posun o 2 px sotva poznal.
- **Dvojí kontrola** jen u nejistých obrázků a trojek, ne u všech.
- **Vrtule a světlý lem** kolem letadla se nepočítají jako chyba. V nahrávce to nezaznělo, ale vrtuli
  mají jinak i tvoje jedničky.

## Rizika

- **Hranice 1 a 2 je měkká.** Sám jsi u jednoho obrázku váhal a některé dvojky mají posun menší než některé
  jedničky. Úplnou shodu nečekej.
- **Málo trojek.** Pravidlo pro vymyšlené části stojí na jediném vzoru, proto trojky kontroluje i
  hlavní agent.
- **Hranice čísel** jsou odvozené ze 42 obrázků jednoho typu letadla. U jiného filtru je dobré zkoušku zopakovat.
- **Spotřeba.** Hrubý odhad je 3 000 tokenů na srovnávací obrázek, tedy kolem 0,8 milionu na celý běh jen za
  obrázky. Skutečné číslo ukáže zkouška.
- **Souběh s aplikací.** Když budeš během zápisu tagovat ručně, tvoje známka má přednost, pokud je v souboru dřív.

## Předpoklady

- „MyFilter V01“ je uložený filtr `my_filter_v01`. „Render foto“ je `render-photo.png`, „render pod držítko
  aircraft“ je `render_aircraft.png`.
- Známkují se všechna letadla v obrázku a platí nejhorší známka. Víc letadel má jen 5 z 234 animací.
- Platí pozdější verze z nahrávky (11:36): `render_aircraft.png` místo masky z aplikace.

## Rozhodnuto

1. **Vymyšlený artefakt:** drobný detail je 2, vymyšlený nebo prodloužený kus křídla, ocasu či trupu je 3.
   `2026-12-11-05-57-40-EGLL-flyby` zůstává dvojkou.
2. **Nejisté známky** (rozhodnuto 2026-12-26): když agent váhá mezi dvěma známkami, platí lepší z nich a obrázek
   dostane navíc tag 4. Zapisuje ho `apply` podle `"sure": false`.
3. **Jisté známky od AI** se v aplikaci od ručních neliší. Které to byly a proč, je v `applied.json` daného běhu.

## Commit

Jeden commit s kódem, testy, vzory, README a tímto plánem (bez prompty, viz výše), až o něj požádáš. Rozpracované změny
k plánu 24 v něm nebudou.
