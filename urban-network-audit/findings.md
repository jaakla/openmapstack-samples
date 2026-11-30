# Urban Walking & Cycling Network Quality & Accessibility Audit (Tartu + Riga) — Findings & Caveats

> **Research question:** How accurately do OpenStreetMap street and walkway networks represent walkable urban infrastructure compared with authoritative municipal and national registers in Tartu and Riga, which topology and semantic defects most distort pedestrian access to transit and schools, and how little engineering effort is needed to port the audit workflow across national borders?

**Scope:** Urban districts of Tartu (18 districts, `EPSG:3301`) and Riga (58 neighbourhoods, `EPSG:3059`) · **Run:** `run-20261130-141601` · **Validation:** `warning` (16 passed, 1 explicit `not_testable` on unreviewed Riga sample).

## Executive Comparison — Walking & Cycling (Tartu vs Riga)

| Metric | Tartu (`EPSG:3301`) | Riga (`EPSG:3059`) |
|---|---:|---:|
| **Walking Quality Index (0–100)** | **84.7** | **74.0** |
| Walking sub-scores (Topo / Align / Sem / Acc) | 89.9 / 91.6 / 67.9 / 84.8 | 89.1 / 61.7 / 59.0 / 80.0 |
| **Cycling Quality Index (0–100)** | **83.5** | **54.7** |
| Cycling sub-scores (Cont / Prot / Reg+Surf / LawAcc) | 78.8 / 68.1 / 91.0 / 95.1 | 27.7 / 19.1 / 87.3 / 85.1 |
| OSM walkable network | 1,155.1 km (99.42% main) | 6,505.2 km (99.19% main) |
| Flagged defects (Walking / Cycling) | **1,046** / **654** | **8,661** / **2,425** |
| Authoritative → OSM match (≤20 m) | 97.4% | 95.2% |
| Dedicated cycling network (main component) | 145.6 km (64.9%, 56 islands) | 165.3 km (14.9%, 146 islands) |
| Urban arterials with dedicated bikeway | 68.1% (25.0 km gaps) | 19.1% (343.1 km gaps) |
| Authoritative cycleway register in OSM | 85.6% | 81.4% |
| Walk to transit ≤5 min (as-mapped → repaired) | 83.7% → 84.1% (+336) | 73.4% → 74.0% (+3,399) |
| Walk to school ≤15 min (as-mapped → repaired) | 75.3% → 75.8% (+598) | 75.4% → 75.8% (+2,331) |
| Bike to school ≤10 min (Dedicated → Low-stress → Everyday) | **51.5% → 90.9% → 93.1%** | **18.9% → 77.0% → 86.8%** |
| Bike to transit ≤10 min (Dedicated → Low-stress → Everyday) | 82.2% → 99.3% → 99.7% | 36.8% → 93.2% → 98.5% |
| Stratified sample precision (n=72) | **90.8%** (95% CI 81.3–95.7%, 59 TP / 6 FP / 7 unclear) | Pending local review (72 unreviewed) |
| City-specific adapter + config | 136 LOC (4.2%, 0 core forks) | 126 LOC (3.9%, 0 core forks) |

## Country-Specific Cycling Laws & Real-Life Practice

- **Tartu — Estonian Traffic Act (Liiklusseadus § 31–32):** Cyclists are vehicle drivers who must use dedicated cycle/shared paths or the carriageway. Sidewalk riding is legally permitted for children under 10 and for adults when carriageway riding is considerably hampered (heavy traffic, poor surface, winter), yielding to pedestrians at walking speed. In practice, Tartu's paved shared kergliiklusteed and arterial-adjacent sidewalks carry substantial everyday cycling. *(Modelled: 145.6 km dedicated + 506.0 km calm ≤30 km/h streets + 63.5 km arterial-adjacent sidewalk fallback = 715.2 km legal low-stress; 1128.8 km everyday practical.)*
- **Riga — Latvian Road Traffic Regulations (Ceļu satiksmes noteikumi, CSN):** Cyclists must use dedicated bike paths or lanes where present, otherwise the right edge of the carriageway. Sidewalk (ietve) riding is generally prohibited for adults except under children-under-12 rules or when carriageway cycling is unsafe/impossible due to heavy traffic, cobblestones, or weather; pedestrians hold absolute priority. In practice, Riga cyclists frequently fall back to sidewalks along uncalmed >=50 km/h arterials and cobbled streets. *(Modelled: 165.3 km dedicated + 2504.8 km calm ≤30 km/h streets + 655.5 km arterial-adjacent sidewalk fallback = 3325.6 km legal low-stress; 6129.4 km everyday practical.)*

## Walking Defect Breakdown by Class

| Defect Class | Category | Tartu Count | Tartu Precision | Riga Count |
|---|---|---:|---:|---:|
| Disconnected walkway island | topology | 39 | 90.0% | 335 |
| Missing road crossing | topology | 24 | 100.0% | 288 |
| Near-miss / un-noded junction | topology | 147 | 91.7% | 640 |
| Authoritative-vs-OSM mismatch | conflation | 213 | 100.0% | 230 |
| Missing pedestrian semantics | semantics | 598 | 91.7% | 5,579 |
| Building reach gap | accessibility | 25 | 75.0% | 1,589 |

## Cycling Defect Breakdown by Class

| Cycling Defect Class | Category | Tartu Count | Riga Count |
|---|---|---:|---:|
| Disconnected bikeway island | continuity | 55 | 144 |
| Unprotected >=50 km/h arterial | protection | 117 | 1,325 |
| Steps / dismount barrier | barrier | 83 | 208 |
| Registered bikeway missing in OSM | conflation | 338 | 50 |
| Rough or untagged bike surface | surface | 27 | 54 |
| Dedicated bikeway reach gap | accessibility | 34 | 644 |

## Key Findings

### Two-City Network Quality Benchmark

Across the two Baltic test cities, Tartu scores 84.7/100 on walking network quality (1,046 walk defects across 1,155.1 km) and 83.5/100 on cycling (654 cycling defects across 6 classes), while Riga scores 74.0/100 on walking (8,661 walk defects across 6,505.2 km) and 54.7/100 on cycling (2,425 cycling defects).

**Evidence:** [mode_scorecard](data/derived/mode-scorecard.csv) · [city_scorecard](data/derived/city-scorecard.csv) · [cycling_scorecard](data/derived/cycling-scorecard.csv) · [defect_class_summary](data/derived/defect-class-summary.csv) · [cycling_defect_class_summary](data/derived/cycling-defect-class-summary.csv)

> **Caveat:** Riga's conflation score (61.7 vs Tartu's 91.6) reflects narrower scope in Riga's open authoritative street register (named streets and cycleways without park/courtyard footpaths) rather than poorer OSM street completeness (95.2% of Riga authoritative streets match OSM within 20 m).

### Cycling Network Quality, National Laws & Real-Practice Access

Dedicated cycling networks are heavily fragmented—especially in Riga (165.3 km across 146 islands, only 14.9% in the main component, leaving 343.1 km / 80.9% of arterials unprotected) versus Tartu (145.6 km, 64.9% main component, 25.0 km arterial gaps). Consequently, 10-minute cycling reach to schools jumps dramatically when country-specific traffic laws and real Baltic riding practices (calm ≤30 km/h streets + legal arterial sidewalk fallback under Estonia's Liiklusseadus § 31–32 and Latvia's CSN) are modelled: Tartu rises from 51.5% (dedicated only) → 90.9% (legal low-stress) → 93.1% (everyday), and Riga rises from 18.9% → 77.0% → 86.8%.

**Evidence:** [cycling_scorecard](data/derived/cycling-scorecard.csv) · [cycling_district_summary](data/derived/cycling-district-summary.csv) · [cycling_stress_gaps](data/derived/cycling-stress-gaps.geojson)

> **Caveat:** Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional on hampered/unsafe carriageways and requires yielding to pedestrians at walking speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected arterials.

### Topology Defects & Pedestrian Accessibility Impact

Bridging candidate OSM topology defects (disconnected islands, missing road crossings, and near-miss junctions) improves walking access for up to 945 residents in Tartu (+336 newly within 5 min of GTFS transit, +598 newly within 15 min of a basic school) and up to 16,853 residents in Riga (+3,399 newly within 5 min of Rīgas Satiksme transit, +2,331 newly within 15 min of a general school).

**Evidence:** [city_scorecard](data/derived/city-scorecard.csv) · [district_summary](data/derived/district-summary.csv) · [tartu_defects](data/derived/tartu-defects.parquet) · [riga_defects](data/derived/riga-defects.parquet)

> **Caveat:** Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate topology bridges are physically passable; field or orthophoto verification is required before treating any candidate crossing as buildable.

### Pedestrian Semantic Completeness Gaps

Pedestrian lighting and surface tagging are the largest semantic gaps in both cities: Tartu tags surface on 82.4% and lighting on 32.8% of dedicated walkways (arterial sidewalk/parallel footway coverage 88.4%); Riga tags surface on 66.9% and lighting on 21.9% (arterial sidewalk/parallel footway coverage 88.1%).

**Evidence:** [city_scorecard](data/derived/city-scorecard.csv) · [defect_class_summary](data/derived/defect-class-summary.csv)

### Stratified Precision Audit (95% Wilson CI)

On Tartu's deterministic 72-defect stratified sample, cross-register desk auditing confirms 59 true positives, 6 false positives, and 7 unclear cases requiring orthophoto inspection, yielding 90.8% precision (95% Wilson CI: 81.3%–95.7%). Riga's 72-defect stratified sample is exported with LGIA orthophoto links and remains unreviewed (72 pending).

**Evidence:** [precision_audit](data/derived/precision-audit.csv) · [review_sample](data/derived/review-sample.csv)

> **Caveat:** Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto field confirmation of the 7 unclear cases and all 72 Riga sample items remains pending.

### Cross-City Portability Effort (Tartu → Riga)

Adapting the audit workflow from Tartu (EPSG:3301) to Riga (EPSG:3059) required 126 non-blank lines of city-specific adapter and YAML config (3.9% of total code) across 9 pinned open sources, with zero forks to the shared core engine (2025 LOC).

**Evidence:** [portability_metrics](data/derived/portability-metrics.csv)

## Warnings & Caveats

- **METHOD-001 (medium):** Tartu precision (90.8% on 65 decided of 72 sampled items) reflects cross-register desk auditing of OSM tags and ETAK/municipal geometry; orthophoto field confirmation of the 7 unclear items and all 72 Riga sample items remains pending. *Mitigation:* Use Tartu precision as desk-audit evidence and complete local orthophoto field confirmation for the 7 unclear Tartu items and 72 Riga sample items before municipal sign-off.
- **METHOD-002 (medium):** Topology-repaired accessibility gains are a sensitivity upper bound assuming all candidate crossing and gap bridges are physically passable. *Mitigation:* Treat topology-repaired accessibility deltas as a prioritization upper bound and inspect top-ranked missing crossings on orthophotos before planning civil works.
- **DATA-001 (low):** Riga's open authoritative street register covers named streets and cycleways without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap compared with Tartu's full ETAK topographic database. *Mitigation:* Compare cities primarily on authoritative-to-OSM coverage (97.4% Tartu vs 95.2% Riga) and topology/semantic/accessibility sub-scores rather than reverse path overlap alone.
- **METHOD-003 (medium):** Legal sidewalk cycling in Estonia (Liiklusseadus § 32) and Latvia (Ceļu satiksmes noteikumi) is conditional on hampered or unsafe carriageways and requires yielding to pedestrians at walking speed; high low-stress or everyday reach along unprotected arterials does not mean safe dedicated bike infrastructure exists. *Mitigation:* Use the high-stress arterial gap layer and dedicated-only reach alongside low-stress reach to prioritise protected bikeway corridors.

## Analytical Assumptions

- **A1:** Each city's geometry, distances, and graph lengths are measured strictly in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and EPSG:3059 (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery only. *(Rationale: Avoids Web Mercator or geographic degree distortion across two different Baltic UTM/TM zones.)*
- **A2:** OSM graph connectivity is constructed strictly from shared OSM node IDs, so geometrically crossing ways without a shared node remain disconnected in the as-mapped routing graph. *(Rationale: Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave and ensures un-noded crossings surface as genuine routing defects.)*
- **A3:** Walkable OSM edges exclude ways with foot=no/private/use_sidepath, access=no/private (unless foot is explicitly permitted), and streets tagged sidewalk=separate. *(Rationale: Preserves OSM pedestrian access semantics and avoids double-routing pedestrians onto carriageways when separate sidewalks exist.)*
- **A4:** Missing road crossings are flagged only where dedicated non-step walkway dead-ends face across a carriageway within 6–26 m, have no mapped OSM crossing node within 14 m, and incur a >120 m graph detour or disconnection. *(Rationale: The detour and existing-crossing filters eliminate trivial driveway stubs and already-mapped crosswalks.)*
- **A5:** Walking speed is 4.8 km/h (80 m/min) with canonical thresholds of 5 min (400 m) to public transit stops and 15 min (1,200 m) to general-education schools, including straight-line building-to-node snap distances. *(Rationale: Standard urban planning walking speed and thresholds, consistent with tartu-school-walk; sensitivity thresholds of 10 and 20 minutes are also computed.)*
- **A6:** The topology-repaired accessibility scenario adds candidate repair bridges for Classes 1–3 (short island gaps <= 25 m, missing crossings, and near-miss/un-noded junctions) as an upper-bound sensitivity test. *(Rationale: Quantifies the maximum resident benefit of fixing topology defects; physical feasibility of each crossing must be verified on orthophoto or in the field.)*
- **A7:** Population from each 1 km official statistical grid cell is allocated dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu and equally across authoritative municipal address points inside each cell in Riga. *(Rationale: Uses the highest-resolution open authoritative population and residential location registers available in each country.)*
- **A8:** Authoritative conflation compares Tartu against both ETAK e_501_tee_j (streets, paths, walkways) and municipal LI_kergliiklusteed, whereas Riga is compared against municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg excluding planned corridors). *(Rationale: Uses the best open authoritative network register published by each city; scope differences in courtyard/park path coverage are reported explicitly in findings.)*
- **A9:** Tartu's 72-item stratified review sample was audited via cross-register desk inspection of OSM tags and authoritative ETAK/municipal geometry; Riga's 72-item sample is preserved as unreviewed pending local orthophoto inspection. *(Rationale: Maintains strict audit honesty: verified evidence is recorded per feature and unreviewed items remain explicitly unreviewed rather than assumed true.)*
- **A10:** Cycling quality and 10-minute accessibility are modelled across three nested regimes grounded in national traffic law and real Baltic riding practice: (1) dedicated_only (cycleways and bicycle-designated paths, 18/14 km/h), (2) legal_low_stress (adding calm <=30 km/h residential/living streets at 15 km/h plus legal arterial-adjacent sidewalk fallback under Estonia's Liiklusseadus § 31–32 at 10 km/h and Latvia's CSN at 9 km/h), and (3) everyday_practical (adding legally permitted urban arterial carriageways at 11.5–12 km/h and general sidewalk fallback). *(Rationale: Evaluating dedicated infrastructure alone understates real-world cycling reach in cities where formal bikeways are fragmented, while evaluating everyday riding alone hides high-stress arterial gaps and pedestrian-cyclist conflicts.)*

## Provenance & Machine-Readable Artifacts

- [Interactive Dashboard](dashboard.html)
- [Canonical Manifest (`project.yaml`)](project.yaml)
- [Validation Report (`validation/latest-report.json`)](validation/latest-report.json)
- [Machine-Readable OpenMapStack Findings (`delivery/findings.md`)](delivery/findings.md)
- [Benchmark Scorecard JSON (`data/derived/benchmark-scores.json`)](data/derived/benchmark-scores.json)
- [OpenMapBench Task Pack (`benchmark/README.md`)](benchmark/README.md)
