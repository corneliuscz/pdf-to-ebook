# Plán: vědecké publikace se vzorci v pdf-to-ebook

26. 12. 2026

## Stav realizace

Všechny tři kroky jsou naprogramované, a to v jednom pull requestu. Zbytek dokumentu je původní plán. Od něj se výsledek liší takto:

- **EPUB je jeden a má obojí.** Čtečka, která umí MathML, ukáže skutečné vzorce; ostatní ukážou obrázek. Přepíná to `assets/math.css`. Volba `math: "image"` proto není potřeba.
- **MOBI má vlastní ostré obrázky.** Calibre převádí PNG na GIF s málo odstíny, vzorce proto jdou do MOBI jako JPEG ve vysokém rozlišení. Kostičky na snímcích z čtečky ebook-catalog ale dělala čtečka: obrázky zmenšuje bez vyhlazení, ať jsou v jakémkoli formátu.
- **Dlouhé vzorce se dělí na řádky**, v obrázcích i v MathML: nejdřív za čárkou, potom před rovnítkem, před plus a minus a mezi závorkami součinu.
- **SVG se nepoužívá.** Novější část MOBI (KF8) ho podporuje, ale některé čtečky v telefonu vzorce v SVG nezobrazí.
- **Písmo STIX Two Math** je přibalené v knihách s MathML, protože telefony s Androidem matematické písmo nemají.
- **Zlomky a odmocniny uvnitř věty** jsou v EPUB v MathML; čtečky bez něj a MOBI je ukážou v řádku, například (a+b)/c nebo √(x).
- **Čísla nad řádkem v článku** vedou do bibliografie, když článek takto cituje.

Vyzkoušeno 26. 12. 2026:

| Publikace | Co se na ní zkoušelo |
| --- | --- |
| Adam (arXiv 1412.6980) | Jeden sloupec, 51 vzorců na samostatném řádku, 19 z nich přepsaných do MathML |
| Attention Is All You Need (arXiv 1706.03762) | Jeden sloupec, všech 6 vzorců přepsaných |
| LIGO, první detekce gravitačních vln (arXiv 1602.03837) | Dvousloupcový článek z časopisu, fonty bez správné mapy znaků |
| ResNet (arXiv 1512.03385) | Dva sloupce, tabulky a obrázky |
| Perelman (arXiv math/0211159) | Hustá matematika, zlomkové čáry uložené jako obrázky |
| Hardy a Boole (Project Gutenberg) | Ukázky ze dvou učebnic matematiky; u Hardyho přepsaných 138 vzorců |

Článek Adam a Attention prošly celou kontrolou: epubcheck bez chyb, v MOBI nechybí žádný znak ani obrázek. Na 40 stranách Hardyho zbyly z 299 falešných odkazů na poznámky 4. Kniha bez vzorců vychází stejně jako dřív.

Nevyzkoušeno: skutečný Kindle, čtečky v telefonu, PDF z Wordu, Windows a macOS.

## Doporučení

Skill má každý vzorec nejdřív spolehlivě najít a vložit jako obrázek z PDF, teprve potom ho přepisovat na skutečnou matematiku (MathML). Práce se dělí na tři pull requesty a už po prvním budou vzorce na samostatném řádku v EPUB i MOBI vypadat jako v tisku.

- **EPUB:** MathML, tedy vzorce, které se zvětšují s písmem a přizpůsobí se tmavému režimu. Co nejde ověřit, zůstane obrázkem.
- **MOBI:** vždy obrázky, protože starší část souboru MOBI vzorce v MathML zahodí.
- **Přepis vzorců:** dělá Claude z výřezu stránky, bez instalace dalšího modelu.
- **Mimo rozsah:** naskenované články bez textové vrstvy a přepis všech vzorců v celých učebnicích.

## Kde skill na vzorcích selže dnes

Skill dnes vzorce rozsype na běžný text a jeho kontrola písmen to nepozná. Vyzkoušeno 26. 12. 2026 na verzi z `main` se dvěma vzorky: krátkým dvousloupcovým článkem, který byl pro test vysázen v LaTeXu, a 40 stranami učebnice [A Course of Pure Mathematics](https://www.gutenberg.org/files/38769/38769-pdf.pdf).

| Co se stane | Příklad z testu | Příčina |
| --- | --- | --- |
| Zlomky, integrály a matice se rozpadnou na řádky | Z matice zbylo `�˙x� �0 ��x� 1 = (4) ˙y −ω2 −2γ y` | Vzorec se čte jako řádky textu |
| Exponent se bere jako číslo poznámky | 299 hlášení `NOTE REF without note` na 40 stranách. Má-li kapitola poznámku 2, z x² vznikne odkaz na ni | Každé malé číslo nad řádkem je odkaz |
| Indexy klesnou do běžného řádku | x₀ vyjde jako `x0` | Skill zná jen horní index |
| Kontrola nic nehlásí | Písmena v PDF i EPUB: 1931 a 1931, rozdíl 0 | Počítají se znaky, ne jejich poloha |
| Hlavička článku se rozpadne | Autoři skončili jako dvě kapitoly, `B. Sample` uprostřed textu | `init` počítá s knihou, ne s článkem |

Pořadí dvou sloupců textu přitom na testovacím článku vyšlo až na nadpisy a tabulku správně.

## Navržené řešení

### Jak se vzorec najde

Vzorce prozradí matematické fonty v PDF (například CMMI, CMSY, CMEX) a poloha znaků. Zkušební detektor prošel 587 stran za 6,5 sekundy. Na čtyřech očima zkontrolovaných stranách našel 17 z 22 vzorců na samostatném řádku a 4krát označil něco navíc. Jako základ to stačí, ale pravidla je nutné doladit a výsledek vždy ukázat ke kontrole.

### Jak se vzorec zapíše

| Druh vzorce | EPUB | MOBI |
| --- | --- | --- |
| Jednoduchý v textu (x₀², α, λ ≥ 1) | Text s kurzívou a horním či dolním indexem | Stejně |
| Složitější v textu (zlomek, odmocnina) | MathML | Zápis do řádku, například (a+b)/c |
| Na samostatném řádku | MathML, jinak obrázek | Obrázek s přepisem v popisu |
| Číslo rovnice | Text a cíl odkazu | Stejně |

Obrázek uvnitř věty se nepoužije, protože některé čtečky roztáhnou každý obrázek na šířku sloupce.

### Co umějí čtečky

| Čtečka | MathML | Zdroj |
| --- | --- | --- |
| Kobo, včetně zařízení s e-inkem | Ano | [Specifikace Kobo](https://github.com/kobolabs/epub-spec) |
| Apple Books, Thorium, Google Play Books | Ano | [Testy W3C](https://w3c.github.io/epub-tests/epub33/results) |
| Tolino (webová čtečka) | Ne | [Testy W3C](https://w3c.github.io/epub-tests/epub33/results) |
| Kindle, knihy s Enhanced Typesetting | Ano | [Nápověda Amazonu](https://kdp.amazon.com/en_US/help/topic/G202087570) |
| Kindle, soubor MOBI z Calibre | Nespolehlivé | Vlastní test, Calibre 9.21 |
| PocketBook | Neověřeno |  |

V testu s Calibre zůstalo v novější části MOBI (KF8) všech 6 vzorců, ve starší (MOBI6) žádný. Jak KF8 zobrazí skutečný Kindle, ověřeno není. Pro čtečky bez MathML proto přibude volba `math: "image"`, která i do EPUB dá obrázky.

### Kdo vzorce přepíše

| Možnost | Výhoda | Nevýhoda |
| --- | --- | --- |
| **Claude z výřezu stránky (doporučeno)** | Nic se neinstaluje, zná okolní text | Pomalé pro tisíce vzorců |
| Místní model, například [UniMERNet](https://github.com/opendatalab/unimernet) | Hodí se na celé učebnice, licence Apache 2.0 | Váhy 441 MB až 1,3 GB, vlastní prostředí s Pythonem 3.10 |
| Hotové [HTML z arXivu](https://info.arxiv.org/about/accessible_HTML.html) | Vzorce už jsou v MathML | Jen články z arXivu; bez chyb se převede [asi 75 %](https://arxiv.org/pdf/2605.16562) |

Zkušební detektor našel v celé učebnici přes 3 300 oblastí se vzorci. U knih proto budou výchozí obrázky a přepíše se jen to, co si uživatel vybere.

## Kroky realizace

Každý pull request je použitelný sám a knihy bez vzorců po něm musí vyjít beze změny.

### PR 1: Vzorce se neztratí

1. `pdf2epub.py`: najít vzorce podle fontů a polohy, spojit jejich části včetně zlomkových čar a oddělit číslo rovnice.
2. Vzorce na samostatném řádku vložit jako obrázky. Oblasti zapsat do `math.json`, kde je lze opravit, přidat nebo zrušit.
3. Horní a dolní indexy v textu zachovat. Číslo nad řádkem brát jako poznámku jen tehdy, když nestojí za matematickým znakem.
4. `survey.py`: ukázat podíl stran se vzorci, aby bylo předem jasné, co kniha obnáší.
5. `report.txt`: vypsat počet vzorců a sporná místa. Vytvořit přehledový obrázek stran s vyznačenými vzorci.

**Hotovo, když** na testovacích vzorcích nechybí žádný vzorec na samostatném řádku a žádný exponent není odkazem na poznámku.

### PR 2: Skutečná matematika v EPUB

1. Nový příkaz `math`: uloží výřezy vzorců a Claude k nim do `math.json` doplní zápis v LaTeXu.
2. Převést LaTeX na MathML knihovnou `latex2mathml`. V testu z ní vyšly integrál, matice i odmocnina správně a epubcheck nehlásil chyby.
3. Porovnat znaky z PDF se znaky v MathML. Neshoda znamená, že vzorec zůstane obrázkem, dokud ho někdo nezkontroluje.
4. `check.py`: ukázat vedle sebe výřez z PDF a vykreslený přepis.
5. Pro MOBI sestavit samostatnou verzi s obrázky a upravit porovnání MOBI s EPUB.

**Hotovo, když** má každý přepsaný vzorec shodné znaky a prošel kontrolou očima.

### PR 3: Článek jako celek

1. `init --article`: název, autoři, pracoviště, abstrakt a klíčová slova z první strany.
2. Citace `[12]` propojit s bibliografií a zmínky rovnic, obrázků a tabulek s jejich cíli.
3. Věty, definice a důkazy oddělit od okolního textu, ale ne jako nadpisy.
4. Obrázky a tabulky přes oba sloupce zařadit za odstavec, kde sloupec končí.
5. Doplnit `SKILL.md`, `references/config.md` a `README.md` včetně nového popisu, aby se skill nabídl i na slova „převeď článek“ nebo „paper se vzorci“.

**Hotovo, když** jeden skutečný dvousloupcový článek projde celým postupem bez ručních zásahů do `out/`.

## Ověření

Testovat se bude na čtyřech druzích sazby: dvousloupcový článek, jednosloupcový článek, matematická učebnice a běžná kniha bez vzorců. Zatím nebyl vyzkoušen žádný skutečný časopisecký článek ani PDF z Wordu, kde se fonty jmenují jinak než v LaTeXu.

## Rizika

| Riziko | Jak se ošetří |
| --- | --- |
| Chybný přepis vypadá věrohodně | Porovnání znaků, náhled vedle originálu, při pochybnosti obrázek |
| Porovnání znaků nepozná prohozený čitatel a jmenovatel | Proto je povinná i kontrola očima |
| Jiné fonty nebo chybějící mapa znaků | Vlastní seznam fontů v `book.json`, ruční oblasti v `math.json` |
| Obrázky vzorců v tmavém režimu svítí | Bílé pozadí zůstane čitelné; plné řešení je MathML |

## Rozhodnutí

- **Čtečky:** MOBI se čte hlavně na Kindle Paperwhite, EPUB v telefonu v různých aplikacích. Po vyzkoušení první ukázky: v EPUB má být hlavně MathML, obrázek jen jako náhrada; v MOBI ostré obrázky.
- **Vzorové publikace:** volně dostupné články z arXivu a dvě učebnice z Project Gutenberg, viz výše.
- **Celé učebnice:** vzorce v nich zůstávají obrázky, přepisují se jen vybrané. Místní model na rozpoznání vzorců zatím přidán není.
