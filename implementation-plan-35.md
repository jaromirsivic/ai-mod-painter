# Plán 35: Komprese animací do JPEG XL (tlačítko Compress)

Stav: **hotovo**, naprogramováno podle plánu. Podklad: nahrávka Watch Me `20261230-101902` (4:48).

## Cíl

Místo tlačítka **Reload** bude v levém panelu **Compress**. Vyfiltrované animace převede z PNG do čtyř souborů JXL a všechna jejich PNG smaže. Aplikace bude dál umět obojí: animace s PNG se chovají jako dnes, u komprimovaných se vpravo ukážou čtyři JXL. Export je jen zkopíruje, znovu je nepřevádí. Převádějí se jen animace, které mají `render-photo.png`.

| Vzniklý soubor | Z čeho | Komprese | Úsilí (1 až 10) | Vrstva vpravo (shora) |
|---|---|---|---|---|
| `mask.jxl` | maska jako po stisku M | bezztrátová | 7 | 1. skrytá |
| `render-photo.jxl` | `render-photo.png` | ztrátová 90 % | **10** | 2. zobrazená |
| `render.jxl` | `render.png` | ztrátová 90 % | **10** | 3. zobrazená |
| `render.z.jxl` | `render.z.png` | bezztrátová | 7 | 4. skrytá |

## Co ukázala data z `render_new`

| Zjištění | Vzorek | Důsledek |
|---|---|---|
| PNG zabírají průměrně 7,5 MB na animaci, tedy odhadem 183 GB z 24 423 animací | 611 animací | Po kompresi zbude asi 1 MB na animaci. **Uvolní se zhruba 150 GB** |
| Hloubka i maska se po převodu vrátily bod po bodu stejné | 79 animací | Vzdálenosti i barvy masky zůstanou přesné |
| Převod s tímto nastavením, i s kontrolním čtením, trval v 16 procesech 0,94 s na animaci | 62 animací | **Celá složka odhadem 6 hodin.** Musí jít zastavit a pokračovat |
| 16 procesů si vzalo asi 7 GB paměti, volných zbylo 12 z 34 GB | stejný běh | 16 procesů počítač zvládne |
| Čtyři JXL se dekódují 0,43 s, tři PNG 0,06 s (v jednom vlákně) | 17 animací | Přepínání komprimovaných animací bude o něco pomalejší |
| 29 animací (asi 5 %) nemá `render-photo.png` | 611 animací | Přeskočí se a zůstanou beze změny |
| Obrázky má vždy jen jeden snímek animace | 611 animací | Komprese přesto zvládne i víc snímků |
| Ve frontě promptů právě čeká 1035 úloh, které čtou `render.png` | celá fronta | Animace s čekajícím promptem se nesmí komprimovat |

## Kroky

### 1. Čtení JXL v aplikaci

`core/library.py`, `core/image_cache.py`, `core/jxl.py`, `core/resolution.py`

- `.jxl` přibude mezi přípony obrázků.
- Qt formát JXL neumí, proto ho bude číst knihovna `imagecodecs`, kterou už projekt má. Rozměr se přečte jen z hlavičky, bez dekódování.
- **Ověření:** test, že hloubka z JXL dá stejné vzdálenosti jako z PNG, že rozměr z hlavičky sedí a že poškozený soubor aplikaci nezastaví.

### 2. Úsilí a počet procesů

`core/jxl.py`, `core/export.py`

- Úsilí **ztrátových** obrázků (`render-photo.jxl`, `render.jxl`) se zvýší z 5 na maximálních **10**. Kvalita 90 % se nemění.
- Úsilí **bezztrátových** (`render.z.jxl`, `mask.jxl`) zůstane **7** jako dnes.
- Místo nejvýš 8 procesů jich poběží nejvýš **16**. Dál platí, že se použije jen polovina logických procesorů, na slabším počítači jich tedy bude méně.
- Obojí platí pro kompresi i export, protože používají stejné funkce.

| Průměr na animaci | Úsilí 5 (dnes) | **Úsilí 10** |
|---|---|---|
| `render-photo.jxl` | 301 kB, 0,4 s | **291 kB, 3,6 s** |
| `render.jxl` | 132 kB, 0,4 s | **125 kB, 3,4 s** |

Měřeno na 5 animacích. Na celé složce to ušetří asi 0,4 GB.

- **Ověření:** testy, že ztrátové obrázky dostanou úsilí 10 a bezztrátové 7 a že bezztrátové zůstanou bod po bodu stejné. Upravit komentáře v `jxl.py` a časy a počet procesů v `README.md`.

### 3. Vrstvy a funkce nad komprimovanou animací

`core/layer_presets.py`, `core/frame_mask.py`, `ui/main_window.py`, `tagging.py`

- Fotka, render a hloubka se budou hledat pod oběma jmény (`.png` i `.jxl`). Výchozí pořadí a viditelnost podle tabulky nahoře.
- Beze změny poběží Cycle, Auto Focus, vzdálenost pod kurzorem, klíčové body i obdélníky. **M** ukáže uloženou masku.
- Tagování vezme obrys letadla z masky. U 83 zkoušených snímků byl shodný s `render_aircraft.png`.
- **Ověření:** testy pořadí vrstev, Cycle a M pro obě podoby. Na vzorku porovnat posun letadla, který měří tagování, před kompresí a po ní.

### 4. Jádro komprese

nový `core/compress.py`

Pro každou animaci:

1. Bez `render-photo.png` animaci vždy přeskočit, nic v ní neměnit a zapsat to do souhrnu. Stejně tak, když některému snímku s obrázky chybí fotka, render, hloubka, `scene.json` nebo obrázky letadel.
2. Přeskočit animaci s promptem ve frontě (`to_process` i `in_progress`).
3. Vytvořit čtyři JXL pod dočasnými jmény. Menší fotka se doplní na plný rozměr stejně jako dnes při exportu a do obrázků se zapíšou autorská práva. Díky tomu je export může jen zkopírovat.
4. Soubory znovu přečíst. Bezztrátové musí být shodné s originálem, ztrátové musí mít správný rozměr.
5. Přejmenovat je na konečná jména a zapsat malý `compressed.json`. Je v něm, které letadlo má kterou barvu a kde je vidět (potřebuje to index exportu), a zároveň označuje hotový převod.
6. **Teprve potom smazat PNG** v tomto snímku.

Po pádu nebo zastavení se dá spustit znovu: bez `compressed.json` se převod udělá celý, s ním se jen domažou zbylá PNG. Pracuje až 16 procesů.

- **Ověření:** testy, že animace bez `render-photo.png` zůstane beze změny, že při chybě zápisu, plném disku, neshodě a zastavení nezmizí žádné PNG, a že opakované spuštění práci dokončí.

### 5. Okno a tlačítko Compress

nový `ui/compress_dialog.py`, `ui/animation_panel.py`, `ui/main_window.py`

```
┌ Compress ────────────────────────────────────────┐
│ render-photo.png   [Lossy    ] [90 %]   zašedlé  │
│ render.png         [Lossy    ] [90 %]   zašedlé  │
│ render.z.png       [Lossless ] [90 %]   zašedlé  │
│ Mask               [Lossless ] [90 %]   zašedlé  │
│ [x] File render-photo.png must exist    zašedlé  │
│ Animations   From [1]  To [24423]                │
│ 24423 animations to compress. Free space: 82 GB  │
│                            [Compress]  [Cancel]  │
└──────────────────────────────────────────────────┘
```

- Stejné jako Export, jen bez řádku Folder. Rozsah From–To jde po aktuálně vyfiltrovaném seznamu.
- Checkbox **File render-photo.png must exist** je vždy zaškrtnutý a jen pro čtení. Říká, že se animace bez fotky nepřevádějí. V závěrečném souhrnu bude jejich počet.
- Před spuštěním se okno zeptá, protože PNG se mažou natrvalo, mimo Koš.
- Průběh s odhadem zbývajícího času, Stop a závěrečný souhrn (Stop dokončí rozdělané animace, tedy asi 15 sekund): kolik je hotovo, kolik už komprimovaných bylo a co se přeskočilo a proč.
- Potřebuje složku modelů stejně jako Export, protože barvy masky závisí na vzdálenosti letadel.
- Tlačítko Reload zmizí i se skokem na stránku 1. **Ctrl+R a File → Reload zůstanou.** Text „Press Reload“ v Auto Approve se upraví.
- Po dokončení se otevřená animace načte znovu.
- **Ověření:** testy okna (zašedlé volby, checkbox nejde odškrtnout, rozsah, potvrzení, Stop) a ruční zkouška na kopii několika animací.

### 6. Export

`core/export.py`, `ui/export_dialog.py`

- Volby komprese budou vidět, ale zašedlé: fotka 90 %, hloubka a maska bezztrátově. Přestanou se ukládat do nastavení a zmizí varování o ztrátové hloubce, které už nemůže nastat.
- U komprimované animace se `render-photo.jxl`, `render.z.jxl` a `mask.jxl` zkopírují. `render.jxl` se neexportuje, dataset zůstává stejný.
- Animace s PNG export převádí se stejným úsilím a v 16 procesech jako komprese. Fotka potrvá déle, procesů bude dvakrát víc, takže čas odhaduji zhruba jako dnes (asi 10 minut na 1000 animací). Změřím ho a doplním do `README.md`.
- **Ověření:** stejná animace vyexportovaná před kompresí a po ní musí dát shodné soubory i stejný záznam v indexu.

### 7. Dokumentace a kontroly

- `README.md` (tlačítko, komprese, vrstvy, export) a `CLAUDE.md` (kde smí být jména nových souborů).
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`. Webový prohlížeč se nemění.
- První ostré spuštění jen na malém rozsahu, například From 1 To 20, a prohlédnout výsledek.

Kroky jdou po sobě: 1 až 3 musí být hotové dřív, než komprese smaže první PNG.

## Rizika

| Riziko | Co s ním |
|---|---|
| **Smazání je nevratné.** Zmizí i `render_scene.png`, `render_aircraft.png`, obrázky jednotlivých letadel a jejich hloubky, a render zůstane jen ztrátový | Potvrzení, kontrola převodu před smazáním, první běh na malém vzorku |
| Pro komprimovanou animaci už nepůjde nechat vyrobit novou fotku: prompt z fronty potřebuje `render.png`, a ten bude smazaný | Aplikace u S a Add napíše, že je animace komprimovaná. Novou fotku je potřeba udělat před kompresí |
| Ctrl+mezerník nemá u komprimované animace co přepínat, `render_aircraft.png` je smazaný | Aplikace to napíše, obrys letadla ukáže M |
| PNG může číst i jiný program | Ve zdrojích `airplane-models-custom-engine` jsem prošel jen část souborů. Komprimovaná složka už nebude úplný výstup rendereru |
| Komprese celé složky poběží asi 6 hodin a vytíží polovinu procesorů | Jde zastavit a pokračovat, dá se pustit po částech přes From–To |
| Odhad času je z malého vzorku | Upřesní se při prvním běhu |

## Předpoklady

- „Zamražené“ v nahrávce čtu jako zašedlé, tedy viditelné, ale neměnné.
- Komprimuje se vše, co je ve filtru a rozsahu, bez ohledu na schválení nebo koš.
- Mažou se jen PNG. Případné JPG, `scene.json`, tagy a ručně posunuté body zůstanou.

## Rozhodnutí

1. **Mažou se jen PNG.** Soubory `*.z.json` (odhadem 16 GB) zůstanou.
2. **Maximální úsilí mají jen ztrátové obrázky** (`render-photo.jxl` a `render.jxl`, úsilí 10). Hloubka a maska jsou bezztrátové a zůstávají na 7.
3. **16 procesů** místo 8, pro kompresi i export.
4. **Bez `render-photo.png` se animace nepřevádí.** V okně to říká zaškrtnutý checkbox jen pro čtení.
5. **Po kompresi už z animace nepůjde vyrobit nová fotka**, protože `render.png` bude smazaný.

Žádná otázka nezůstává otevřená.

## Doplněno při programování

- **Export vyžaduje tag.** Animaci, jejíž exportovaný snímek nemá žádný tag, export vynechá a v souhrnu i v logu napíše „no tag in …“. V okně je k tomu checkbox **Animation must have at least one tag**, jen pro čtení.
- **Metadata:** všechny JXL z komprese i exportu mají jen copyright `www.pilandrome.com` a licenci CC0 1.0 Universal s odkazem, nic dalšího.
- **PNG novější než hotová komprese se nesmaže**, například dodatečně vyrobená fotka. Souhrn ji vypíše.
- **Oprava pádu** (`ui/garbage.py`): Python občas uklízel paměť v pracovním vlákně, zatímco se rušilo okno, a aplikace mohla spadnout. Chyba tu byla už dřív. Uklízí teď jen hlavní vlákno.
- Zkouška na kopiích 30 skutečných animací: export před kompresí a po ní dal shodné soubory i indexy.
