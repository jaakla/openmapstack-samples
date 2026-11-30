# Urban Walking & Cycling Network Quality & Accessibility Audit (Tartu · Tallinn · Riga) — Findings & Caveats

> **Research question:** How accurately do OpenStreetMap street, walkway, and cycling networks represent active-mobility infrastructure compared with open authoritative municipal and national registers (including Tallinn TAR and prepared walkway centerlines) across Tartu, Tallinn, and Riga, how do topology defects and national traffic laws shape transit and school accessibility, and how cleanly does one shared engine port across cities?

**Scope:** Urban neighbourhoods of Tartu (18 districts, `EPSG:3301`), Tallinn (84 `asumid`, `EPSG:3301`, including public TAR & prepared walkway centerlines), and Riga (58 `apkaimes`, `EPSG:3059`) · **Run:** `run-20261130-172746` · **Validation:** `warning` (16 passed, 2 explicit `not_testable` on unreviewed Tallinn & Riga samples).

## Executive Comparison — Walking & Cycling (Tartu · Tallinn · Riga)

| Metric | Tartu (`EPSG:3301`) | Tallinn (`EPSG:3301`) | Riga (`EPSG:3059`) |
|---|---:|---:|---:|
| **Walking Quality Index (0–100)** | **84.7** | **86.6** | **74.6** |
| Walking sub-scores (Topo / Align / Sem / Acc) | 90.1 / 91.6 / 68.0 / 84.8 | 90.7 / 92.7 / 71.0 / 88.0 | 90.7 / 62.0 / 59.4 / 80.1 |
| **Cycling Quality Index (0–100)** | **84.1** | **86.0** | **57.3** |
| Cycling sub-scores (Cont / Prot / Reg+Surf / LawAcc) | 78.0 / 70.6 / 91.9 / 95.2 | 88.5 / 68.9 / 89.5 / 95.8 | 29.8 / 22.3 / 92.9 / 85.8 |
| OSM walkable network | 1,161.2 km (99.42% main) | 4,120.8 km (98.52% main) | 6,564.6 km (99.20% main) |
| Flagged defects (Walking / Cycling) | **1,039** / **608** | **5,845** / **1,713** | **8,469** / **2,318** |
| Authoritative → OSM match (≤20 m) | 97.4% | 94.1% | 95.2% |
| Dedicated cycling network (main comp., islands) | 156.5 km (62.2%, 65) | 509.4 km (81.3%, 190) | 184.3 km (15.3%, 146) |
| Urban arterials with dedicated bikeway | 70.6% (21.6 km gaps) | 68.9% (90.5 km gaps) | 22.3% (319.6 km gaps) |
| Authoritative cycleway register in OSM | 87.1% | 90.1% | 91.8% |
| Walk to transit ≤5 min (as-mapped → repaired) | 83.9% → 84.2% (+336) | 85.5% → 86.0% (+2,487) | 73.7% → 74.2% (+3,092) |
| Walk to school ≤15 min (as-mapped → repaired) | 75.3% → 75.8% (+598) | 82.8% → 83.4% (+2,793) | 75.5% → 75.9% (+1,944) |
| Bike to school ≤10 min (Dedicated → Law → Everyday) | **53.8% → 91.1% → 93.2%** | **66.9% → 92.8% → 97.8%** | **22.6% → 77.8% → 86.8%** |
| Bike to transit ≤10 min (Dedicated → Law → Everyday) | 84.0% → 99.3% → 99.7% | 82.7% → 98.7% → 99.8% | 40.6% → 93.7% → 98.6% |
| Stratified sample precision (n=72) | **89.2%** (95% CI 79.4–94.7%) | Pending (72 unreviewed) | Pending (72 unreviewed) |
| City-specific adapter + config | 136 LOC (4.1%, 0 forks) | 162 LOC (4.8%, 0 forks) | 126 LOC (3.8%, 0 forks) |

## Country-Specific Cycling Laws & Real-Life Practice

- **Tartu — Estonian Traffic Act (Liiklusseadus § 31–32):** Cyclists are vehicle drivers who must use dedicated cycle/shared paths or the carriageway. Sidewalk riding is legally permitted for children under 10 and for adults when carriageway riding is considerably hampered (heavy traffic, poor surface, winter), yielding to pedestrians at walking speed. In practice, Tartu's paved shared kergliiklusteed and arterial-adjacent sidewalks carry substantial everyday cycling. *(Modelled: 156.5 km dedicated + 500.6 km calm ≤30 km/h streets + 62.2 km arterial-adjacent sidewalk fallback = 719.3 km legal low-stress; 1129.0 km everyday practical.)*
- **Tallinn — Estonian Traffic Act (Liiklusseadus § 31–32):** Cyclists are vehicle drivers who must use dedicated cycle/shared paths or the carriageway. Sidewalk riding is legally permitted for children under 10 and for adults when carriageway riding is considerably hampered (heavy traffic, poor surface, winter), yielding to pedestrians at walking speed. In practice, Tallinn combines suburban/coastal shared kergliiklusteed and painted central lanes with heavy sidewalk fallback along wide uncalmed urban arterials. *(Modelled: 509.4 km dedicated + 1671.9 km calm ≤30 km/h streets + 229.4 km arterial-adjacent sidewalk fallback = 2410.7 km legal low-stress; 4146.5 km everyday practical.)*
- **Riga — Latvian Road Traffic Regulations (Ceļu satiksmes noteikumi, CSN):** Cyclists must use dedicated bike paths or lanes where present, otherwise the right edge of the carriageway. Sidewalk (ietve) riding is generally prohibited for adults except under children-under-12 rules or when carriageway cycling is unsafe/impossible due to heavy traffic, cobblestones, or weather; pedestrians hold absolute priority. In practice, Riga cyclists frequently fall back to sidewalks along uncalmed >=50 km/h arterials and cobbled streets. *(Modelled: 184.3 km dedicated + 2509.9 km calm ≤30 km/h streets + 650.0 km arterial-adjacent sidewalk fallback = 3344.1 km legal low-stress; 6130.4 km everyday practical.)*

## Walking Defect Breakdown by Class

| Defect Class | Category | Tartu Count | Tartu Precision | Tallinn Count | Riga Count |
|---|---|---:|---:|---:|---:|
| Disconnected walkway island | topology | 39 | 90.0% | 226 | 333 |
| Missing road crossing | topology | 23 | 100.0% | 75 | 236 |
| Near-miss / un-noded junction | topology | 144 | 91.7% | 345 | 503 |
| Authoritative-vs-OSM mismatch | conflation | 210 | 88.9% | 2,195 | 229 |
| Missing pedestrian semantics | semantics | 598 | 91.7% | 2,790 | 5,579 |
| Building reach gap | accessibility | 25 | 75.0% | 214 | 1,589 |

## Cycling Defect Breakdown by Class

| Cycling Defect Class | Category | Tartu Count | Tallinn Count | Riga Count |
|---|---|---:|---:|---:|
| Disconnected bikeway island | continuity | 64 | 190 | 144 |
| Unprotected >=50 km/h arterial | protection | 100 | 407 | 1,249 |
| Steps / dismount barrier | barrier | 89 | 365 | 216 |
| Registered bikeway missing in OSM | conflation | 298 | 433 | 24 |
| Rough or untagged bike surface | surface | 27 | 233 | 54 |
| Dedicated bikeway reach gap | accessibility | 30 | 85 | 631 |

## Key Findings

### Three-City Network Quality Benchmark (Tartu · Tallinn · Riga)

Across the three Baltic cities, Tallinn leads slightly on both modes (86.6/100 walking across 4,120.8 km with 5,845 walk defects; 86.0/100 cycling with 1,713 cycling defects), closely followed by Tartu (84.7/100 walking, 1,039 defects; 84.1/100 cycling, 608 defects), while Riga trails on both walking (74.6/100, 8,469 defects) and especially cycling (57.3/100, 2,318 defects).

**Evidence:** [mode_scorecard](data/derived/mode-scorecard.csv) · [city_scorecard](data/derived/city-scorecard.csv) · [cycling_scorecard](data/derived/cycling-scorecard.csv) · [defect_class_summary](data/derived/defect-class-summary.csv) · [cycling_defect_class_summary](data/derived/cycling-defect-class-summary.csv)

> **Caveat:** Authoritative network scope differs by city: Tallinn includes 77,605 TAR polygon-derived paved walkway centerlines (1,774 km), Tartu combines national ETAK roads/paths with municipal LI_kergliiklusteed, and Riga's open street register covers named streets and built cycleways without courtyard/park footpaths.

### Tallinn Public TAR & Prepared Walkway Centerline Conflation

Conflating OSM against Tallinn's public TAR street register (t10_31_t2navav6rk, 31,756 axes) plus the prepared paved walkway centerline network derived from TAR t02_51_maakate polygons (77,605 centerlines / 1,774 km) and municipal/state cycleway registers (4,480 segments) matches 94.1% of authoritative length within 20 m while flagging 2,195 walking conflation mismatches (mostly unmapped curbside sidewalks and courtyard walkways in OSM) and 90.1% OSM match on registered cycleways.

**Evidence:** [city_scorecard](data/derived/city-scorecard.csv) · [defect_class_summary](data/derived/defect-class-summary.csv) · [tallinn_defects](data/derived/tallinn-defects.parquet) · [tallinn_cycling_defects](data/derived/tallinn-cycling-defects.parquet)

> **Caveat:** Tallinn's prepared TAR walkway centerlines represent individual curbside sidewalks on both sides of streets; OSM streets with sidewalk tags but no separately drawn footway can still fall within 20 m of the carriageway centerline, whereas wide boulevards (>20 m) surface as conflation mismatches.

### Cycling Network Quality, National Laws & Real-Practice Access

Dedicated cycling continuity varies sharply across the three cities: Tallinn has 509.4 km (81.3% main component, 90.5 km unprotected arterials), Tartu has 156.5 km (62.2% main component, 21.6 km gaps), and Riga has 184.3 km fragmented across 146 islands (15.3% main, 319.6 km / 77.7% of arterials unprotected). Modelling country-specific traffic laws and everyday riding practices (Estonia's Liiklusseadus § 31–32 and Latvia's CSN) lifts 10-minute cycling access to schools from 53.8% → 91.1% → 93.2% in Tartu, 66.9% → 92.8% → 97.8% in Tallinn, and 22.6% → 77.8% → 86.8% in Riga.

**Evidence:** [cycling_scorecard](data/derived/cycling-scorecard.csv) · [cycling_district_summary](data/derived/cycling-district-summary.csv) · [cycling_stress_gaps](data/derived/cycling-stress-gaps.geojson)

> **Caveat:** Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional on hampered/unsafe carriageways and requires yielding to pedestrians at walking speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected arterials.

### Topology Defects & Pedestrian Accessibility Impact

Bridging candidate OSM topology defects (disconnected islands, missing road crossings, and near-miss junctions) improves walking access for up to 927 residents in Tartu (+336 within 5 min transit, +598 within 15 min school), up to 9,060 residents in Tallinn (+2,487 transit, +2,793 school), and up to 12,201 residents in Riga (+3,092 transit, +1,944 school).

**Evidence:** [city_scorecard](data/derived/city-scorecard.csv) · [district_summary](data/derived/district-summary.csv) · [tartu_defects](data/derived/tartu-defects.parquet) · [tallinn_defects](data/derived/tallinn-defects.parquet) · [riga_defects](data/derived/riga-defects.parquet)

> **Caveat:** Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate topology bridges are physically passable; field or orthophoto verification is required before treating any candidate crossing as buildable.

### Pedestrian Semantic Completeness Gaps

Pedestrian lighting and surface tagging are the largest semantic gaps across all three cities: surface/lighting tagging on dedicated walkways is 82.4%/32.8% in Tartu, 76.7%/43.2% in Tallinn, and 66.9%/21.9% in Riga (arterial sidewalk/parallel footway coverage: 88.8% Tartu, 93.2% Tallinn, 89.3% Riga).

**Evidence:** [city_scorecard](data/derived/city-scorecard.csv) · [defect_class_summary](data/derived/defect-class-summary.csv)

### Stratified Precision Audit (95% Wilson CI)

On Tartu's deterministic 72-defect stratified sample, cross-register desk auditing confirms 58 true positives, 7 false positives, and 7 unclear cases, yielding 89.2% precision (95% Wilson CI: 79.4%–94.7%). Deterministic 72-defect stratified samples for Tallinn (72 pending, Maa-amet orthophoto links) and Riga (72 pending, LGIA orthophoto links) are exported and kept explicitly unreviewed.

**Evidence:** [precision_audit](data/derived/precision-audit.csv) · [review_sample](data/derived/review-sample.csv)

> **Caveat:** Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto confirmation of Tartu's 7 unclear cases plus all 72 Tallinn and 72 Riga sample items remains pending.

### Cross-City Portability Effort (Tartu → Tallinn → Riga)

Scaling the shared audit core (2074 LOC, zero forks) from Tartu to Tallinn and Riga required only 162 LOC (4.8% share) for Tallinn (10 pinned TAR/ETAK/GTFS/OSM sources) and 126 LOC (3.8% share) for Riga (9 pinned open sources).

**Evidence:** [portability_metrics](data/derived/portability-metrics.csv)

## Warnings & Caveats

- **METHOD-001 (medium):** Tartu precision (90.8% on 65 decided of 72 sampled items) reflects cross-register desk auditing of OSM tags and ETAK/municipal geometry; orthophoto field confirmation of the 7 unclear items and all 72 Riga sample items remains pending. *Mitigation:* Use Tartu precision as desk-audit evidence and complete local orthophoto field confirmation for the 7 unclear Tartu items and 72 Riga sample items before municipal sign-off.
- **METHOD-002 (medium):** Topology-repaired accessibility gains are a sensitivity upper bound assuming all candidate crossing and gap bridges are physically passable. *Mitigation:* Treat topology-repaired accessibility deltas as a prioritization upper bound and inspect top-ranked missing crossings on orthophotos before planning civil works.
- **DATA-001 (low):** Riga's open authoritative street register covers named streets and cycleways without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap compared with Tartu's full ETAK topographic database. *Mitigation:* Compare cities primarily on authoritative-to-OSM coverage (97.4% Tartu vs 95.2% Riga) and topology/semantic/accessibility sub-scores rather than reverse path overlap alone.
- **METHOD-003 (medium):** Legal sidewalk cycling in Estonia (Liiklusseadus § 32) and Latvia (Ceļu satiksmes noteikumi) is conditional on hampered or unsafe carriageways and requires yielding to pedestrians at walking speed; high low-stress or everyday reach along unprotected arterials does not mean safe dedicated bike infrastructure exists. *Mitigation:* Use the high-stress arterial gap layer and dedicated-only reach alongside low-stress reach to prioritise protected bikeway corridors.
- **DATA-002 (low):** Tallinn's authoritative network includes 77,605 TAR polygon-derived paved walkway centerlines (1,774 km), making Tallinn's authoritative-vs-OSM conflation benchmark substantially more granular than Tartu's ETAK or Riga's named street register. *Mitigation:* Interpret Tallinn's higher conflation mismatch count (2,199) as genuine sidewalk-detail gaps in OSM (especially along wide boulevards and courtyards) rather than missing streets.

## Analytical Assumptions

- **A1:** Each city's geometry, distances, and graph lengths are measured strictly in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and Tallinn, and EPSG:3059 (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery only. *(Rationale: Avoids Web Mercator or geographic degree distortion across two different Baltic UTM/TM zones.)*
- **A2:** OSM graph connectivity is constructed strictly from shared OSM node IDs, so geometrically crossing ways without a shared node remain disconnected in the as-mapped routing graph. *(Rationale: Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave and ensures un-noded crossings surface as genuine routing defects.)*
- **A3:** Walkable OSM edges exclude ways with foot=no/private/use_sidepath and access=no/private (unless foot is explicitly permitted). Streets tagged sidewalk=separate without foot=use_sidepath remain connected in the walkable graph. *(Rationale: Matches standard OSM pedestrian routing semantics (Valhalla/OSRM); sidewalk=separate indicates separately mapped sidewalks without legally forbidding crossings or artificially severing slip-lanes and driveways into false islands.)*
- **A4:** Missing road crossings are flagged only where dedicated non-step walkway dead-ends face across a carriageway within 6–26 m, have no mapped OSM crossing node within 14 m, and incur a >120 m graph detour or disconnection. *(Rationale: The detour and existing-crossing filters eliminate trivial driveway stubs and already-mapped crosswalks.)*
- **A5:** Walking speed is 4.8 km/h (80 m/min) with canonical thresholds of 5 min (400 m) to public transit stops and 15 min (1,200 m) to general-education schools, including straight-line building-to-node snap distances. *(Rationale: Standard urban planning walking speed and thresholds, consistent with tartu-school-walk; sensitivity thresholds of 10 and 20 minutes are also computed.)*
- **A6:** The topology-repaired accessibility scenario adds candidate repair bridges for Classes 1–3 (short island gaps <= 25 m, missing crossings, and near-miss/un-noded junctions) as an upper-bound sensitivity test. *(Rationale: Quantifies the maximum resident benefit of fixing topology defects; physical feasibility of each crossing must be verified on orthophoto or in the field.)*
- **A7:** Population from each 1 km official statistical grid cell is allocated dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu, ETAK+EHR residential buildings (net floor area or footprint × floors) in Tallinn, and equally across authoritative municipal address points in Riga. *(Rationale: Uses the highest-resolution open authoritative population and residential location registers available in each country.)*
- **A8:** Authoritative conflation compares Tartu against ETAK e_501_tee_j and municipal LI_kergliiklusteed; Tallinn against public TAR t10_31_t2navav6rk, prepared paved walkway centerlines derived from TAR t02_51_maakate (tyyp_id=410), and municipal/state cycleway registers (Kergliiklusteed Tallinnas + ETAK/Teeregister); and Riga against municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg excluding planned corridors). *(Rationale: Uses the best open authoritative network register published by each city; scope differences in courtyard/park path coverage are reported explicitly in findings.)*
- **A9:** Tartu's 72-item stratified review sample was audited via cross-register desk inspection of OSM tags and authoritative ETAK/municipal geometry; Tallinn's and Riga's 72-item samples are preserved as unreviewed pending local orthophoto inspection. *(Rationale: Maintains strict audit honesty: verified evidence is recorded per feature and unreviewed items remain explicitly unreviewed rather than assumed true.)*
- **A10:** Cycling quality and 10-minute accessibility are modelled across three nested regimes grounded in national traffic law and real Baltic riding practice: (1) dedicated_only (cycleways and bicycle-designated paths, 18/14 km/h), (2) legal_low_stress (adding calm <=30 km/h residential/living streets at 15 km/h plus legal arterial-adjacent sidewalk fallback under Estonia's Liiklusseadus § 31–32 at 10 km/h and Latvia's CSN at 9 km/h), and (3) everyday_practical (adding legally permitted urban arterial carriageways at 11.5–12 km/h and general sidewalk fallback). *(Rationale: Evaluating dedicated infrastructure alone understates real-world cycling reach in cities where formal bikeways are fragmented, while evaluating everyday riding alone hides high-stress arterial gaps and pedestrian-cyclist conflicts.)*

## Provenance & Machine-Readable Artifacts

- [Interactive Dashboard](dashboard.html)
- [Canonical Manifest (`project.yaml`)](project.yaml)
- [Validation Report (`validation/latest-report.json`)](validation/latest-report.json)
- [Machine-Readable OpenMapStack Findings (`delivery/findings.md`)](delivery/findings.md)
- [Benchmark Scorecard JSON (`data/derived/benchmark-scores.json`)](data/derived/benchmark-scores.json)
- [OpenMapBench Task Pack (`benchmark/README.md`)](benchmark/README.md)
