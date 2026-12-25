---
schema: openmapstack-findings/v1
project_id: lembitu-insolatsioon
question: Kuidas varjutab detailplaneeringu DP-25-003 võimalik hoonestusmaht naabreid
  kuupäevade ja kellaaegade kaupa ning milline hoone asukoht oleks iga naabri jaoks
  halvim?
run_id: run-20261225-173803
scope: 123 elu- või ühiskondlikku hoonet kuni 200 m kaugusel planeeringualast
validation:
  status: warning
  checks:
  - id: geometry_valid
    status: passed
  - id: crs_known
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_etak_id
    status: passed
  - id: no_null_etak_id
    status: passed
  - id: source_semantics_verified
    status: passed
  - id: source_result_complete
    status: passed
  - id: source_pins_match
    status: passed
  - id: overrides_applied
    status: passed
  - id: manifest_graph_resolves
    status: passed
  - id: view_controls_match_pipeline
    status: passed
  - id: sun_position_matches_astral
    status: passed
  - id: planned_inside_zone
    status: passed
  - id: floors_within_order
    status: passed
  - id: structures_match_laser
    status: passed
  - id: dp33_volumes_applied
    status: passed
  - id: zone_matches_background
    status: passed
  - id: silos_clear_of_zone
    status: passed
  - id: worst_within_envelope
    status: passed
  - id: worst_monotonic_in_floors
    status: passed
  - id: over_points_consistent
    status: passed
  - id: worst_inside_view_zone
    status: passed
  - id: guideline_period_covered
    status: passed
  - id: canonical_status_matches_recomputation
    status: passed
  - id: noise_maps_georeferenced
    status: passed
  - id: noise_facade_labels_read
    status: passed
  - id: bucket_evening_share_disclosed
    status: passed
  - id: noise_sources_match_map
    status: passed
  - id: noise_model_matches_report
    status: warning
  - id: noise_levels_consistent
    status: passed
  - id: hours_in_range
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:be1695aac3e251ac98b7f4eec1bf43f8c1c2afe2cc28cf1ce4b09cebdf4f8067
assumptions:
- id: A1
  statement: Kavandatavate hoonete arv (10), mõõdud, asukohad ja korruselisus on hüpoteetilised.
  rationale: Korraldus nr 805 nimetab u 10 hoonet ja 3–6 korrust (kuni 10% ehitisealusest
    pinnast kuni 8), kuid planeeringulahendust veel ei ole.
- id: A2
  statement: Korruse kõrgus on 3,5 m ja parapet 0,5 m.
  rationale: Lähteseisukohad annavad ainult korruste arvu. 3,5 m on elamu (u 3 m)
    ja büroo (u 3,6–4 m) vahepealne väärtus; vaates saab seda muuta.
- id: A3
  statement: Hoonestusala on planeeringuala ilma raudteeäärse 16 m tänavakoridorita,
    4 m servaribata ja 8 m puhvrita säilivate hoonete ning Väike kaar 33 uute mahutite
    ja hoonete ümber. Kui Väike kaar 33 uued hooned välja lülitada, jääb vana lao
    ümber puhver alles ja ala on väiksem.
  rationale: 16 m tuleneb korralduse punktist 5.7.4. Servariba ja 8 m hoonetevaheline
    kuja on tuleohutuse tavapärane lähtekoht; ametlikku hoonestusala ei ole veel määratud.
- id: A4
  statement: Planeeringuala seitse olemasolevat hoonet lammutatakse; naaberhooned
    säilivad, välja arvatud kaks vana ladu Väike kaar 33 krundil.
  rationale: Üldplaneeringu eesmärk on tööstuse väljaviimine ja ala uushoonestamine.
    Lammutamist ei ole otsustatud.
- id: A5
  statement: 'Insolatsiooni loetakse juhendi järgi: päike vähemalt 6° kõrgusel ja
    vähemalt 10° nurga all fassaadiga, ajasamm 5 minutit. Piisav on 2,5 h katkematult
    või 3 h kokku, täpsusvaru 5 minutit (arvutuse läved 145 ja 175 min; juhendi perioodi
    tulemus on avaldatud ka täpselt 150 ja 180 min lävedega); üle piiri läheb punkt,
    mis langeb alla selle või kaotab üle poole päikesest. Mõjutatud hooneks loetakse
    hoone, kus vähemalt üks punkt kaotab üle 5 minuti. Nõue kehtib 22. aprillist 22.
    augustini: näidispaigutus on arvutatud selle perioodi iga päeva kohta, halvima
    asukoha otsing ning Väike kaar 33 ja taustade piiriületused ainult 22. aprilli
    kohta.'
  rationale: Ruumi otsese päikesevalguse (insolatsiooni) kestuse arvutamise juhend,
    veebruar 2020 (allikas insolation_guideline, SHA-256 failis project.yaml), https://arhliit.ee/wp-content/uploads/2025/10/insolatsiooni_kestuse_arvutamise_juhend_16-04-2020.pdf
- id: A6
  statement: Vaatluspunktid asuvad naaberhoonete fassaadidel iga u 6 m järel, esimesel
    korrusel 1,5 m kõrgusel maapinnast ja edasi iga 3 m järel.
  rationale: Akende ja tubade tegelik paigutus ei ole avaandmetes; 1,5 m vastab 0,6
    m kõrgusele põrandale ja juhendi 0,9 m vaatluskõrgusele.
- id: A7
  statement: Naaber on ETAK-i klassi „Elu- või ühiskondlik hoone” kuuluv hoone kuni
    200 m kaugusel planeeringualast.
  rationale: ETAK ei erista elamut ühiskondlikust hoonest. Juhend on kohustuslik ainult
    eluruumidele jm nimetatud ruumidele, seega võib nimekirjas olla hooneid, millele
    nõue ei kehti.
- id: A8
  statement: Haljastust ja raudteerajatisi varju allikana ei arvestata; maapinna reljeef
    ja hoonete katusekujud on arvestatud.
  rationale: Juhend välistab haljastuse ja nõuab reljeefi arvestamist.
- id: A9
  statement: 'Väike kaar 33 planeeringu DP-18-017 neli uut viljamahutit on juba ehitatud:
    läbimõõt 18 m, tipp 35 m (abs 98,0 m), koonuskatus sama kaldega kui olemasolevatel
    mahutitel (u 28°).'
  rationale: Kasutaja eeldus, et see planeering viiakse ellu enne DP-25-003 hoonestust.
    Asukoht ja suurim kõrgus on põhijooniselt; katusekalle on mõõdetud olemasolevatelt
    mahutitelt, sest planeering annab ainult koonilise kuju. Transportööre ei ole
    mudelis.
- id: A10
  statement: Tartu Milli elevaatori silotrumlid, neli 18 m mahutit, katusealune ja
    vastuvõtuhoone on lisatud ETAK-i kontuuriga ja 2024. aasta laserpunktidest mõõdetud
    kõrgusega.
  rationale: LOD2 mudelites ja ETAK-i hoonekihis neid ei ole või puudub kõrgus. Planeeringu
    abs 100,2 m on ainult elevaatori kõrgeim harjapunkt; enamik katusest on 91–95
    m. Mahuteid ületavat u 1,5 m laiust transportöörisilda mudelis ei ole.
- id: A11
  statement: 'Väike kaar 33 planeeringu uued hooned on ehitatud suurimas lubatud mahus:
    laohoone 14 m (abs 77), veski laiendus 18, 20 ja 35 m (abs 81, 83 ja 98) ning
    vastuvõtuhoone 13 m (abs 76). Kaks vana ladu krundi loodeosas on lammutatud ja
    elevaator jääb alles.'
  rationale: Kontuur on põhijoonise planeeritud hoonealune pind, kõrgus kõrgusala
    ülempiir. Elevaatori kontuur on mahust välja lõigatud, sest seletuskiri näeb ette
    selle säilitamise. Kus praegune hoone on lubatud mahust kõrgem, kehtib praegune.
    Büroohooned (ala A, kuni 12 m) on jäetud praegusel kujul. Tegelikud hooned võivad
    tulla väiksemad, seetõttu saab mahud vaates välja lülitada.
- id: A12
  statement: 'Müra kontrollarvutus järgib ISO 9613-2: punktallikad, hajumine, õhu
    neeldumine, pehme maapind alternatiivse meetodiga, tõkked üle katuste ja esimest
    järku peegeldused, kõik 500 Hz juures A-korrigeeritud helivõimsusega.'
  rationale: Mürahinnang kasutas sama standardit, kuid avaldab ainult ühe arvu allika
    kohta. Standard lubab siis arvutada 500 Hz järgi. Hoonete külgedelt mööda kanduvat
    heli, ilmastikuparandust ja allikate suunatust ei arvestata.
- id: A13
  statement: 'Hinnatud tase arvutatakse nagu mürahinnangus: päev 07–23, õhtul 19–23
    lisandub 5 dB, elevaatoril tonaalsuse tõttu veel 5 dB. Elevaatori summuti öösel
    ei tööta, kopp-elevaator töötab päeval 14 h ja öösel 5,6 h. Aruanne ei ütle, mitu
    tundi 14-st jääb õhtusse; arvutus jagab need päevale ja õhtule ühtlaselt, õhtusse
    3,5 h. Kui õhtusse jääks 2 h, oleks päevane tase kuni 0,7 dB vaiksem, ja kui 4
    h, kuni 0,2 dB valjem, ükskõik milline on paigutus. Aruande kaart annab taseme
    5 dB klassina: keskmised vahed kaardiga, ka raudtee poole 6,4 ja −9,0 dB, on arvutatud
    klassi keskpaiga (alampiir + 2,5 dB) suhtes.'
  rationale: Mürahinnangu 201123-1-A tabel 8 ja peatükk 4. Õhtu osa on siinse arvutuse
    eeldus, sest tabel 8 annab ainult päeva ja öö töötunnid. Võimalik vahemik on 2–4
    h, sest 07–19 on 12 ja 19–23 on 4 tundi.
- id: A14
  statement: Leevendusmeetmed vähendavad kuivati väljapuhke ja kopp-elevaatori müra
    18 dB.
  rationale: 'Täiendus annab summuti ja tsementplaadi sumbuvuse sagedusribade kaupa
    (500 Hz juures 34 ja 29 dB, 125 Hz juures 6 ja 20 dB), aga mitte allikate müraspektrit,
    seega ei saa koguvähenemist otse arvutada. Väärtus on täienduse joonise 1 lugemine:
    kuivati ümbruse müratsoonide nihe ilma meetmeteta kaardi suhtes. Arvutuskäik seda
    väärtust ei kalibreeri ega kontrolli, seega on see eeldus.'
- id: A15
  statement: Kui Väike kaar 33 uued hooned on ehitatud, on katusel olevad allikad
    tõstetud 35 m veskimahu uuele katusele sama kõrgele katusepinnast, koos ekraaniga
    ja sama helivõimsusega.
  rationale: Maht katab praeguse katuse, planeering ega mürahinnang seadmete uut kohta
    ei anna.
- id: A16
  statement: Naabritele kehtib tööstusmüra II kategooria piirväärtus (päeval 60, öösel
    45 dB) ja DP-25-003 alale III kategooria oma (65 ja 50 dB). Ületamine on iga arvutatud
    tase, mis 0,1 dB täpsusega on piirväärtusest suurem; arvutuse viga see ei arvesta.
  rationale: Mürahinnangu tabel 1 (määrus nr 71); korraldus nr 805 käsitleb ala III
    kategooriana ja lähtub piirväärtustest.
warnings:
- id: W1
  severity: high
  layer: planned_buildings
  issue: hypothetical
  statement: Kavandatavad hooned on näidispaigutus, mitte planeeringulahendus.
  mitigation: Asenda asukohad võistlustöö või eskiisi järgi.
- id: W2
  severity: high
  layer: neighbours
  issue: windows_unknown
  statement: Akende ja tubade asukoht ei ole teada, seega ei asenda tulemus juhendikohast
    insolatsioonianalüüsi.
  mitigation: Mõõda kriitiliste hoonete aknad ja kontrolli kasutusotstarve ehitisregistrist.
- id: W3
  severity: medium
  layer: neighbours
  issue: building_model_age
  statement: Naabermajade mudelid on enamasti 2021. aastast, uuemad ümberehitused
    võivad puududa.
  mitigation: Kontrolli naabrite mudeleid enne otsustamist.
- id: W4
  severity: medium
  layer: planned_buildings
  issue: new_flats_not_assessed
  statement: Uute hoonete enda korterite päikest ei hinnata.
  mitigation: Hinda uusi kortereid siis, kui eskiis on olemas. Uued mahutid on lähimast
    hoonestusala servast umbes 8 m kaugusel.
- id: W5
  severity: medium
  layer: structures
  issue: dp33_maximum
  statement: Väike kaar 33 uued hooned on suurimas lubatud mahus, tegelikud võivad
    tulla väiksemad.
  mitigation: Lülita need vahelehel „Hooned” välja või asenda mahud projektiga, kui
    see on olemas.
- id: W6
  severity: high
  layer: noise_maps
  issue: not_an_assessment
  statement: Mürakiht näitab ainult Tartu Milli seadmeid. Raudtee, liikluse ja raudtee
    laadimise müra ei ole arvutuses.
  mitigation: DP-25-003 vajab eraldi mürahinnangut, mis liidab kõik allikad ja hindab
    ka kõrgemaid korruseid (korraldus nr 805, p 5.10).
- id: W7
  severity: medium
  layer: noise_levels
  issue: model_disagreement
  statement: 'Raudtee pool, kus asub DP-25-003 ala, erineb kontrollarvutus mürahinnangu
    öökaartidest: kuivatiga on see u 6 dB valjem ja ilma kuivatita u 9 dB vaiksem.
    Joonis 7 ei täida seatud võrdlustingimust.'
  mitigation: Kasuta DP-25-003 hoonete tasemeid suurusjärguna, mitte normi täitmise
    tõendina. Küsi mürahinnangu koostajalt mudeli hoonete kõrgused.
findings:
- id: naidispaigutuse-moju
  statement: '22. aprillil vähendab näidispaigutus (10 hoonet, ehitisealune 6304 m²,
    brutopind u 34200 m²) otsest päikest vähemalt ühes vaatluspunktis üle 5 minuti
    7 naaberhoonel 123-st. Suurim fassaadide keskmine kaotus päevas: Väike kaar 82
    0,4 h; Väike kaar 80 0,3 h; Väike kaar 35 0,2 h; Väike kaar 33a 0,1 h; Sakala
    tn 2 0,1 h.'
  evidence:
  - neighbours
  - neighbour_by_date
  limitations:
  - 'Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve
    tuleb kontrollida ehitisregistrist ja kohapeal.'
- id: juhendi-piiri-uletused
  statement: 'Piisav on 2,5 h katkematut või 3 h katkestustega päikest (täpsus 5 minutit).
    22. aprillil ei lange ükski vaatluspunkt, mis ilma plaanita saab piisavalt päikest,
    näidispaigutuse tõttu alla selle ega kaota üle poole. Juhendi kogu perioodil 22.
    aprillist 22. augustini, arvutatuna iga päeva kohta (123 päeva), juhtub see vähemalt
    ühel päeval 2 punktiga 2 hoonel: Väike kaar 33/1 (1/19 punkti 27 päeval 6. juunist
    8. juulini; DP-18-017 järgi on see veski büroohoone, juhend kehtib eluruumidele),
    Väike kaar 78 (1/11 punkti 4 päeval 28. maist 17. juulini), kokku 31 punkti-päeva.
    Arvutuse läved on 145 ja 175 minutit, sest juhendi täpsus ±5 minutit on maha arvatud.
    Kui lugeda lävedeks täpselt 150 ja 180 minutit, läheks perioodil üle piiri 2 punkti
    2 hoonel, kokku 34 punkti-päeva. Perioodi jooksul väheneb vähemalt ühel päeval
    3 hoonel päike veel punktides, kus seda on ka ilma plaanita alla piisava. Kui
    seal on eluruum, siis juhend vähendamist ei luba.'
  evidence:
  - neighbours
  - period_over_limit
  limitations:
  - 'Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve
    tuleb kontrollida ehitisregistrist ja kohapeal.'
- id: asukoht-voib-viia-ule-piiri
  statement: '22. aprillil viiks üks 42 × 16 m suurune 6-korruseline hoone (21,5 m)
    halvimas lubatud kohas, mille otsing leidis, üle juhendi piiri vähemalt ühe fassaadipunkti
    7 naabril: Lembitu tn 2 (10/52 punkti), Väike kaar 84 (5/35 punkti), Väike kaar
    80 (4/15 punkti), Väike kaar 82 (3/10 punkti), Väike kaar 43 (3/101 punkti), Lembitu
    tn 1e (3/42 punkti), Väike kaar 41a (2/57 punkti). 3-korruselise hoonega oleks
    selliseid naabreid 3, 4-korruselisega 3 ja 8-korruselisega 9.'
  evidence:
  - worst_positions
  limitations:
  - Iga naabri halvim koht on eri kohas ja arvutatud ühe hoonega korraga.
  - Otsing käib 8 m ja 15° sammuga ning täpsustub 1 m ja 2,5° sammuni. Kiiruse pärast
    loeb see ainult ajahetki, mida kogu hoonestusala täis ehitamine varjaks; leitud
    kohtade tulemus on arvutatud uuesti kõigi ajahetkedega. Otsing võib halvema lubatud
    koha vahele jätta, seega võib tegelik halvim mõju olla suurem.
  - Halvimat kohta on otsitud ainult 22. aprilli päikese järgi; teistel päevadel võib
    halvim koht ja selle mõju olla teine.
  - 'Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve
    tuleb kontrollida ehitisregistrist ja kohapeal.'
- id: halvim-uksikhoone-asukoht
  statement: 'Kui 42 × 16 m suurune 6-korruseline hoone (21,5 m) viia iga naabri jaoks
    halvimasse lubatud kohta, mille otsing 22. aprilli järgi leidis, on suurim fassaadide
    keskmine kaotus sel päeval: Väike kaar 82 1,1 h; Väike kaar 80 1,0 h; Väike kaar
    84 0,6 h; Sakala tn 2 0,5 h; Väike kaar 78 0,4 h.'
  evidence:
  - worst_positions
  - neighbours
  limitations:
  - Otsing käib 8 m ja 15° sammuga ning täpsustub 1 m ja 2,5° sammuni. Kiiruse pärast
    loeb see ainult ajahetki, mida kogu hoonestusala täis ehitamine varjaks; leitud
    kohtade tulemus on arvutatud uuesti kõigi ajahetkedega. Otsing võib halvema lubatud
    koha vahele jätta, seega võib tegelik halvim mõju olla suurem.
  - Halvimat kohta on otsitud ainult 22. aprilli päikese järgi; teistel päevadel võib
    halvim koht ja selle mõju olla teine.
- id: vaike-kaar-33-moju
  statement: 'Väike kaar 33 planeering (DP-18-017) on arvestatud juba ellu viiduna:
    neli 35 m viljamahutit, vanade ladude asemel kuni 14 m laohoone ning veski laiendus
    kuni 18, 20 ja 35 m. Selle vari on võrdluse mõlemal poolel. 22. aprillil vähendab
    see ise fassaadide keskmist päikest üle 2 minuti 18 naabril, enim: Väike kaar
    33/1 0,7 h; Väike kaar 39 0,6 h; Väike kaar 58 0,5 h; Väike kaar 33 0,5 h; Väike
    kaar 56 0,2 h; Väike kaar 33c 0,2 h. Samal päeval viib see üksi üle juhendi piiri
    punkte 4 naabril: Väike kaar 56 (4/18), Väike kaar 33/1 (3/19), Väike kaar 58
    (1/11), Lembitu tn 2 (1/52). Ainult mahutite tõttu läheks samal päeval üle piiri:
    Lembitu tn 2 (1/52). Väike kaar 33 ja näidispaigutus koos viiksid samal päeval
    tänasega võrreldes üle piiri: Väike kaar 56 (4/18), Väike kaar 33/1 (3/19), Väike
    kaar 58 (1/11), Lembitu tn 2 (1/52). Väike kaar 33 ja Väike kaar 33/1 on veski
    enda büroohooned (DP-18-017 ala A).'
  evidence:
  - neighbours
  - neighbour_by_date
  - structures
  limitations:
  - Hooned on suurimas lubatud kõrguses ja põhijoonise kogu hoonealuses mahus (9425
    m²), tegelikud hooned võivad tulla väiksemad. Elevaator jääb alles.
  - Büroohooned on jäetud praegusel kujul; planeering lubab nende kohale kuni 12 m
    hoone. Transportööre mudelis ei ole.
  - Väike kaar 33 planeeringu üksi tekitatud piiriületusi on arvutatud ainult 22.
    aprilli kohta, mitte juhendi kogu perioodi kohta.
  - 'Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve
    tuleb kontrollida ehitisregistrist ja kohapeal.'
- id: taust-mojutab-tulemust
  statement: 'Sama näidispaigutuse mõju sõltub sellest, mis naaberkrundile juba ehitatud
    on. 22. aprillil vähendab see päikest üle 5 minuti tänases olukorras 13 naabril
    (enim Väike kaar 82 0,4 h, üle juhendi piiri ei lähe keegi), koos uute mahutitega
    10 naabril (enim Väike kaar 82 0,4 h, üle juhendi piiri ei lähe keegi) ja kogu
    Väike kaar 33 planeeringuga 7 naabril (enim Väike kaar 82 0,4 h, üle juhendi piiri
    ei lähe keegi). Väiksem arv ei tähenda rohkem päikest: osa päikesest võtab siis
    juba Väike kaar 33.'
  evidence:
  - background_effect
  limitations:
  - 'Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve
    tuleb kontrollida ehitisregistrist ja kohapeal.'
- id: talvine-olukord
  statement: '21. detsembril tõuseb päike Tartus kuni 8,2° kõrgusele, mistõttu varjud
    ulatuvad kaugele: näidispaigutus vähendab otsest päikest üle 5 minuti 3 hoonel.
    Juhendi nõue kehtib ainult 22. aprillist 22. augustini.'
  evidence:
  - neighbour_by_date
- id: mura-aruandes
  statement: 'Väike kaar 33 mürahinnangu järgi on elamute piirväärtus (II kategooria,
    päeval 60 ja öösel 45 dB) täidetud, kui viljakuivati ei tööta. Kuivati töötab
    1–3 kuud aastas. Aruande tekst ütleb, et siis on öine piirväärtus ületatud Lembitu
    tn 8, 10, 10a ja 12 juures, elamualal kuni 10 dB. Aruande enda kaart (joonis 5)
    näitab ületamist Lembitu tn 8, 10 ja 12 juures (fassaadil vastavalt kuni 53, 54
    ja 50 dB). Lembitu tn 10a juures sama kaart ületamist ei näita: hoone on 40–44
    dB klassis ja lähim vähemalt 45 dB tsoon jääb 5,8 m kaugusele. Sõltumatu arvutus
    annab selle maja fassaadidel 41,4 dB (1. korrus) ja 43,3 dB (2. korrus), samuti
    alla piiri. Aruanne soovitab lisada kandilise mürasummuti ja ehitada kopp-elevaator
    kinni, siis jääks Lembitu tn majade juures öösel 40–44 dB ja piir oleks täidetud.
    KSH nõuab pärast planeeringu elluviimist müra mõõtmist lähimate elamute juures
    ajal, kui kuivati töötab.'
  evidence:
  - noise_maps
  - noise_sources
  - noise_levels
  limitations:
  - Kaardid on 2 m kõrgusel maapinnast. DP-25-003 hooneid ja kõrgemaid korruseid aruanne
    ei hinda.
- id: mura-kontroll
  statement: 'Sõltumatu kontroll samade allikatega (ISO 9613-2) kordab aruande kaarte
    üldjoontes: joonis 4: 98% võrreldud pinnast samas või naaberklassis (7 722 lahtrit
    7 727-st, mujal aruanne klassi ei anna), keskmine vahe 1,8 dB; joonis 5: 90% võrreldud
    pinnast samas või naaberklassis (7 326 lahtrit 7 727-st, mujal aruanne klassi
    ei anna), keskmine vahe 1,7 dB; joonis 6: 99% võrreldud pinnast samas või naaberklassis
    (7 708 lahtrit 7 727-st, mujal aruanne klassi ei anna), keskmine vahe 1,4 dB;
    joonis 7: 82% võrreldud pinnast samas või naaberklassis (5 751 lahtrit 7 727-st,
    mujal aruanne klassi ei anna), keskmine vahe -1,0 dB. Enne võrdlust seatud tingimus:
    vähemalt 85% pinnast samas või naaberklassis, keskmine vahe pinnal ja fassaadidel
    kuni 2 dB ja fassaadide keskmine absoluutne vahe kuni 5 dB; joonis 7 seda ei täida.
    Erandiks on raudtee pool, kus asub ka DP-25-003 ala: seal on arvutus kuivatiga
    6,4 dB valjem ja ilma kuivatita 9,0 dB vaiksem kui aruande öökaart. Järeldus,
    et Lembitu tn ületamise põhjustab kuivati, peab paika. Mõõtmised on sellega kooskõlas:
    Lembitu tn 10 ees oli 2020. aasta augustis 58 dB ja 2023. aasta juulis 44 dB,
    arvutus annab kuivatiga 58 ja kuivatita 38 dB.'
  evidence:
  - noise_check
  - noise_measurements
  limitations:
  - Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest
    aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval
    fassaadil rohkem.
  - Aruanne annab pinna taseme 5 dB klassina. Keskmised vahed pinnal, ka raudtee pool,
    on arvutatud klassi keskpaiga (alampiir + 2,5 dB) suhtes.
  - Joonis 7 ei täida enne võrdlust seatud tingimust (vähemalt 85% pinnast samas või
    naaberklassis). Heli, mis läheb takistustest külgedelt mööda, arvutus ei arvesta.
    Raudteepoolse vahe põhjus jäi lahtiseks, sest aruanne ei avalda mudelis kasutatud
    hoonete kõrgusi.
  - Mõõtmistes on sees ka liiklus. KSH ei ütle, kas kuivati 26.07.2023 töötas, seega
    ei tõenda see mõõtmine olukorda kuivatiga.
- id: mura-aruande-ebakolad
  statement: 'Aruandes on viis kohta, mida tasub küsida. (1) Leevendusmeetmetega öökaart
    (täienduse joonis 2) on Väike kaare pool 5,0 dB valjem kui kuivatiga öökaart (joonis
    5), kuigi meetmed peaksid müra vähendama. Oletus: leevendusmeetmetega kaardil
    töötab elevaatori summuti ka öösel, kuigi tabeli järgi töötab see ainult päeval.
    Arvutus samadel tingimustel on oletusega kooskõlas: seal on öösel kuivatiga 39,3
    dB ja leevendusmeetmetega 39,0 dB, kuid kui lisada elevaatori summuti koos tabeli
    5 dB tonaalsusparandusega, 44,2 dB, ehk 4,9 dB rohkem kui kuivatiga. (2) Nisuveski
    ventilaator on tabelis 3 m katusest, aga ekraani ülaserv on 2,3 m, seega on ekraan
    ventilaatorist madalam ja varjab ainult allapoole suunduvat heli. Arvutuse järgi
    oleks ilma selle ekraanita Väike kaar 56 ees kuivatita tase 46,3 dB, ekraaniga
    44,9 dB. (3) Laienduse kaartidel on neli mahutit ja osa laiendusest, kuid mitte
    kuni 35 m kõrgust veskimahtu. See maht katab katuse, kus praegu on 3 müraallikat,
    nii et väide „allikate kõrgust ja asukohta ei muudeta” ei pea paika, kui maht
    välja ehitatakse. (4) Kaartidel seisab Lembitu tn 1b krundil 3210 m² ladusid,
    mis varjavad müra, aga 2026. aasta ETAK-is neid enam ei ole. (5) Uute mahutite
    transportööride müra ei ole arvutatud, sest asukohad ei olnud teada.'
  evidence:
  - noise_maps
  - noise_check
  - noise_sources
  limitations:
  - Punkt 1 on oletus, mis tuleneb kaartide võrdlusest, mitte aruande tekstist; arvutuse
    kooskõla ei tõenda seda. Kinnitust saab anda ainult mürahinnangu koostaja.
- id: mura-planeeringualal
  statement: 'DP-25-003 näidishoonetest saab öösel, kui kuivati töötab, kõige rohkem
    müra H9 54 dB (3. korrus), H10 53 dB (5. korrus), H7 50 dB (6. korrus), H5 37
    dB (6. korrus). Arvutuse järgi ületab III kategooria öise piirväärtuse 50 dB 3
    hoonet 10-st, neist H7 ainult 0,3 dB võrra. Kindel see ei ole: ületamine on kuni
    4 dB, aga samas suunas on arvutus aruande kaardist keskmiselt 6,4 dB valjem. Kui
    kuivati ei tööta, on valjeim H5 36 dB, leevendusmeetmetega H5 36 dB. Päeval on
    valjeim H9 57 dB (piirväärtus 65 dB). Kõrgemal on müra suurem: H5 valjeim korrus
    saab 6 dB rohkem kui esimene, seega 2 m kõrgusel tehtud kaart alahindab kortereid.'
  evidence:
  - noise_levels
  limitations:
  - Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest
    aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval
    fassaadil rohkem.
  - 'Aruanne ei ütle, mitu kopp-elevaatori 14 päevasest töötunnist jääb õhtusse (19–23,
    +5 dB). Arvutus jagab need ühtlaselt, õhtusse 3,5 h. Võimalik on 2–4 h: päevased
    tasemed muutuksid siis naabritel kuni 0,7 dB (Lembitu tn 12, 3. korrus: 54,4–55,3
    dB, avaldatud 55,1 dB) ja näidishoonetel kuni 0,1 dB (H10, 7. korrus: 54,8–55,0
    dB, avaldatud 54,9 dB). Päevase piirväärtuse ületamisi see ei lisa ega vähenda.
    Öiseid tasemeid see ei mõjuta.'
  - Arvestatud on ainult Tartu Milli seadmeid. Raudtee- ja liiklusmüra on KSH joonisel
    18 raudteepoolsel alal öösel 55–59 dB ja rööbaste lähedal rohkem, seega võib kogumüra
    määrata raudtee.
  - Eeldatud on, et 35 m veskimahu ehitamisel tõstetakse katuseseadmed uuele katusele
    sama helivõimsusega.
- id: mura-naabritel
  statement: 'Tänases olukorras ületab öine müra kuivati töötades 45 dB arvutuse järgi
    7 elu- või ühiskondlikul hoonel, neist Lembitu tn 6a ainult 0,1 dB võrra. Valjeimad:
    Lembitu tn 1e 62 dB, Lembitu tn 8 56 dB, Lembitu tn 10 54 dB, Lembitu tn 12 52
    dB, Lembitu tn 2 47 dB, Lembitu tn 12a 47 dB. Kuivatita ei ületa seda ükski, kuid
    Vambola tn 2b jääb piiri juurde (44,1 dB).'
  evidence:
  - noise_levels
  limitations:
  - Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest
    aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval
    fassaadil rohkem.
  - Aruanne näitab samu hooneid 2 m kõrgusel, siin on arvestatud kõigi korrustega.
evidence:
  neighbours:
    definition:
      path: data/derived/neighbours.parquet
      format: GeoParquet (EPSG:3301)
      kind: geodata
      generated_by: evaluate_layout
    files:
    - path: data/derived/neighbours.parquet
      sha256: sha256:0c647647258143f862c46b6329129cc41fd41cbd8d5b3694f552317c54599397
  neighbour_by_date:
    definition:
      path: data/derived/neighbour_by_date.csv
      format: CSV
      kind: table
      generated_by: evaluate_layout
      downloads:
      - csv
      - xlsx
      table:
        key:
        - etak_id
        - date
        columns:
        - name: etak_id
          type: integer
        - name: address
          type: string
        - name: date
          type: date
        - name: points
          type: integer
        - name: before_mean_h
          type: number
          unit: h
        - name: after_mean_h
          type: number
          unit: h
        - name: loss_mean_h
          type: number
          unit: h
        - name: loss_max_h
          type: number
          unit: h
        - name: points_over_limit
          type: integer
        - name: points_insufficient_reduced
          type: integer
        - name: dp33_loss_mean_h
          type: number
          unit: h
        - name: dp33_silos_loss_mean_h
          type: number
          unit: h
    files:
    - path: data/derived/neighbour_by_date.csv
      sha256: sha256:e2f5931affeb0c5eb84e03471bcb9ccf7cd0d0f45455acf4565c971767249b54
    - path: data/derived/neighbour_by_date.xlsx
      sha256: sha256:6244c2430cf6ccdef44f1dcf17228fbaecbdc51f9c8904d54472eed3ab9bedfd
  period_over_limit:
    definition:
      path: data/derived/period_over_limit.csv
      format: CSV
      kind: table
      generated_by: evaluate_layout
      downloads:
      - csv
      - xlsx
      table:
        key:
        - point_id
        - date
        columns:
        - name: etak_id
          type: integer
        - name: address
          type: string
        - name: point_id
          type: integer
        - name: floor
          type: integer
        - name: x
          type: number
          unit: m (L-EST97 ida)
        - name: y
          type: number
          unit: m (L-EST97 põhi)
        - name: date
          type: date
        - name: before_min
          type: integer
          unit: min
        - name: after_min
          type: integer
          unit: min
        - name: before_longest_min
          type: integer
          unit: min
        - name: after_longest_min
          type: integer
          unit: min
    files:
    - path: data/derived/period_over_limit.csv
      sha256: sha256:7b8bf363792580a19645d6e5077e3abb6af2277ada7360cfa0fcf31d6e4cb03a
    - path: data/derived/period_over_limit.xlsx
      sha256: sha256:207c4d387d4b8c9384c05a9dd655a30fb4f4677b4b92e44819b6b0603d4c984e
  worst_positions:
    definition:
      path: data/derived/worst_positions.csv
      format: CSV
      kind: table
      generated_by: worst_position_search
      downloads:
      - csv
      - xlsx
      table:
        key:
        - etak_id
        - floors
        columns:
        - name: etak_id
          type: integer
        - name: address
          type: string
        - name: floors
          type: integer
        - name: x
          type: number
          unit: m (L-EST97 ida)
        - name: y
          type: number
          unit: m (L-EST97 põhi)
        - name: rotation_deg
          type: number
          unit: °
        - name: loss_mean_h
          type: number
          unit: h
        - name: loss_max_h
          type: number
          unit: h
        - name: points
          type: integer
        - name: points_over_limit
          type: integer
        - name: over_points
          type: integer
        - name: over_x
          type: number
          unit: m (L-EST97 ida)
        - name: over_y
          type: number
          unit: m (L-EST97 põhi)
        - name: over_rotation_deg
          type: number
          unit: °
    files:
    - path: data/derived/worst_positions.csv
      sha256: sha256:164e78357f5e70da22a9eb97f116eefa26dd97b0c19f685b553a3e76ff7ca593
    - path: data/derived/worst_positions.xlsx
      sha256: sha256:6b682bb9f4fbe6887965ddd6bf4264f4d02a57749620024c9c3d57f9597bc56b
  structures:
    definition:
      path: data/derived/structures.parquet
      format: GeoParquet (EPSG:3301)
      kind: geodata
      generated_by: add_dp33_volumes
    files:
    - path: data/derived/structures.parquet
      sha256: sha256:599d4d01f35827eb9cd3ef984f8782ba226b60d4a052456ddf13bb8c27d01244
  background_effect:
    definition:
      path: data/derived/background_effect.csv
      format: CSV
      kind: table
      generated_by: evaluate_layout
      downloads:
      - csv
      - xlsx
      table:
        key:
        - background
        columns:
        - name: background
          type: string
        - name: neighbours_affected
          type: integer
        - name: neighbours_over_limit
          type: integer
        - name: points_over_limit
          type: integer
        - name: largest_loss_address
          type: string
        - name: largest_loss_mean_h
          type: number
          unit: h
    files:
    - path: data/derived/background_effect.csv
      sha256: sha256:2ca0242d7a432db960c80b60710d82f1d5b12441979be2405dcff00dae0489a4
    - path: data/derived/background_effect.xlsx
      sha256: sha256:b40bd4ce07f3e7ef35aa9cc3b8433fc9dce3835f00ba7ec6f325cdc18d27f83e
  noise_maps:
    definition:
      path: data/derived/noise_maps.parquet
      format: GeoParquet (EPSG:3301)
      kind: geodata
      generated_by: read_noise_maps
    files:
    - path: data/derived/noise_maps.parquet
      sha256: sha256:7fa3145aa60ce74420fb2ab3968605758ca2141928b5301677593ecb1fa2068e
  noise_sources:
    definition:
      path: data/derived/noise_sources.parquet
      format: GeoParquet (EPSG:3301)
      kind: geodata
      generated_by: add_noise_sources
    files:
    - path: data/derived/noise_sources.parquet
      sha256: sha256:915219b19b908370a6cc18a83f00816e2772116d73996f998503407e932d011a
  noise_levels:
    definition:
      path: data/derived/noise_levels.csv
      format: CSV
      kind: table
      generated_by: noise_model
      downloads:
      - csv
      - xlsx
      table:
        key:
        - kind
        - object_id
        - floor
        columns:
        - name: kind
          type: string
        - name: object_id
          type: string
        - name: name
          type: string
        - name: floor
          type: integer
        - name: category
          type: string
        - name: night_dryer
          type: number
          unit: dB
        - name: night_base
          type: number
          unit: dB
        - name: night_mitigated
          type: number
          unit: dB
        - name: day_dryer
          type: number
          unit: dB
        - name: day_base
          type: number
          unit: dB
        - name: day_mitigated
          type: number
          unit: dB
        - name: today_night_dryer
          type: number
          unit: dB
        - name: today_night_base
          type: number
          unit: dB
        - name: today_night_mitigated
          type: number
          unit: dB
        - name: today_day_dryer
          type: number
          unit: dB
        - name: today_day_base
          type: number
          unit: dB
        - name: today_day_mitigated
          type: number
          unit: dB
    files:
    - path: data/derived/noise_levels.csv
      sha256: sha256:ee8f058d0a48c552bbb944a647ba849e058988cb559bd402ca028c969b2cc190
    - path: data/derived/noise_levels.xlsx
      sha256: sha256:5ec7af40abe503400db51911deef3cf380a0ec9d60c6196ca44eb23d69b8e4c3
  noise_check:
    definition:
      path: data/derived/noise_check.csv
      format: CSV
      kind: table
      generated_by: noise_model
      downloads:
      - csv
      - xlsx
      table:
        key:
        - map_id
        columns:
        - name: map_id
          type: string
        - name: figure
          type: string
        - name: scenario
          type: string
        - name: grid_cells
          type: integer
        - name: grid_comparable_cells
          type: integer
        - name: grid_same_class
          type: number
        - name: grid_within_one_class
          type: number
        - name: grid_mean_difference_db
          type: number
          unit: dB
        - name: facade_points
          type: integer
        - name: facade_mean_difference_db
          type: number
          unit: dB
        - name: facade_mean_abs_difference_db
          type: number
          unit: dB
        - name: facade_within_5_db
          type: number
        - name: rail_side_difference_db
          type: number
          unit: dB
        - name: criterion_met
          type: boolean
    files:
    - path: data/derived/noise_check.csv
      sha256: sha256:de20be4119d03b7e52e4dcb4e40e5b9cbe0848469c91d98a5bae5ad62f4edafd
    - path: data/derived/noise_check.xlsx
      sha256: sha256:987874b0dfc2af0cebb84896cf83e4ea91a5e40116b3e416aee822413c3ac609
  noise_measurements:
    definition:
      path: data/derived/noise_measurements.csv
      format: CSV
      kind: table
      generated_by: noise_model
      downloads:
      - csv
      - xlsx
      table:
        key:
        - id
        columns:
        - name: id
          type: string
        - name: name
          type: string
        - name: laeq_2020_08_27
          type: number
          unit: dB
        - name: laeq_2023_07_26
          type: number
          unit: dB
        - name: calc_with_dryer
          type: number
          unit: dB
        - name: calc_without_dryer
          type: number
          unit: dB
    files:
    - path: data/derived/noise_measurements.csv
      sha256: sha256:1a70be288c488ec9041e83e8a1f2e7d6ced913c80aca7b5ec7af4d64b9e6bdbe
    - path: data/derived/noise_measurements.xlsx
      sha256: sha256:bb988f8dd1949ae78bdc20ce842548a5e76ac49d3175bed2188138d6e50b8643
---
# Findings

Kuidas varjutab detailplaneeringu DP-25-003 võimalik hoonestusmaht naabreid kuupäevade ja kellaaegade kaupa ning milline hoone asukoht oleks iga naabri jaoks halvim?

Scope: 123 elu- või ühiskondlikku hoonet kuni 200 m kaugusel planeeringualast. Run: `run-20261225-173803`. Validation: **warning**.

## naidispaigutuse-moju

22. aprillil vähendab näidispaigutus (10 hoonet, ehitisealune 6304 m², brutopind u 34200 m²) otsest päikest vähemalt ühes vaatluspunktis üle 5 minuti 7 naaberhoonel 123-st. Suurim fassaadide keskmine kaotus päevas: Väike kaar 82 0,4 h; Väike kaar 80 0,3 h; Väike kaar 35 0,2 h; Väike kaar 33a 0,1 h; Sakala tn 2 0,1 h.

Evidence:

- [neighbours](data/derived/neighbours.parquet)
- [neighbour_by_date](data/derived/neighbour_by_date.csv)
- [neighbour_by_date (xlsx)](data/derived/neighbour_by_date.xlsx)

Limitation: Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal.

## juhendi-piiri-uletused

Piisav on 2,5 h katkematut või 3 h katkestustega päikest (täpsus 5 minutit). 22. aprillil ei lange ükski vaatluspunkt, mis ilma plaanita saab piisavalt päikest, näidispaigutuse tõttu alla selle ega kaota üle poole. Juhendi kogu perioodil 22. aprillist 22. augustini, arvutatuna iga päeva kohta (123 päeva), juhtub see vähemalt ühel päeval 2 punktiga 2 hoonel: Väike kaar 33/1 (1/19 punkti 27 päeval 6. juunist 8. juulini; DP-18-017 järgi on see veski büroohoone, juhend kehtib eluruumidele), Väike kaar 78 (1/11 punkti 4 päeval 28. maist 17. juulini), kokku 31 punkti-päeva. Arvutuse läved on 145 ja 175 minutit, sest juhendi täpsus ±5 minutit on maha arvatud. Kui lugeda lävedeks täpselt 150 ja 180 minutit, läheks perioodil üle piiri 2 punkti 2 hoonel, kokku 34 punkti-päeva. Perioodi jooksul väheneb vähemalt ühel päeval 3 hoonel päike veel punktides, kus seda on ka ilma plaanita alla piisava. Kui seal on eluruum, siis juhend vähendamist ei luba.

Evidence:

- [neighbours](data/derived/neighbours.parquet)
- [period_over_limit](data/derived/period_over_limit.csv)
- [period_over_limit (xlsx)](data/derived/period_over_limit.xlsx)

Limitation: Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal.

## asukoht-voib-viia-ule-piiri

22. aprillil viiks üks 42 × 16 m suurune 6-korruseline hoone (21,5 m) halvimas lubatud kohas, mille otsing leidis, üle juhendi piiri vähemalt ühe fassaadipunkti 7 naabril: Lembitu tn 2 (10/52 punkti), Väike kaar 84 (5/35 punkti), Väike kaar 80 (4/15 punkti), Väike kaar 82 (3/10 punkti), Väike kaar 43 (3/101 punkti), Lembitu tn 1e (3/42 punkti), Väike kaar 41a (2/57 punkti). 3-korruselise hoonega oleks selliseid naabreid 3, 4-korruselisega 3 ja 8-korruselisega 9.

Evidence:

- [worst_positions](data/derived/worst_positions.csv)
- [worst_positions (xlsx)](data/derived/worst_positions.xlsx)

Limitation: Iga naabri halvim koht on eri kohas ja arvutatud ühe hoonega korraga.

Limitation: Otsing käib 8 m ja 15° sammuga ning täpsustub 1 m ja 2,5° sammuni. Kiiruse pärast loeb see ainult ajahetki, mida kogu hoonestusala täis ehitamine varjaks; leitud kohtade tulemus on arvutatud uuesti kõigi ajahetkedega. Otsing võib halvema lubatud koha vahele jätta, seega võib tegelik halvim mõju olla suurem.

Limitation: Halvimat kohta on otsitud ainult 22. aprilli päikese järgi; teistel päevadel võib halvim koht ja selle mõju olla teine.

Limitation: Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal.

## halvim-uksikhoone-asukoht

Kui 42 × 16 m suurune 6-korruseline hoone (21,5 m) viia iga naabri jaoks halvimasse lubatud kohta, mille otsing 22. aprilli järgi leidis, on suurim fassaadide keskmine kaotus sel päeval: Väike kaar 82 1,1 h; Väike kaar 80 1,0 h; Väike kaar 84 0,6 h; Sakala tn 2 0,5 h; Väike kaar 78 0,4 h.

Evidence:

- [worst_positions](data/derived/worst_positions.csv)
- [worst_positions (xlsx)](data/derived/worst_positions.xlsx)
- [neighbours](data/derived/neighbours.parquet)

Limitation: Otsing käib 8 m ja 15° sammuga ning täpsustub 1 m ja 2,5° sammuni. Kiiruse pärast loeb see ainult ajahetki, mida kogu hoonestusala täis ehitamine varjaks; leitud kohtade tulemus on arvutatud uuesti kõigi ajahetkedega. Otsing võib halvema lubatud koha vahele jätta, seega võib tegelik halvim mõju olla suurem.

Limitation: Halvimat kohta on otsitud ainult 22. aprilli päikese järgi; teistel päevadel võib halvim koht ja selle mõju olla teine.

## vaike-kaar-33-moju

Väike kaar 33 planeering (DP-18-017) on arvestatud juba ellu viiduna: neli 35 m viljamahutit, vanade ladude asemel kuni 14 m laohoone ning veski laiendus kuni 18, 20 ja 35 m. Selle vari on võrdluse mõlemal poolel. 22. aprillil vähendab see ise fassaadide keskmist päikest üle 2 minuti 18 naabril, enim: Väike kaar 33/1 0,7 h; Väike kaar 39 0,6 h; Väike kaar 58 0,5 h; Väike kaar 33 0,5 h; Väike kaar 56 0,2 h; Väike kaar 33c 0,2 h. Samal päeval viib see üksi üle juhendi piiri punkte 4 naabril: Väike kaar 56 (4/18), Väike kaar 33/1 (3/19), Väike kaar 58 (1/11), Lembitu tn 2 (1/52). Ainult mahutite tõttu läheks samal päeval üle piiri: Lembitu tn 2 (1/52). Väike kaar 33 ja näidispaigutus koos viiksid samal päeval tänasega võrreldes üle piiri: Väike kaar 56 (4/18), Väike kaar 33/1 (3/19), Väike kaar 58 (1/11), Lembitu tn 2 (1/52). Väike kaar 33 ja Väike kaar 33/1 on veski enda büroohooned (DP-18-017 ala A).

Evidence:

- [neighbours](data/derived/neighbours.parquet)
- [neighbour_by_date](data/derived/neighbour_by_date.csv)
- [neighbour_by_date (xlsx)](data/derived/neighbour_by_date.xlsx)
- [structures](data/derived/structures.parquet)

Limitation: Hooned on suurimas lubatud kõrguses ja põhijoonise kogu hoonealuses mahus (9425 m²), tegelikud hooned võivad tulla väiksemad. Elevaator jääb alles.

Limitation: Büroohooned on jäetud praegusel kujul; planeering lubab nende kohale kuni 12 m hoone. Transportööre mudelis ei ole.

Limitation: Väike kaar 33 planeeringu üksi tekitatud piiriületusi on arvutatud ainult 22. aprilli kohta, mitte juhendi kogu perioodi kohta.

Limitation: Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal.

## taust-mojutab-tulemust

Sama näidispaigutuse mõju sõltub sellest, mis naaberkrundile juba ehitatud on. 22. aprillil vähendab see päikest üle 5 minuti tänases olukorras 13 naabril (enim Väike kaar 82 0,4 h, üle juhendi piiri ei lähe keegi), koos uute mahutitega 10 naabril (enim Väike kaar 82 0,4 h, üle juhendi piiri ei lähe keegi) ja kogu Väike kaar 33 planeeringuga 7 naabril (enim Väike kaar 82 0,4 h, üle juhendi piiri ei lähe keegi). Väiksem arv ei tähenda rohkem päikest: osa päikesest võtab siis juba Väike kaar 33.

Evidence:

- [background_effect](data/derived/background_effect.csv)
- [background_effect (xlsx)](data/derived/background_effect.xlsx)

Limitation: Vaatluspunkt ei ole tegelik aken: tubade ja akende paigutus ning hoone kasutusotstarve tuleb kontrollida ehitisregistrist ja kohapeal.

## talvine-olukord

21. detsembril tõuseb päike Tartus kuni 8,2° kõrgusele, mistõttu varjud ulatuvad kaugele: näidispaigutus vähendab otsest päikest üle 5 minuti 3 hoonel. Juhendi nõue kehtib ainult 22. aprillist 22. augustini.

Evidence:

- [neighbour_by_date](data/derived/neighbour_by_date.csv)
- [neighbour_by_date (xlsx)](data/derived/neighbour_by_date.xlsx)

## mura-aruandes

Väike kaar 33 mürahinnangu järgi on elamute piirväärtus (II kategooria, päeval 60 ja öösel 45 dB) täidetud, kui viljakuivati ei tööta. Kuivati töötab 1–3 kuud aastas. Aruande tekst ütleb, et siis on öine piirväärtus ületatud Lembitu tn 8, 10, 10a ja 12 juures, elamualal kuni 10 dB. Aruande enda kaart (joonis 5) näitab ületamist Lembitu tn 8, 10 ja 12 juures (fassaadil vastavalt kuni 53, 54 ja 50 dB). Lembitu tn 10a juures sama kaart ületamist ei näita: hoone on 40–44 dB klassis ja lähim vähemalt 45 dB tsoon jääb 5,8 m kaugusele. Sõltumatu arvutus annab selle maja fassaadidel 41,4 dB (1. korrus) ja 43,3 dB (2. korrus), samuti alla piiri. Aruanne soovitab lisada kandilise mürasummuti ja ehitada kopp-elevaator kinni, siis jääks Lembitu tn majade juures öösel 40–44 dB ja piir oleks täidetud. KSH nõuab pärast planeeringu elluviimist müra mõõtmist lähimate elamute juures ajal, kui kuivati töötab.

Evidence:

- [noise_maps](data/derived/noise_maps.parquet)
- [noise_sources](data/derived/noise_sources.parquet)
- [noise_levels](data/derived/noise_levels.csv)
- [noise_levels (xlsx)](data/derived/noise_levels.xlsx)

Limitation: Kaardid on 2 m kõrgusel maapinnast. DP-25-003 hooneid ja kõrgemaid korruseid aruanne ei hinda.

## mura-kontroll

Sõltumatu kontroll samade allikatega (ISO 9613-2) kordab aruande kaarte üldjoontes: joonis 4: 98% võrreldud pinnast samas või naaberklassis (7 722 lahtrit 7 727-st, mujal aruanne klassi ei anna), keskmine vahe 1,8 dB; joonis 5: 90% võrreldud pinnast samas või naaberklassis (7 326 lahtrit 7 727-st, mujal aruanne klassi ei anna), keskmine vahe 1,7 dB; joonis 6: 99% võrreldud pinnast samas või naaberklassis (7 708 lahtrit 7 727-st, mujal aruanne klassi ei anna), keskmine vahe 1,4 dB; joonis 7: 82% võrreldud pinnast samas või naaberklassis (5 751 lahtrit 7 727-st, mujal aruanne klassi ei anna), keskmine vahe -1,0 dB. Enne võrdlust seatud tingimus: vähemalt 85% pinnast samas või naaberklassis, keskmine vahe pinnal ja fassaadidel kuni 2 dB ja fassaadide keskmine absoluutne vahe kuni 5 dB; joonis 7 seda ei täida. Erandiks on raudtee pool, kus asub ka DP-25-003 ala: seal on arvutus kuivatiga 6,4 dB valjem ja ilma kuivatita 9,0 dB vaiksem kui aruande öökaart. Järeldus, et Lembitu tn ületamise põhjustab kuivati, peab paika. Mõõtmised on sellega kooskõlas: Lembitu tn 10 ees oli 2020. aasta augustis 58 dB ja 2023. aasta juulis 44 dB, arvutus annab kuivatiga 58 ja kuivatita 38 dB.

Evidence:

- [noise_check](data/derived/noise_check.csv)
- [noise_check (xlsx)](data/derived/noise_check.xlsx)
- [noise_measurements](data/derived/noise_measurements.csv)
- [noise_measurements (xlsx)](data/derived/noise_measurements.xlsx)

Limitation: Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval fassaadil rohkem.

Limitation: Aruanne annab pinna taseme 5 dB klassina. Keskmised vahed pinnal, ka raudtee pool, on arvutatud klassi keskpaiga (alampiir + 2,5 dB) suhtes.

Limitation: Joonis 7 ei täida enne võrdlust seatud tingimust (vähemalt 85% pinnast samas või naaberklassis). Heli, mis läheb takistustest külgedelt mööda, arvutus ei arvesta. Raudteepoolse vahe põhjus jäi lahtiseks, sest aruanne ei avalda mudelis kasutatud hoonete kõrgusi.

Limitation: Mõõtmistes on sees ka liiklus. KSH ei ütle, kas kuivati 26.07.2023 töötas, seega ei tõenda see mõõtmine olukorda kuivatiga.

## mura-aruande-ebakolad

Aruandes on viis kohta, mida tasub küsida. (1) Leevendusmeetmetega öökaart (täienduse joonis 2) on Väike kaare pool 5,0 dB valjem kui kuivatiga öökaart (joonis 5), kuigi meetmed peaksid müra vähendama. Oletus: leevendusmeetmetega kaardil töötab elevaatori summuti ka öösel, kuigi tabeli järgi töötab see ainult päeval. Arvutus samadel tingimustel on oletusega kooskõlas: seal on öösel kuivatiga 39,3 dB ja leevendusmeetmetega 39,0 dB, kuid kui lisada elevaatori summuti koos tabeli 5 dB tonaalsusparandusega, 44,2 dB, ehk 4,9 dB rohkem kui kuivatiga. (2) Nisuveski ventilaator on tabelis 3 m katusest, aga ekraani ülaserv on 2,3 m, seega on ekraan ventilaatorist madalam ja varjab ainult allapoole suunduvat heli. Arvutuse järgi oleks ilma selle ekraanita Väike kaar 56 ees kuivatita tase 46,3 dB, ekraaniga 44,9 dB. (3) Laienduse kaartidel on neli mahutit ja osa laiendusest, kuid mitte kuni 35 m kõrgust veskimahtu. See maht katab katuse, kus praegu on 3 müraallikat, nii et väide „allikate kõrgust ja asukohta ei muudeta” ei pea paika, kui maht välja ehitatakse. (4) Kaartidel seisab Lembitu tn 1b krundil 3210 m² ladusid, mis varjavad müra, aga 2026. aasta ETAK-is neid enam ei ole. (5) Uute mahutite transportööride müra ei ole arvutatud, sest asukohad ei olnud teada.

Evidence:

- [noise_maps](data/derived/noise_maps.parquet)
- [noise_check](data/derived/noise_check.csv)
- [noise_check (xlsx)](data/derived/noise_check.xlsx)
- [noise_sources](data/derived/noise_sources.parquet)

Limitation: Punkt 1 on oletus, mis tuleneb kaartide võrdlusest, mitte aruande tekstist; arvutuse kooskõla ei tõenda seda. Kinnitust saab anda ainult mürahinnangu koostaja.

## mura-planeeringualal

DP-25-003 näidishoonetest saab öösel, kui kuivati töötab, kõige rohkem müra H9 54 dB (3. korrus), H10 53 dB (5. korrus), H7 50 dB (6. korrus), H5 37 dB (6. korrus). Arvutuse järgi ületab III kategooria öise piirväärtuse 50 dB 3 hoonet 10-st, neist H7 ainult 0,3 dB võrra. Kindel see ei ole: ületamine on kuni 4 dB, aga samas suunas on arvutus aruande kaardist keskmiselt 6,4 dB valjem. Kui kuivati ei tööta, on valjeim H5 36 dB, leevendusmeetmetega H5 36 dB. Päeval on valjeim H9 57 dB (piirväärtus 65 dB). Kõrgemal on müra suurem: H5 valjeim korrus saab 6 dB rohkem kui esimene, seega 2 m kõrgusel tehtud kaart alahindab kortereid.

Evidence:

- [noise_levels](data/derived/noise_levels.csv)
- [noise_levels (xlsx)](data/derived/noise_levels.xlsx)

Limitation: Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval fassaadil rohkem.

Limitation: Aruanne ei ütle, mitu kopp-elevaatori 14 päevasest töötunnist jääb õhtusse (19–23, +5 dB). Arvutus jagab need ühtlaselt, õhtusse 3,5 h. Võimalik on 2–4 h: päevased tasemed muutuksid siis naabritel kuni 0,7 dB (Lembitu tn 12, 3. korrus: 54,4–55,3 dB, avaldatud 55,1 dB) ja näidishoonetel kuni 0,1 dB (H10, 7. korrus: 54,8–55,0 dB, avaldatud 54,9 dB). Päevase piirväärtuse ületamisi see ei lisa ega vähenda. Öiseid tasemeid see ei mõjuta.

Limitation: Arvestatud on ainult Tartu Milli seadmeid. Raudtee- ja liiklusmüra on KSH joonisel 18 raudteepoolsel alal öösel 55–59 dB ja rööbaste lähedal rohkem, seega võib kogumüra määrata raudtee.

Limitation: Eeldatud on, et 35 m veskimahu ehitamisel tõstetakse katuseseadmed uuele katusele sama helivõimsusega.

## mura-naabritel

Tänases olukorras ületab öine müra kuivati töötades 45 dB arvutuse järgi 7 elu- või ühiskondlikul hoonel, neist Lembitu tn 6a ainult 0,1 dB võrra. Valjeimad: Lembitu tn 1e 62 dB, Lembitu tn 8 56 dB, Lembitu tn 10 54 dB, Lembitu tn 12 52 dB, Lembitu tn 2 47 dB, Lembitu tn 12a 47 dB. Kuivatita ei ületa seda ükski, kuid Vambola tn 2b jääb piiri juurde (44,1 dB).

Evidence:

- [noise_levels](data/derived/noise_levels.csv)
- [noise_levels (xlsx)](data/derived/noise_levels.xlsx)

Limitation: Kontrollarvutus kasutab ainult A-korrigeeritud helivõimsust 500 Hz juures, sest aruanne sagedusribasid ei avalda. Ühe punkti viga võib olla 5 dB ja varjus oleval fassaadil rohkem.

Limitation: Aruanne näitab samu hooneid 2 m kõrgusel, siin on arvestatud kõigi korrustega.

## Assumptions and limitations

- Kavandatavate hoonete arv (10), mõõdud, asukohad ja korruselisus on hüpoteetilised. Korraldus nr 805 nimetab u 10 hoonet ja 3–6 korrust (kuni 10% ehitisealusest pinnast kuni 8), kuid planeeringulahendust veel ei ole.
- Korruse kõrgus on 3,5 m ja parapet 0,5 m. Lähteseisukohad annavad ainult korruste arvu. 3,5 m on elamu (u 3 m) ja büroo (u 3,6–4 m) vahepealne väärtus; vaates saab seda muuta.
- Hoonestusala on planeeringuala ilma raudteeäärse 16 m tänavakoridorita, 4 m servaribata ja 8 m puhvrita säilivate hoonete ning Väike kaar 33 uute mahutite ja hoonete ümber. Kui Väike kaar 33 uued hooned välja lülitada, jääb vana lao ümber puhver alles ja ala on väiksem. 16 m tuleneb korralduse punktist 5.7.4. Servariba ja 8 m hoonetevaheline kuja on tuleohutuse tavapärane lähtekoht; ametlikku hoonestusala ei ole veel määratud.
- Planeeringuala seitse olemasolevat hoonet lammutatakse; naaberhooned säilivad, välja arvatud kaks vana ladu Väike kaar 33 krundil. Üldplaneeringu eesmärk on tööstuse väljaviimine ja ala uushoonestamine. Lammutamist ei ole otsustatud.
- Insolatsiooni loetakse juhendi järgi: päike vähemalt 6° kõrgusel ja vähemalt 10° nurga all fassaadiga, ajasamm 5 minutit. Piisav on 2,5 h katkematult või 3 h kokku, täpsusvaru 5 minutit (arvutuse läved 145 ja 175 min; juhendi perioodi tulemus on avaldatud ka täpselt 150 ja 180 min lävedega); üle piiri läheb punkt, mis langeb alla selle või kaotab üle poole päikesest. Mõjutatud hooneks loetakse hoone, kus vähemalt üks punkt kaotab üle 5 minuti. Nõue kehtib 22. aprillist 22. augustini: näidispaigutus on arvutatud selle perioodi iga päeva kohta, halvima asukoha otsing ning Väike kaar 33 ja taustade piiriületused ainult 22. aprilli kohta. Ruumi otsese päikesevalguse (insolatsiooni) kestuse arvutamise juhend, veebruar 2020 (allikas insolation_guideline, SHA-256 failis project.yaml), https://arhliit.ee/wp-content/uploads/2025/10/insolatsiooni_kestuse_arvutamise_juhend_16-04-2020.pdf
- Vaatluspunktid asuvad naaberhoonete fassaadidel iga u 6 m järel, esimesel korrusel 1,5 m kõrgusel maapinnast ja edasi iga 3 m järel. Akende ja tubade tegelik paigutus ei ole avaandmetes; 1,5 m vastab 0,6 m kõrgusele põrandale ja juhendi 0,9 m vaatluskõrgusele.
- Naaber on ETAK-i klassi „Elu- või ühiskondlik hoone” kuuluv hoone kuni 200 m kaugusel planeeringualast. ETAK ei erista elamut ühiskondlikust hoonest. Juhend on kohustuslik ainult eluruumidele jm nimetatud ruumidele, seega võib nimekirjas olla hooneid, millele nõue ei kehti.
- Haljastust ja raudteerajatisi varju allikana ei arvestata; maapinna reljeef ja hoonete katusekujud on arvestatud. Juhend välistab haljastuse ja nõuab reljeefi arvestamist.
- Väike kaar 33 planeeringu DP-18-017 neli uut viljamahutit on juba ehitatud: läbimõõt 18 m, tipp 35 m (abs 98,0 m), koonuskatus sama kaldega kui olemasolevatel mahutitel (u 28°). Kasutaja eeldus, et see planeering viiakse ellu enne DP-25-003 hoonestust. Asukoht ja suurim kõrgus on põhijooniselt; katusekalle on mõõdetud olemasolevatelt mahutitelt, sest planeering annab ainult koonilise kuju. Transportööre ei ole mudelis.
- Tartu Milli elevaatori silotrumlid, neli 18 m mahutit, katusealune ja vastuvõtuhoone on lisatud ETAK-i kontuuriga ja 2024. aasta laserpunktidest mõõdetud kõrgusega. LOD2 mudelites ja ETAK-i hoonekihis neid ei ole või puudub kõrgus. Planeeringu abs 100,2 m on ainult elevaatori kõrgeim harjapunkt; enamik katusest on 91–95 m. Mahuteid ületavat u 1,5 m laiust transportöörisilda mudelis ei ole.
- Väike kaar 33 planeeringu uued hooned on ehitatud suurimas lubatud mahus: laohoone 14 m (abs 77), veski laiendus 18, 20 ja 35 m (abs 81, 83 ja 98) ning vastuvõtuhoone 13 m (abs 76). Kaks vana ladu krundi loodeosas on lammutatud ja elevaator jääb alles. Kontuur on põhijoonise planeeritud hoonealune pind, kõrgus kõrgusala ülempiir. Elevaatori kontuur on mahust välja lõigatud, sest seletuskiri näeb ette selle säilitamise. Kus praegune hoone on lubatud mahust kõrgem, kehtib praegune. Büroohooned (ala A, kuni 12 m) on jäetud praegusel kujul. Tegelikud hooned võivad tulla väiksemad, seetõttu saab mahud vaates välja lülitada.
- Müra kontrollarvutus järgib ISO 9613-2: punktallikad, hajumine, õhu neeldumine, pehme maapind alternatiivse meetodiga, tõkked üle katuste ja esimest järku peegeldused, kõik 500 Hz juures A-korrigeeritud helivõimsusega. Mürahinnang kasutas sama standardit, kuid avaldab ainult ühe arvu allika kohta. Standard lubab siis arvutada 500 Hz järgi. Hoonete külgedelt mööda kanduvat heli, ilmastikuparandust ja allikate suunatust ei arvestata.
- Hinnatud tase arvutatakse nagu mürahinnangus: päev 07–23, õhtul 19–23 lisandub 5 dB, elevaatoril tonaalsuse tõttu veel 5 dB. Elevaatori summuti öösel ei tööta, kopp-elevaator töötab päeval 14 h ja öösel 5,6 h. Aruanne ei ütle, mitu tundi 14-st jääb õhtusse; arvutus jagab need päevale ja õhtule ühtlaselt, õhtusse 3,5 h. Kui õhtusse jääks 2 h, oleks päevane tase kuni 0,7 dB vaiksem, ja kui 4 h, kuni 0,2 dB valjem, ükskõik milline on paigutus. Aruande kaart annab taseme 5 dB klassina: keskmised vahed kaardiga, ka raudtee poole 6,4 ja −9,0 dB, on arvutatud klassi keskpaiga (alampiir + 2,5 dB) suhtes. Mürahinnangu 201123-1-A tabel 8 ja peatükk 4. Õhtu osa on siinse arvutuse eeldus, sest tabel 8 annab ainult päeva ja öö töötunnid. Võimalik vahemik on 2–4 h, sest 07–19 on 12 ja 19–23 on 4 tundi.
- Leevendusmeetmed vähendavad kuivati väljapuhke ja kopp-elevaatori müra 18 dB. Täiendus annab summuti ja tsementplaadi sumbuvuse sagedusribade kaupa (500 Hz juures 34 ja 29 dB, 125 Hz juures 6 ja 20 dB), aga mitte allikate müraspektrit, seega ei saa koguvähenemist otse arvutada. Väärtus on täienduse joonise 1 lugemine: kuivati ümbruse müratsoonide nihe ilma meetmeteta kaardi suhtes. Arvutuskäik seda väärtust ei kalibreeri ega kontrolli, seega on see eeldus.
- Kui Väike kaar 33 uued hooned on ehitatud, on katusel olevad allikad tõstetud 35 m veskimahu uuele katusele sama kõrgele katusepinnast, koos ekraaniga ja sama helivõimsusega. Maht katab praeguse katuse, planeering ega mürahinnang seadmete uut kohta ei anna.
- Naabritele kehtib tööstusmüra II kategooria piirväärtus (päeval 60, öösel 45 dB) ja DP-25-003 alale III kategooria oma (65 ja 50 dB). Ületamine on iga arvutatud tase, mis 0,1 dB täpsusega on piirväärtusest suurem; arvutuse viga see ei arvesta. Mürahinnangu tabel 1 (määrus nr 71); korraldus nr 805 käsitleb ala III kategooriana ja lähtub piirväärtustest.
- Kavandatavad hooned on näidispaigutus, mitte planeeringulahendus.
- Akende ja tubade asukoht ei ole teada, seega ei asenda tulemus juhendikohast insolatsioonianalüüsi.
- Naabermajade mudelid on enamasti 2021. aastast, uuemad ümberehitused võivad puududa.
- Uute hoonete enda korterite päikest ei hinnata.
- Väike kaar 33 uued hooned on suurimas lubatud mahus, tegelikud võivad tulla väiksemad.
- Mürakiht näitab ainult Tartu Milli seadmeid. Raudtee, liikluse ja raudtee laadimise müra ei ole arvutuses.
- Raudtee pool, kus asub DP-25-003 ala, erineb kontrollarvutus mürahinnangu öökaartidest: kuivatiga on see u 6 dB valjem ja ilma kuivatita u 9 dB vaiksem. Joonis 7 ei täida seatud võrdlustingimust.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
