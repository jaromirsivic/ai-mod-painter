# Implementační plán 30: Auto Approve ve dvou krocích

Zdroj: zpráva v chatu z 2026-12-28, navazuje na plán 26.
Stav: **schválený a hotový 2026-12-28**, necommitnutý.

## Cíl

1. Auto Approve nejdřív jen spočítá, kolik animací by schválil a kolik označil ke smazání. **Nic přitom nezapíše.**
2. Uživatel může změnit limity a hned vidí nové počty.
3. Teprve po potvrzení se zapíšou příznaky a vytvoří prompty.

„Filtrem“ rozumím limity v dialogu Auto Approve. Filtr seznamu animací (tlačítko **Filter**) jde změnit po **Cancel**,
protože ten nic nezapíše.

## Jak to bude vypadat

Po otevření se animace samy začnou proměřovat, limity už jde měnit:

```text
Small aircraft up to   [256 px] x [256 px] must be entirely inside
Overflow at most       [20 %] of the rectangle of a larger one
Max overflow           top [1000 px] right [1000 px] bottom [1000 px] left [1000 px]

Checking 312 / 806
[##########----------------]
                                       [Approve and mark]  [Cancel]
                                         (zašedlé)
```

Po proměření se ukáže výsledek a při každé změně limitu se přepočítá:

```text
Nothing is changed yet.
+--------------------------------------------------+
| Will be approved: 613                            |
| Will be marked for deletion: 189                 |
| Cannot be judged, stay gray: 4                   |
|                                                  |
| Marked because no aircraft is in the image: ...  |
| Not judged: ...                                  |
+--------------------------------------------------+
                      [Approve 613, mark 189]  [Cancel]
```

Po potvrzení následuje to, co dnes: progress bar se **Stop**, závěrečný souhrn a **Close**.

| Kdy | Cancel, Stop, Esc nebo křížek |
|---|---|
| Během proměřování | zavře okno, nic se nezapíše |
| Nad výsledkem | zavře okno, nic se nezapíše |
| Během zápisu | dokončí rozdělanou animaci, hotová rozhodnutí zůstanou (jako dnes) |

## Proč se nemusí proměřovat znovu

Pomalé je čtení souborů a výpočet obdélníků letadel (806 animací trvalo podle plánu 26 asi 9 s). Obdélníky na limitech
nezávisí. Stačí je tedy spočítat jednou a po změně limitu je jen znovu porovnat. Proto také proměřování může začít hned
po otevření a není k němu potřeba další tlačítko.

## Kroky

### 1. Rozdělit rozhodování a zápis

- **Kde:** `core/auto_approve.py`. `AutoApprover` dnes v `_decide` animaci změří, posoudí i zapíše najednou.
- **Měření:** pro každou šedou animaci vrátí snímek, velikost obrázku a obdélníky, nebo důvod, proč ji nejde posoudit.
  Nic nezapisuje a jde zastavit.
- **Posouzení:** čistá funkce z měření a limitů vrátí, které animace projdou a které ne. Pravidla (`judge`,
  `problem_of`) se nemění.
- **Zápis:** dostane hotová rozhodnutí a udělá to, co dnes: příznak, prompta, odebrání staré prompty. Animaci, o které
  mezitím někdo rozhodl, přeskočí a uvede v souhrnu.
- **Ověření:** testy, že měření nezmění žádný soubor ve složce animací ani ve frontě, že jiné limity dají ze stejného
  měření jiný výsledek, že zápis odpovídá náhledu a že se přeskočí animace rozhodnutá mezi oběma kroky.

### 2. Dialog

- **Kde:** `ui/auto_approve_dialog.py`, `ui/main_window.py`.
- **Co:** tři stavy (proměřování, výsledek, zápis) podle nákresů výše. Měření i zápis běží ve vlákně jako dnes.
- Potvrzovací tlačítko je zašedlé během proměřování a když není o čem rozhodnout. Při zápisu jsou zašedlé limity.
- **Enter v poli s číslem nesmí nic potvrdit.** Dnes spouští výchozí tlačítko, nově by tak omylem zapsal stovky
  rozhodnutí. Potvrzovací tlačítko proto nebude výchozí.
- Limity se uloží do nastavení až při potvrzení. Cancel nechá ty minulé.
- **Ověření:** testy počtů před zápisem a po něm, přepočtu po změně limitu, Cancel v obou prvních stavech (žádný příznak
  ani prompta), Enter v poli, Stop během zápisu a více stránek seznamu.

### 3. Dokumentace a kontroly

- `README.md`: kapitola Auto Approve. Úvodní komentáře obou modulů.
- `uv run ruff check`, `uv run ruff format --check`, `uv run pytest`.
- Zkouška na kopii několika desítek animací s vlastní složkou fronty: po náhledu a Cancel se nezmění žádný soubor, po
  potvrzení sedí počty se souhrnem.

## Předpoklady

- Že animace projde, ale nepůjde pro ni vytvořit prompta, řekne až závěrečný souhrn, jako dnes.
- Náhled ukazuje počty a jména jen u animací bez letadla a neposouzených. Seznam všech, které by se označily, v něm není.

## Rizika

- **Náhled platí pro stav při proměření.** Když mezi náhledem a potvrzením jiný program změní scénu nebo body, použije se
  původní měření. Dialog je modální, takže v aplikaci samotné se to stát nemůže.

## Zkouška hotového

Na kopii 80 animací z `render_new` (rozhodnutí v kopii smazána), se skutečnými modely, vlastní frontou a nastavením:

- Náhled byl hotový za 0,6 s: 72 schválit, 8 ke smazání. Změna Overflow z 20 na 5 % dala hned 67 a 13.
- Po Cancel se v kopii nezměnil žádný soubor a fronta nevznikla.
- S Overflow 30 % ukazovalo tlačítko 73 a 7. Po potvrzení bylo stejně na disku a ve frontě 73 prompt.
- Originály se nezměnily.
