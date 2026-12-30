# Lembitu tn 1b ja Väike kaar 41: hoonestus ja insolatsioon

Tartu detailplaneeringu DP-25-003 võimaliku hoonestusmahu 3D vaade ja naabrite otsese päikese arvutus.
Ava `dashboard.html` brauseris. Aluskaart ja kirjatüüp laaditakse võrgust, kõik muu on failis kaasas.

**Hoonestus on hüpoteetiline näidis.** Planeeringulahendust veel ei ole; tulemus ei asenda insolatsioonianalüüsi.

> **In English.** Interactive 3D screening of how the housing allowed by Tartu detailed plan DP-25-003 could shade its
> neighbours, with movable hypothetical buildings, the adjacent mill's planned silos (DP-18-017), and that plan's noise
> maps next to an independent ISO 9613-2 calculation. The building layout is invented, windows and flat use are unknown,
> and one noise map misses the agreement criterion (reported as a warning). The example layout is checked on every day of the
> guideline period (22 April to 22 August): no point exceeds the limit on 22 April, but 2 points on 2 buildings do on at least one
> day (31 point-days; 34 with the literal 150 and 180 minute thresholds). The worst building positions are the worst a search
> found, not proven maxima. Moving a building to one of them keeps the 8 m gap to the other buildings: if the spot is too close, the
> view uses the worst spot that keeps the gap and says so. The noise maps are tied to building outlines with an RMS error below
> 0.3 m (largest single residual 1.24 m). The report does not say how many of the bucket elevator's 14 daytime hours fall in the
> evening (+5 dB); the calculation assumes 3.5 h, while 2 or 4 h would make daytime levels at most 0.7 dB quieter or 0.2 dB louder. Mean differences from
> the report's maps use the midpoint of each 5 dB band. Not a sunlight or noise assessment.

## Mida vaates teha saab

- Kuupäeva ja kellaaja liugur, kuus arvestuspäeva, päeva läbimängimine.
- Violetse hoone lohistamine, pööramine, korruste muutmine (3–8), mõõdud, lisamine, eemaldamine, tagasivõtt.
- Naabri valimine: tunnid enne ja pärast, korruste kaupa, aasta päikesekalender, piiriületused juhendi kogu perioodil, otsingu leitud halvim hoone asukoht (avaldatud 22. aprilli kohta, muul kuupäeval arvutab vaade ise), kõigi hoonete halvim paigutus (ligikaudne).
- „Vii … sinna” viib hoone leitud halvimasse kohta. Kui see on mõnele teisele hoonele lähemal kui 8 m, läheb hoone halvimasse kohta, mis vahet hoiab, ja vaade ütleb, mis juhtus. Täpselt leitud kohta saab hoone viia siis, kui „Hoia hooned lubatud alas” on välja lülitatud.
- „Hooned” → „Väike kaar 33 uued viljamahutid”: lülita planeeringu DP-18-017 neli 35 m mahutit sisse või välja. Vaikimisi on need juba ehitatud ja vari on võrdluse mõlemal poolel.
- „Hooned” → „Väike kaar 33 uued hooned”: laohoone ja veski laiendus suurimas lubatud mahus. Välja lülitades tulevad tagasi kaks vana ladu ja hoonestusala on lao ümber väiksem.
- „Müra”: Tartu Milli müra planeeringu DP-18-017 mürahinnangust. Aruande kaardid, sõltumatu 3D kontrollarvutus (kaart valitud kõrgusel, tase seintel korruste kaupa, piirväärtuse kest ruumis), nende erinevus ning raudtee- ja liiklusmüra väljavõte. Arvutus reageerib hoonete nihutamisele.
- „Kihid”: päikesetunnid maapinnal, ortofoto, kihtide lülitid.

## Uuesti arvutamine

Vaja on Python 3.13. Projekt on tehtud OpenMapStacki versiooniga 0.7.0, mida PyPI-s veel ei ole; `requirements.txt` viitab täpsele versioonile.

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
openmapstack run project.yaml
openmapstack verify project.yaml --rerun
python -m unittest discover -s tests
```

Testid võrdlevad Pythoni ja brauseri arvutustuumi juhtudel, mille vastust saab käsitsi kontrollida (osa neist vajab Node.js-i).
Kalendrit ja nuppu „Vii … sinna” kontrollivad testid avatud lehel Chromiumis; kui seda ei ole, jäävad need testid vahele.
Juhtumid, mille vastus sõltub hoonete asukohast, kasutavad kindlat paigutust `tests/fixtures/example-layout.geojson`, seega töötavad testid ka sinu enda paigutusega.
Kaks testi käivitavad arvutuse ajutises koopias teise paigutusega; kumbki kestab umbes minuti.
Lisaks jookseb arvutus ühe korra algusest lõpuni üheksa hoonega paigutusel, kus ühe hoone tunnus on sama mis naabri ETAK-i tunnus; see kestab umbes kaks minutit.

Oma paigutuse avaldamiseks: vaates „Hooned” → „Kopeeri paigutus (GeoJSON)”, salvesta faili
`data/overrides/planned-buildings.geojson` ja käivita arvutus uuesti käsuga `python pipeline.py` (`openmapstack run` ei alusta, kui mõni
sisendfail on pärast viimast arvutust muutunud). Iga hoone tunnus (`id`) peab olema failis üks kord; muidu arvutus peatub ja ütleb,
milline tunnus kordub.

## Failid

| Fail | Sisu |
|---|---|
| `project.yaml` | allikad koos räsidega, eeldused, sammud, kontrollid |
| `pipeline.py`, `solar.py`, `noise.py` | arvutuskäik, insolatsiooni reeglid, mürakaartide lugemine ja ISO 9613-2 kontrollarvutus |
| `web/` | 3D vaate mall, brauseri arvutustuumad (`engine.js`, `noise.js`), three.js 0.187.0 (MIT) |
| `tests/` | päikesereeglite ja müratõkete testid mõlema arvutustuuma jaoks |
| `data/source/` | väljavõtted Maa- ja Ruumiameti ning Tartu linna andmetest. Planeeringuala vastusest (`plan_area.esri.json`) on eemaldatud väli `Korraldaja` (ametniku nimi). Kuidas iga väljavõte tehti (päring, lõige, laserpunktide mediaan), on failis `project.yaml` |
| `data/source/dp-18-017/` | ainult need mürahinnangu ja KSH aruande leheküljed, millelt arvutus kaarte loeb (metaandmed eemaldatud). Terved failid, põhijoonis ja seletuskiri repos ei ole, sest neis on kontaktisikute andmed; nende SHA-256 räsid on failis `project.yaml`. Lehekülgede taaskasutuse tingimusi ei ole kontrollitud |
| `data/derived/period_over_limit.csv` | juhendi kogu periood 22.04–22.08: iga vaatluspunkt ja päev, mil näidispaigutus viib punkti üle juhendi piiri |
| `data/overrides/planned-buildings.geojson` | hüpoteetilised hooned |
| `data/overrides/existing-structures.geojson` | Tartu Milli elevaator, neli 18 m mahutit, katusealune ja vastuvõtuhoone (ETAK-i kontuur, kõrgus 2024. aasta laserpunktidest) |
| `data/overrides/dp-18-017-silos.geojson` | neli uut viljamahutit põhijooniselt: läbimõõt 18 m, tipp abs 98,0 m |
| `data/overrides/dp-18-017-volumes.geojson` | laohoone, veski laienduse ja vastuvõtuhoone suurimad lubatud mahud samalt jooniselt; `replaces` loetleb lammutatavad laod |
| `data/overrides/dp-18-017-noise-sources.geojson`, `…-noise-measurements.geojson` | müraallikad mürahinnangu tabelist 8 ja mõõtepunktid |
| `data/derived/noise_*.csv`, `noise_*.parquet` | müratasemed fassaadidel, võrdlus aruandega, aruande müratsoonid ja allikad |
| `data/derived/background_effect.csv` | sama näidispaigutuse mõju kolmel taustal: täna, koos mahutitega, koos kogu Väike kaar 33 planeeringuga |
| `data/derived/`, `findings.md`, `validation/`, `runs/` | tulemused ja kontrollid |

three.js fail on kokku pandud käsuga `esbuild three-entry.js --bundle --minify --format=iife --global-name=THREE`
(three 0.187.0, esbuild 0.25.10).

## Meetod ja piirid

Reeglid pärinevad juhendist „Ruumi otsese päikesevalguse (insolatsiooni) kestuse arvutamise juhend” (2020): päike loeb alates
6° kõrguselt ja vähemalt 10° nurga all fassaadiga; piisav on 2,5 h katkematult või 3 h kokku; olemasolevas eluruumis ei tohi
kestus väheneda üle 50%. Akende ja tubade asukoht ega korterite kasutus ei ole teada, seega loetakse punkte fassaadil iga u 6 m järel.
Juhendi ja Tartu Linnavalitsuse korralduse nr 805 faile repos ei ole; nende aadress ja SHA-256 on failis `project.yaml`
(allikad `insolation_guideline` ja `dp_25_003_order`).

Juhendi nõue kehtib 22. aprillist 22. augustini ja arvestuse ühik on päev. Näidispaigutus on arvutatud selle perioodi iga päeva kohta
(123 päeva): 22. aprillil ei lähe ükski punkt üle piiri, kuid kogu perioodil läheb vähemalt ühel päeval üle piiri 2 punkti 2 hoonel
(Väike kaar 78 neljal ja Väike kaar 33/1 27 päeval, kokku 31 punkti-päeva, vt `data/derived/period_over_limit.csv`). Väike kaar 33/1 on
DP-18-017 järgi veski büroohoone; arvutus loeb selle naabriks, sest ETAK-is on see elu- või ühiskondlik hoone. Arvutuse läved on 145 ja
175 minutit (juhendi täpsus ±5 minutit on maha arvatud); täpselt 150 ja 180 minuti lävedega oleks samad 2 punkti üle piiri 34 punkti-päeval.
Vaate avaldatud kuupäev on 22. aprill.
Halvima asukoha otsing ning Väike kaar 33 ja taustade piiriületused on arvutatud ainult 22. aprilli kohta.

Halvima asukoha otsing käib 8 m ja 15° võrgus, täpsustub 1 m ja 2,5° sammuni ning arvestab kiiruse pärast ainult ajahetki, mida kogu
hoonestusala täis ehitamine varjaks; leitud kohtade tulemus arvutatakse lõpuks uuesti kõigi ajahetkedega. Tulemus on halvim koht,
mille otsing leidis: otsing võib halvema lubatud koha vahele jätta. Arvutuskäik ja vaade kasutavad sama hoonestusala testi, sama
maapinna kõrgust (ka näidispaigutuse hoonetele, nii et nihutatud ja tagasi toodud hoone annab sama tulemuse) ja sama otsinguvõrku; vaade arvutab
avamisel kõik avaldatud halvimad asukohad ise uuesti ja võrdleb neid tabeliga, test `tests/test_rules.py` teeb sama Node.js-is.
Väike kaar 33 uued hooned on suurimas lubatud mahus, tegelikud võivad tulla väiksemad. Büroohooned on praegusel kujul (lubatud on kuni 12 m) ja transportööre mudelis ei ole.
Kõrgusväli loeb hoone enda varikatuse kinniseks, seetõttu võib varikatuse all oleva fassaadipunkti tulemus erineda (nt Lembitu tn 6a).
Täielik eelduste loend on failis `project.yaml` ja vaate osas „Allikad”.

### Müra

Aruande kaardid on loetud otse PDF-i vektoritest ja seotud ETAK-i hoonetega: ruutkeskmine viga (RMS) on
igal kaardil alla 0,3 m, suurim üksiku hoone jääkviga 1,24 m. Kontrollarvutus järgib standardit
ISO 9613-2 500 Hz juures, sest aruanne avaldab ainult A-korrigeeritud helivõimsuse. Arvestatud on hajumine, õhk, maapind, tõkked üle
katuste ja esimest järku peegeldused. Kontroll `noise_model_matches_report` on hoiatusega: joonis 7 (öö, kuivatita) ei täida seatud
85% tingimust ja raudtee pool erineb arvutus aruandest (kuivatiga u 6 dB valjem, kuivatita u 9 dB vaiksem). Heli, mis läheb
takistustest külgedelt mööda, arvutus ei arvesta. Võrdlus ja vaate erinevuse kaart klassivad arvutatud taset samamoodi: ümardamata
tase 5 dB klassi. Iga joonis võrdleb ainult lahtreid, kus aruanne klassi annab (joonis 7: 5 751 lahtrit 7 727-st), seega on osakaalud
eri pindadelt; vaate paneel näitab iga joonise juures tingimust ja katvust. Leevendusmeetmete 18 dB on täienduse joonise 1 lugemine,
mitte arvutuskäigu kalibreering. Keskmised vahed aruande kaardiga, ka raudtee pool, on arvutatud aruande
iga 5 dB klassi keskpaiga suhtes. Aruanne ei ütle, mitu kopp-elevaatori 14 päevasest töötunnist jääb õhtusse (19–23, +5 dB); arvutus jagab
need ühtlaselt, õhtusse 3,5 h. Kui õhtusse jääks 2 h, oleks päevane tase kuni 0,7 dB vaiksem, ja kui 4 h, kuni 0,2 dB valjem (näidishoonetel
on muutus kuni 0,1 dB). Brauseri ja Pythoni müraarvutus kasutavad samu allikaid, seinu ja kõrgusi täpsusega, mille juures
kõik avaldatud 0,1 dB tasemed on mõlemas samad (test `tests/test_rules.py`). Tulemus on suurusjärk, mitte normi täitmise tõend, ja
raudteemüra selles ei ole.
