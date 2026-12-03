---
schema: openmapstack-findings/v1
project_id: urban-network-audit
question: How accurately do OpenStreetMap street, walkway, and cycling networks represent
  active-mobility infrastructure compared with open authoritative municipal and national
  registers (including Tallinn TAR and prepared walkway centerlines) across Tartu,
  Tallinn, and Riga, how do topology defects and national traffic laws shape transit
  and school accessibility, and how cleanly does one shared engine port across cities?
run_id: run-20261130-172746
scope: Urban neighbourhoods of Tartu (18 districts, EPSG:3301), Tallinn (84 asumid,
  EPSG:3301), and Riga (58 apkaimes, EPSG:3059).
validation:
  status: warning
  checks:
  - id: geometry_valid
    status: passed
  - id: crs_known
    status: passed
  - id: layers_within_aoi
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_defect_id
    status: passed
  - id: source_semantics_verified
    status: passed
  - id: source_result_complete
    status: passed
  - id: overrides_applied
    status: passed
  - id: manifest_graph_resolves
    status: passed
  - id: view_controls_match_pipeline
    status: passed
  - id: repaired_accessibility_monotonic
    status: passed
  - id: all_six_defect_classes_detected
    status: passed
  - id: tartu_precision_above_target
    status: passed
  - id: riga_precision_review_status
    status: not_testable
  - id: tallinn_precision_review_status
    status: not_testable
  - id: portability_thin_adapter
    status: passed
  - id: cycling_tiers_monotonic
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:5eabda27ccc5db37690b6c98a8f8d0f221acb481f92d8e6e85e41cd994f54ccb
assumptions:
- id: A1
  statement: 'Each city''s geometry, distances, and graph lengths are measured strictly
    in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and Tallinn,
    and EPSG:3059 (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery
    only.'
  rationale: Avoids Web Mercator or geographic degree distortion across two different
    Baltic UTM/TM zones.
- id: A2
  statement: OSM graph connectivity is constructed strictly from shared OSM node IDs,
    so geometrically crossing ways without a shared node remain disconnected in the
    as-mapped routing graph.
  rationale: Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave
    and ensures un-noded crossings surface as genuine routing defects.
- id: A3
  statement: Walkable OSM edges exclude ways with foot=no/private/use_sidepath and
    access=no/private (unless foot is explicitly permitted). Streets tagged sidewalk=separate
    without foot=use_sidepath remain connected in the walkable graph.
  rationale: Matches standard OSM pedestrian routing semantics (Valhalla/OSRM); sidewalk=separate
    indicates separately mapped sidewalks without legally forbidding crossings or
    artificially severing slip-lanes and driveways into false islands.
- id: A4
  statement: Missing road crossings are flagged only where dedicated non-step walkway
    dead-ends face across a carriageway within 6–26 m, have no mapped OSM crossing
    node within 14 m, and incur a >120 m graph detour or disconnection.
  rationale: The detour and existing-crossing filters eliminate trivial driveway stubs
    and already-mapped crosswalks.
- id: A5
  statement: Walking speed is 4.8 km/h (80 m/min) with canonical thresholds of 5 min
    (400 m) to public transit stops and 15 min (1,200 m) to general-education schools,
    including straight-line building-to-node snap distances.
  rationale: Standard urban planning walking speed and thresholds, consistent with
    tartu-school-walk; sensitivity thresholds of 10 and 20 minutes are also computed.
- id: A6
  statement: The topology-repaired accessibility scenario adds candidate repair bridges
    for Classes 1–3 (short island gaps <= 25 m, missing crossings, and near-miss/un-noded
    junctions) as an upper-bound sensitivity test.
  rationale: Quantifies the maximum resident benefit of fixing topology defects; physical
    feasibility of each crossing must be verified on orthophoto or in the field.
- id: A7
  statement: Population from each 1 km official statistical grid cell is allocated
    dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu,
    ETAK+EHR residential buildings (net floor area or footprint × floors) in Tallinn,
    and equally across authoritative municipal address points in Riga.
  rationale: Uses the highest-resolution open authoritative population and residential
    location registers available in each country.
- id: A8
  statement: Authoritative conflation compares Tartu against ETAK e_501_tee_j and
    municipal LI_kergliiklusteed; Tallinn against public TAR t10_31_t2navav6rk, prepared
    paved walkway centerlines derived from TAR t02_51_maakate (tyyp_id=410), and municipal/state
    cycleway registers (Kergliiklusteed Tallinnas + ETAK/Teeregister); and Riga against
    municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg
    excluding planned corridors).
  rationale: Uses the best open authoritative network register published by each city;
    scope differences in courtyard/park path coverage are reported explicitly in findings.
- id: A9
  statement: Tartu's 72-item stratified review sample was audited via cross-register
    desk inspection of OSM tags and authoritative ETAK/municipal geometry; Tallinn's
    and Riga's 72-item samples are preserved as unreviewed pending local orthophoto
    inspection.
  rationale: 'Maintains strict audit honesty: verified evidence is recorded per feature
    and unreviewed items remain explicitly unreviewed rather than assumed true.'
- id: A10
  statement: 'Cycling quality and 10-minute accessibility are modelled across three
    nested regimes grounded in national traffic law and real Baltic riding practice:
    (1) dedicated_only (cycleways and bicycle-designated paths, 18/14 km/h), (2) legal_low_stress
    (adding calm <=30 km/h residential/living streets at 15 km/h plus legal arterial-adjacent
    sidewalk fallback under Estonia''s Liiklusseadus § 31–32 at 10 km/h and Latvia''s
    CSN at 9 km/h), and (3) everyday_practical (adding legally permitted urban arterial
    carriageways at 11.5–12 km/h and general sidewalk fallback).'
  rationale: Evaluating dedicated infrastructure alone understates real-world cycling
    reach in cities where formal bikeways are fragmented, while evaluating everyday
    riding alone hides high-stress arterial gaps and pedestrian-cyclist conflicts.
warnings:
- id: METHOD-001
  severity: medium
  layer: tartu_defects
  issue: desk_audit_not_field_survey
  statement: Tartu precision (90.8% on 65 decided of 72 sampled items) reflects cross-register
    desk auditing of OSM tags and ETAK/municipal geometry; orthophoto field confirmation
    of the 7 unclear items and all 72 Riga sample items remains pending.
  mitigation: Use Tartu precision as desk-audit evidence and complete local orthophoto
    field confirmation for the 7 unclear Tartu items and 72 Riga sample items before
    municipal sign-off.
- id: METHOD-002
  severity: medium
  layer: districts_summary
  issue: repaired_graph_upper_bound
  statement: Topology-repaired accessibility gains are a sensitivity upper bound assuming
    all candidate crossing and gap bridges are physically passable.
  mitigation: Treat topology-repaired accessibility deltas as a prioritization upper
    bound and inspect top-ranked missing crossings on orthophotos before planning
    civil works.
- id: DATA-001
  severity: low
  layer: riga_defects
  issue: authoritative_register_scope_difference
  statement: Riga's open authoritative street register covers named streets and cycleways
    without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap
    compared with Tartu's full ETAK topographic database.
  mitigation: Compare cities primarily on authoritative-to-OSM coverage (97.4% Tartu
    vs 95.2% Riga) and topology/semantic/accessibility sub-scores rather than reverse
    path overlap alone.
- id: METHOD-003
  severity: medium
  layer: cycling_stress_gaps
  issue: cycling_sidewalk_fallback_conditional
  statement: Legal sidewalk cycling in Estonia (Liiklusseadus § 32) and Latvia (Ceļu
    satiksmes noteikumi) is conditional on hampered or unsafe carriageways and requires
    yielding to pedestrians at walking speed; high low-stress or everyday reach along
    unprotected arterials does not mean safe dedicated bike infrastructure exists.
  mitigation: Use the high-stress arterial gap layer and dedicated-only reach alongside
    low-stress reach to prioritise protected bikeway corridors.
- id: DATA-002
  severity: low
  layer: tallinn_defects
  issue: tallinn_tar_sidewalk_granularity
  statement: Tallinn's authoritative network includes 77,605 TAR polygon-derived paved
    walkway centerlines (1,774 km), making Tallinn's authoritative-vs-OSM conflation
    benchmark substantially more granular than Tartu's ETAK or Riga's named street
    register.
  mitigation: Interpret Tallinn's higher conflation mismatch count (2,199) as genuine
    sidewalk-detail gaps in OSM (especially along wide boulevards and courtyards)
    rather than missing streets.
findings:
- id: three_city_benchmark
  statement: Across the three Baltic cities, Tallinn leads slightly on both modes
    (86.6/100 walking across 4,120.8 km with 5,845 walk defects; 86.0/100 cycling
    with 1,713 cycling defects), closely followed by Tartu (84.7/100 walking, 1,039
    defects; 84.1/100 cycling, 608 defects), while Riga trails on both walking (74.6/100,
    8,469 defects) and especially cycling (57.3/100, 2,318 defects).
  evidence:
  - mode_scorecard
  - city_scorecard
  - cycling_scorecard
  - defect_class_summary
  - cycling_defect_class_summary
  limitations:
  - 'Authoritative network scope differs by city: Tallinn includes 77,605 TAR polygon-derived
    paved walkway centerlines (1,774 km), Tartu combines national ETAK roads/paths
    with municipal LI_kergliiklusteed, and Riga''s open street register covers named
    streets and built cycleways without courtyard/park footpaths.'
- id: tallinn_tar_conflation
  statement: Conflating OSM against Tallinn's public TAR street register (t10_31_t2navav6rk,
    31,756 axes) plus the prepared paved walkway centerline network derived from TAR
    t02_51_maakate polygons (77,605 centerlines / 1,774 km) and municipal/state cycleway
    registers (4,480 segments) matches 94.1% of authoritative length within 20 m while
    flagging 2,195 walking conflation mismatches (mostly unmapped curbside sidewalks
    and courtyard walkways in OSM) and 90.1% OSM match on registered cycleways.
  evidence:
  - city_scorecard
  - defect_class_summary
  - tallinn_defects
  - tallinn_cycling_defects
  limitations:
  - Tallinn's prepared TAR walkway centerlines represent individual curbside sidewalks
    on both sides of streets; OSM streets with sidewalk tags but no separately drawn
    footway can still fall within 20 m of the carriageway centerline, whereas wide
    boulevards (>20 m) surface as conflation mismatches.
- id: cycling_network_and_law_gap
  statement: 'Dedicated cycling continuity varies sharply across the three cities:
    Tallinn has 509.4 km (81.3% main component, 90.5 km unprotected arterials), Tartu
    has 156.5 km (62.2% main component, 21.6 km gaps), and Riga has 184.3 km fragmented
    across 146 islands (15.3% main, 319.6 km / 77.7% of arterials unprotected). Modelling
    country-specific traffic laws and everyday riding practices (Estonia''s Liiklusseadus
    § 31–32 and Latvia''s CSN) lifts 10-minute cycling access to schools from 53.8%
    → 91.1% → 93.2% in Tartu, 66.9% → 92.8% → 97.8% in Tallinn, and 22.6% → 77.8%
    → 86.8% in Riga.'
  evidence:
  - cycling_scorecard
  - cycling_district_summary
  - cycling_stress_gaps
  limitations:
  - Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional
    on hampered/unsafe carriageways and requires yielding to pedestrians at walking
    speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected
    arterials.
- id: topology_accessibility_impact
  statement: Bridging candidate OSM topology defects (disconnected islands, missing
    road crossings, and near-miss junctions) improves walking access for up to 927
    residents in Tartu (+336 within 5 min transit, +598 within 15 min school), up
    to 9,060 residents in Tallinn (+2,487 transit, +2,793 school), and up to 12,201
    residents in Riga (+3,092 transit, +1,944 school).
  evidence:
  - city_scorecard
  - district_summary
  - tartu_defects
  - tallinn_defects
  - riga_defects
  limitations:
  - Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate
    topology bridges are physically passable; field or orthophoto verification is
    required before treating any candidate crossing as buildable.
- id: semantic_completeness_gap
  statement: 'Pedestrian lighting and surface tagging are the largest semantic gaps
    across all three cities: surface/lighting tagging on dedicated walkways is 82.4%/32.8%
    in Tartu, 76.7%/43.2% in Tallinn, and 66.9%/21.9% in Riga (arterial sidewalk/parallel
    footway coverage: 88.8% Tartu, 93.2% Tallinn, 89.3% Riga).'
  evidence:
  - city_scorecard
  - defect_class_summary
- id: precision_audit
  statement: 'On Tartu''s deterministic 72-defect stratified sample, cross-register
    desk auditing confirms 58 true positives, 7 false positives, and 7 unclear cases,
    yielding 89.2% precision (95% Wilson CI: 79.4%–94.7%). Deterministic 72-defect
    stratified samples for Tallinn (72 pending, Maa-amet orthophoto links) and Riga
    (72 pending, LGIA orthophoto links) are exported and kept explicitly unreviewed.'
  evidence:
  - precision_audit
  - review_sample
  limitations:
  - Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto
    confirmation of Tartu's 7 unclear cases plus all 72 Tallinn and 72 Riga sample
    items remains pending.
- id: portability_effort
  statement: Scaling the shared audit core (2074 LOC, zero forks) from Tartu to Tallinn
    and Riga required only 162 LOC (4.8% share) for Tallinn (10 pinned TAR/ETAK/GTFS/OSM
    sources) and 126 LOC (3.8% share) for Riga (9 pinned open sources).
  evidence:
  - portability_metrics
evidence:
  mode_scorecard:
    definition:
      path: data/derived/mode-scorecard.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - mode
        columns:
        - name: city_name
          type: string
          label: City
        - name: mode_label
          type: string
          label: Mode
        - name: overall_score
          type: number
          label: Mode score
          unit: /100
        - name: subscore_1
          type: number
          label: Continuity / Topo
          unit: /100
        - name: subscore_2
          type: number
          label: Protection / Align
          unit: /100
        - name: subscore_3
          type: number
          label: Surface / Sem
          unit: /100
        - name: subscore_4
          type: number
          label: Access
          unit: /100
        - name: defects_total
          type: number
          label: Defects
        - name: primary_network_km
          type: number
          label: Core net
          unit: km
        - name: transit_access_pct
          type: number
          label: Transit
          unit: '%'
        - name: school_access_pct
          type: number
          label: School
          unit: '%'
    files:
    - path: data/derived/mode-scorecard.csv
      sha256: sha256:e733e4cc4bb09dd49fd979164b6c762a5140327546ede0d9f8a986d4e93678c1
    - path: data/derived/mode-scorecard.xlsx
      sha256: sha256:d2ca2f34ded579ac2f2d7155c7b6e2020a1431710d9d204fce1ae593d37f9636
  city_scorecard:
    definition:
      path: data/derived/city-scorecard.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        columns:
        - name: city_name
          type: string
          label: City
        - name: analysis_crs
          type: string
          label: CRS
        - name: overall_quality_index
          type: number
          label: Quality index
          unit: /100
        - name: topology_score
          type: number
          label: Topology
          unit: /100
        - name: conflation_score
          type: number
          label: Alignment
          unit: /100
        - name: semantic_score
          type: number
          label: Semantics
          unit: /100
        - name: accessibility_score
          type: number
          label: Access
          unit: /100
        - name: osm_walkable_km
          type: number
          label: OSM walkable
          unit: km
        - name: total_defects
          type: number
          label: Total defects
        - name: topology_defects
          type: number
          label: Topology defects
        - name: auth_matched_osm_pct
          type: number
          label: Auth in OSM
          unit: '%'
        - name: transit_5min_raw_pct
          type: number
          label: Transit ≤5m
          unit: '%'
        - name: school_15min_raw_pct
          type: number
          label: School ≤15m
          unit: '%'
        - name: residents_helped_by_repairs
          type: number
          label: Residents helped
        - name: sample_precision_pct
          type: number
          label: Precision
          unit: '%'
    files:
    - path: data/derived/city-scorecard.csv
      sha256: sha256:7b963e59ddfe880ea337e22d844a906a304bbe2a524b0287abb4b6182874a461
    - path: data/derived/city-scorecard.xlsx
      sha256: sha256:52bfe4fe777f19a18d09d58029b53986d8a47e53b9c1b9fc355fc70db83702a8
  cycling_scorecard:
    definition:
      path: data/derived/cycling-scorecard.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        columns:
        - name: city_name
          type: string
          label: City
        - name: cycling_quality_index
          type: number
          label: Cycle index
          unit: /100
        - name: continuity_score
          type: number
          label: Continuity
          unit: /100
        - name: protection_score
          type: number
          label: Protection
          unit: /100
        - name: register_surface_score
          type: number
          label: Reg. & surf.
          unit: /100
        - name: law_access_score
          type: number
          label: Law access
          unit: /100
        - name: cycling_defects_total
          type: number
          label: Cycle defects
        - name: dedicated_cycle_km
          type: number
          label: Dedicated
          unit: km
        - name: dedicated_main_comp_pct
          type: number
          label: Main comp.
          unit: '%'
        - name: dedicated_islands
          type: number
          label: Islands
        - name: arterial_protected_pct
          type: number
          label: Arterials prot.
          unit: '%'
        - name: arterial_gap_km
          type: number
          label: Arterial gaps
          unit: km
        - name: auth_cycleway_in_osm_pct
          type: number
          label: Auth in OSM
          unit: '%'
        - name: school_10min_dedicated_pct
          type: number
          label: School 10m ded.
          unit: '%'
        - name: school_10min_low_stress_pct
          type: number
          label: School 10m law
          unit: '%'
        - name: school_10min_everyday_pct
          type: number
          label: School 10m real
          unit: '%'
        - name: transit_10min_low_stress_pct
          type: number
          label: Transit 10m law
          unit: '%'
    files:
    - path: data/derived/cycling-scorecard.csv
      sha256: sha256:ea6a3b2cf41594438d7ce38b7caddd69f95816a810ab533d43d6146babac9a51
    - path: data/derived/cycling-scorecard.xlsx
      sha256: sha256:ccc24f281bd6f3521c2dd085ed654df7f4834ddbe014494ace03de1848e9ce98
  defect_class_summary:
    definition:
      path: data/derived/defect-class-summary.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - defect_class
        columns:
        - name: label
          type: string
          label: Defect class
        - name: category
          type: string
          label: Category
        - name: defect_count
          type: number
          label: Count
        - name: residents_within_150m
          type: number
          label: Residents ≤150 m
        - name: median_severity
          type: number
          label: Median sev.
        - name: reviewed_count
          type: number
          label: Reviewed
        - name: precision_pct
          type: number
          label: Precision
          unit: '%'
    files:
    - path: data/derived/defect-class-summary.csv
      sha256: sha256:bf7027f9404249cf9c473241717f8eea596b081e0afb3e147fbc0874ea3a29a5
    - path: data/derived/defect-class-summary.xlsx
      sha256: sha256:4d87f74af11a0df7048aa55e1a4979993648bed7a329c935cf7e20d2ffe72327
  cycling_defect_class_summary:
    definition:
      path: data/derived/cycling-defect-class-summary.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - defect_class
        columns:
        - name: label
          type: string
          label: Cycling defect class
        - name: category
          type: string
          label: Category
        - name: defect_count
          type: number
          label: Count
        - name: residents_within_200m
          type: number
          label: Residents ≤200 m
        - name: median_severity
          type: number
          label: Median sev.
    files:
    - path: data/derived/cycling-defect-class-summary.csv
      sha256: sha256:9fc08d5e265ac8a7e6e92c823901f32e1d0dad69c1420c56e1bbfdbccfe03f71
    - path: data/derived/cycling-defect-class-summary.xlsx
      sha256: sha256:8e0efe8d67cdbe7d4021bbcee58c1185def655502dcf76fcc255c2704c85f8f3
  tallinn_defects:
    definition:
      path: data/derived/tallinn-defects.parquet
      format: GeoParquet (EPSG:3301)
      generated_by: export_results
    files:
    - path: data/derived/tallinn-defects.parquet
      sha256: sha256:bde1614080ad85258ce438101b09120a7c037200fdae0da28716e660bf33b749
  tallinn_cycling_defects:
    definition:
      path: data/derived/tallinn-cycling-defects.parquet
      format: GeoParquet (EPSG:3301)
      generated_by: export_results
    files:
    - path: data/derived/tallinn-cycling-defects.parquet
      sha256: sha256:9eb14f800789db3b24867e2f55730393bad04ecbb733cbedffc2a8da56c9136b
  cycling_district_summary:
    definition:
      path: data/derived/cycling-district-summary.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - district_name
        columns:
        - name: district_name
          type: string
          label: District
        - name: residents_est
          type: number
          label: Residents
        - name: cycling_defects_total
          type: number
          label: Cycle defects
        - name: cycling_defects_per_km2
          type: number
          label: Density
          unit: /km²
        - name: dedicated_cycle_km
          type: number
          label: Dedicated
          unit: km
        - name: arterial_gap_km
          type: number
          label: Arterial gaps
          unit: km
        - name: pop_near_dedicated_250m_pct
          type: number
          label: ≤250 m ded.
          unit: '%'
        - name: school_10min_dedicated_pct
          type: number
          label: Sch 10m ded.
          unit: '%'
        - name: school_10min_low_stress_pct
          type: number
          label: Sch 10m law
          unit: '%'
        - name: school_10min_everyday_pct
          type: number
          label: Sch 10m real
          unit: '%'
    files:
    - path: data/derived/cycling-district-summary.csv
      sha256: sha256:5479807f81253b737bed6505bf9377a2ba614d5d4722617db1fe91640438986e
    - path: data/derived/cycling-district-summary.xlsx
      sha256: sha256:fb5081793d7771a1950759e9c938454343864f19afb5e9a38849d438e0831f6b
  cycling_stress_gaps:
    definition:
      path: data/derived/cycling-stress-gaps.geojson
      format: GeoJSON (EPSG:4326)
      generated_by: export_results
    files:
    - path: data/derived/cycling-stress-gaps.geojson
      sha256: sha256:2b91c8c7bde50c567cfb362b7732e8573166623bcce50ecfaa69ff51f15e6308
  district_summary:
    definition:
      path: data/derived/district-summary.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - district_name
        columns:
        - name: district_name
          type: string
          label: District
        - name: residents_est
          type: number
          label: Residents
        - name: defects_total
          type: number
          label: Defects
        - name: defects_per_km2
          type: number
          label: Density
          unit: /km²
        - name: topology_defects
          type: number
          label: Topology
        - name: auth_osm_mismatch
          type: number
          label: Auth mismatch
        - name: missing_semantics
          type: number
          label: Semantics
        - name: building_reach_gap
          type: number
          label: Reach gap
        - name: transit_5min_raw_pct
          type: number
          label: Transit ≤5m
          unit: '%'
        - name: school_15min_raw_pct
          type: number
          label: School ≤15m
          unit: '%'
    files:
    - path: data/derived/district-summary.csv
      sha256: sha256:5069d0d3aec09b1fdaf5386e291b96b08e227a40cbc8c7e5a90ed60623fd6238
    - path: data/derived/district-summary.xlsx
      sha256: sha256:3fe4f3db0ecadac0d1e8b9e1dd94468173938dced7f7854d6fc3f6c4d1775312
  tartu_defects:
    definition:
      path: data/derived/tartu-defects.parquet
      format: GeoParquet (EPSG:3301)
      generated_by: export_results
    files:
    - path: data/derived/tartu-defects.parquet
      sha256: sha256:0f2ad9004ee41c59c2a75cdbe53590b0afcfeddd76ee2c53a12ad6e597a73100
  riga_defects:
    definition:
      path: data/derived/riga-defects.parquet
      format: GeoParquet (EPSG:3059)
      generated_by: export_results
    files:
    - path: data/derived/riga-defects.parquet
      sha256: sha256:e71a9b62beefeace908bbb0dd2e23114099ae147e68c821bd54b7ba2141ffd8e
  precision_audit:
    definition:
      path: data/derived/precision-audit.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        - defect_class
        columns:
        - name: city_id
          type: string
          label: City
        - name: defect_class
          type: string
          label: Class
        - name: sampled
          type: number
          label: Sampled
        - name: reviewed
          type: number
          label: Reviewed
        - name: true_positive
          type: number
          label: TP
        - name: false_positive
          type: number
          label: FP
        - name: unclear
          type: number
          label: Unclear
        - name: precision_pct
          type: number
          label: Precision
          unit: '%'
        - name: ci95_low_pct
          type: number
          label: CI low
          unit: '%'
        - name: ci95_high_pct
          type: number
          label: CI high
          unit: '%'
    files:
    - path: data/derived/precision-audit.csv
      sha256: sha256:9020c0fa1caad60c015f6643dc43530a1018b71982a04f0619e37d146fb5c8a9
    - path: data/derived/precision-audit.xlsx
      sha256: sha256:a9343479d14269de3f9cdc81a613115101ddf39d05f79615ba6cbec6a4f6f7f4
  review_sample:
    definition:
      path: data/derived/review-sample.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - defect_id
        columns:
        - name: defect_id
          type: string
          label: ID
        - name: defect_class
          type: string
          label: Class
        - name: district_name
          type: string
          label: District
        - name: severity_score
          type: number
          label: Sev.
        - name: review_verdict
          type: string
          label: Verdict
        - name: evidence_note
          type: string
          label: Audit note
    files:
    - path: data/derived/review-sample.csv
      sha256: sha256:2e195eb790a8689d77a316ff9110ec58556af1dc1062a5e2a52c02bf3454fe69
    - path: data/derived/review-sample.xlsx
      sha256: sha256:53ffe1da87f8e3fef4d3555cae0ff434ce765e380241afb958f4766293c7b5b5
  portability_metrics:
    definition:
      path: data/derived/portability-metrics.csv
      format: CSV
      kind: table
      generated_by: export_results
      downloads:
      - csv
      - xlsx
      table:
        key:
        - city_id
        columns:
        - name: city_id
          type: string
          label: City
        - name: shared_core_loc
          type: number
          label: Shared core
          unit: LOC
        - name: city_adapter_py_loc
          type: number
          label: City adapter
          unit: LOC
        - name: city_config_yaml_loc
          type: number
          label: City config
          unit: LOC
        - name: city_specific_share_pct
          type: number
          label: City share
          unit: '%'
        - name: core_forks
          type: number
          label: Core forks
        - name: pinned_sources_count
          type: number
          label: Pinned sources
    files:
    - path: data/derived/portability-metrics.csv
      sha256: sha256:dc61df23bd087d47e1b853dc01d0aa851cf406098f03730669df13ec29e83527
    - path: data/derived/portability-metrics.xlsx
      sha256: sha256:c04d2318c64793df2def53e402b387aa41e09738469d27c142f57a88831426ce
---
# Findings

How accurately do OpenStreetMap street, walkway, and cycling networks represent active-mobility infrastructure compared with open authoritative municipal and national registers (including Tallinn TAR and prepared walkway centerlines) across Tartu, Tallinn, and Riga, how do topology defects and national traffic laws shape transit and school accessibility, and how cleanly does one shared engine port across cities?

Scope: Urban neighbourhoods of Tartu (18 districts, EPSG:3301), Tallinn (84 asumid, EPSG:3301), and Riga (58 apkaimes, EPSG:3059).. Run: `run-20261130-172746`. Validation: **warning**.

## three_city_benchmark

Across the three Baltic cities, Tallinn leads slightly on both modes (86.6/100 walking across 4,120.8 km with 5,845 walk defects; 86.0/100 cycling with 1,713 cycling defects), closely followed by Tartu (84.7/100 walking, 1,039 defects; 84.1/100 cycling, 608 defects), while Riga trails on both walking (74.6/100, 8,469 defects) and especially cycling (57.3/100, 2,318 defects).

Evidence:

- [mode_scorecard](../data/derived/mode-scorecard.csv)
- [mode_scorecard (xlsx)](../data/derived/mode-scorecard.xlsx)
- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [cycling_scorecard](../data/derived/cycling-scorecard.csv)
- [cycling_scorecard (xlsx)](../data/derived/cycling-scorecard.xlsx)
- [defect_class_summary](../data/derived/defect-class-summary.csv)
- [defect_class_summary (xlsx)](../data/derived/defect-class-summary.xlsx)
- [cycling_defect_class_summary](../data/derived/cycling-defect-class-summary.csv)
- [cycling_defect_class_summary (xlsx)](../data/derived/cycling-defect-class-summary.xlsx)

Limitation: Authoritative network scope differs by city: Tallinn includes 77,605 TAR polygon-derived paved walkway centerlines (1,774 km), Tartu combines national ETAK roads/paths with municipal LI_kergliiklusteed, and Riga's open street register covers named streets and built cycleways without courtyard/park footpaths.

## tallinn_tar_conflation

Conflating OSM against Tallinn's public TAR street register (t10_31_t2navav6rk, 31,756 axes) plus the prepared paved walkway centerline network derived from TAR t02_51_maakate polygons (77,605 centerlines / 1,774 km) and municipal/state cycleway registers (4,480 segments) matches 94.1% of authoritative length within 20 m while flagging 2,195 walking conflation mismatches (mostly unmapped curbside sidewalks and courtyard walkways in OSM) and 90.1% OSM match on registered cycleways.

Evidence:

- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [defect_class_summary](../data/derived/defect-class-summary.csv)
- [defect_class_summary (xlsx)](../data/derived/defect-class-summary.xlsx)
- [tallinn_defects](../data/derived/tallinn-defects.parquet)
- [tallinn_cycling_defects](../data/derived/tallinn-cycling-defects.parquet)

Limitation: Tallinn's prepared TAR walkway centerlines represent individual curbside sidewalks on both sides of streets; OSM streets with sidewalk tags but no separately drawn footway can still fall within 20 m of the carriageway centerline, whereas wide boulevards (>20 m) surface as conflation mismatches.

## cycling_network_and_law_gap

Dedicated cycling continuity varies sharply across the three cities: Tallinn has 509.4 km (81.3% main component, 90.5 km unprotected arterials), Tartu has 156.5 km (62.2% main component, 21.6 km gaps), and Riga has 184.3 km fragmented across 146 islands (15.3% main, 319.6 km / 77.7% of arterials unprotected). Modelling country-specific traffic laws and everyday riding practices (Estonia's Liiklusseadus § 31–32 and Latvia's CSN) lifts 10-minute cycling access to schools from 53.8% → 91.1% → 93.2% in Tartu, 66.9% → 92.8% → 97.8% in Tallinn, and 22.6% → 77.8% → 86.8% in Riga.

Evidence:

- [cycling_scorecard](../data/derived/cycling-scorecard.csv)
- [cycling_scorecard (xlsx)](../data/derived/cycling-scorecard.xlsx)
- [cycling_district_summary](../data/derived/cycling-district-summary.csv)
- [cycling_district_summary (xlsx)](../data/derived/cycling-district-summary.xlsx)
- [cycling_stress_gaps](../data/derived/cycling-stress-gaps.geojson)

Limitation: Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional on hampered/unsafe carriageways and requires yielding to pedestrians at walking speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected arterials.

## topology_accessibility_impact

Bridging candidate OSM topology defects (disconnected islands, missing road crossings, and near-miss junctions) improves walking access for up to 927 residents in Tartu (+336 within 5 min transit, +598 within 15 min school), up to 9,060 residents in Tallinn (+2,487 transit, +2,793 school), and up to 12,201 residents in Riga (+3,092 transit, +1,944 school).

Evidence:

- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [district_summary](../data/derived/district-summary.csv)
- [district_summary (xlsx)](../data/derived/district-summary.xlsx)
- [tartu_defects](../data/derived/tartu-defects.parquet)
- [tallinn_defects](../data/derived/tallinn-defects.parquet)
- [riga_defects](../data/derived/riga-defects.parquet)

Limitation: Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate topology bridges are physically passable; field or orthophoto verification is required before treating any candidate crossing as buildable.

## semantic_completeness_gap

Pedestrian lighting and surface tagging are the largest semantic gaps across all three cities: surface/lighting tagging on dedicated walkways is 82.4%/32.8% in Tartu, 76.7%/43.2% in Tallinn, and 66.9%/21.9% in Riga (arterial sidewalk/parallel footway coverage: 88.8% Tartu, 93.2% Tallinn, 89.3% Riga).

Evidence:

- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [defect_class_summary](../data/derived/defect-class-summary.csv)
- [defect_class_summary (xlsx)](../data/derived/defect-class-summary.xlsx)

## precision_audit

On Tartu's deterministic 72-defect stratified sample, cross-register desk auditing confirms 58 true positives, 7 false positives, and 7 unclear cases, yielding 89.2% precision (95% Wilson CI: 79.4%–94.7%). Deterministic 72-defect stratified samples for Tallinn (72 pending, Maa-amet orthophoto links) and Riga (72 pending, LGIA orthophoto links) are exported and kept explicitly unreviewed.

Evidence:

- [precision_audit](../data/derived/precision-audit.csv)
- [precision_audit (xlsx)](../data/derived/precision-audit.xlsx)
- [review_sample](../data/derived/review-sample.csv)
- [review_sample (xlsx)](../data/derived/review-sample.xlsx)

Limitation: Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto confirmation of Tartu's 7 unclear cases plus all 72 Tallinn and 72 Riga sample items remains pending.

## portability_effort

Scaling the shared audit core (2074 LOC, zero forks) from Tartu to Tallinn and Riga required only 162 LOC (4.8% share) for Tallinn (10 pinned TAR/ETAK/GTFS/OSM sources) and 126 LOC (3.8% share) for Riga (9 pinned open sources).

Evidence:

- [portability_metrics](../data/derived/portability-metrics.csv)
- [portability_metrics (xlsx)](../data/derived/portability-metrics.xlsx)

## Assumptions and limitations

- Each city's geometry, distances, and graph lengths are measured strictly in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and Tallinn, and EPSG:3059 (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery only. Avoids Web Mercator or geographic degree distortion across two different Baltic UTM/TM zones.
- OSM graph connectivity is constructed strictly from shared OSM node IDs, so geometrically crossing ways without a shared node remain disconnected in the as-mapped routing graph. Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave and ensures un-noded crossings surface as genuine routing defects.
- Walkable OSM edges exclude ways with foot=no/private/use_sidepath and access=no/private (unless foot is explicitly permitted). Streets tagged sidewalk=separate without foot=use_sidepath remain connected in the walkable graph. Matches standard OSM pedestrian routing semantics (Valhalla/OSRM); sidewalk=separate indicates separately mapped sidewalks without legally forbidding crossings or artificially severing slip-lanes and driveways into false islands.
- Missing road crossings are flagged only where dedicated non-step walkway dead-ends face across a carriageway within 6–26 m, have no mapped OSM crossing node within 14 m, and incur a >120 m graph detour or disconnection. The detour and existing-crossing filters eliminate trivial driveway stubs and already-mapped crosswalks.
- Walking speed is 4.8 km/h (80 m/min) with canonical thresholds of 5 min (400 m) to public transit stops and 15 min (1,200 m) to general-education schools, including straight-line building-to-node snap distances. Standard urban planning walking speed and thresholds, consistent with tartu-school-walk; sensitivity thresholds of 10 and 20 minutes are also computed.
- The topology-repaired accessibility scenario adds candidate repair bridges for Classes 1–3 (short island gaps <= 25 m, missing crossings, and near-miss/un-noded junctions) as an upper-bound sensitivity test. Quantifies the maximum resident benefit of fixing topology defects; physical feasibility of each crossing must be verified on orthophoto or in the field.
- Population from each 1 km official statistical grid cell is allocated dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu, ETAK+EHR residential buildings (net floor area or footprint × floors) in Tallinn, and equally across authoritative municipal address points in Riga. Uses the highest-resolution open authoritative population and residential location registers available in each country.
- Authoritative conflation compares Tartu against ETAK e_501_tee_j and municipal LI_kergliiklusteed; Tallinn against public TAR t10_31_t2navav6rk, prepared paved walkway centerlines derived from TAR t02_51_maakate (tyyp_id=410), and municipal/state cycleway registers (Kergliiklusteed Tallinnas + ETAK/Teeregister); and Riga against municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg excluding planned corridors). Uses the best open authoritative network register published by each city; scope differences in courtyard/park path coverage are reported explicitly in findings.
- Tartu's 72-item stratified review sample was audited via cross-register desk inspection of OSM tags and authoritative ETAK/municipal geometry; Tallinn's and Riga's 72-item samples are preserved as unreviewed pending local orthophoto inspection. Maintains strict audit honesty: verified evidence is recorded per feature and unreviewed items remain explicitly unreviewed rather than assumed true.
- Cycling quality and 10-minute accessibility are modelled across three nested regimes grounded in national traffic law and real Baltic riding practice: (1) dedicated_only (cycleways and bicycle-designated paths, 18/14 km/h), (2) legal_low_stress (adding calm <=30 km/h residential/living streets at 15 km/h plus legal arterial-adjacent sidewalk fallback under Estonia's Liiklusseadus § 31–32 at 10 km/h and Latvia's CSN at 9 km/h), and (3) everyday_practical (adding legally permitted urban arterial carriageways at 11.5–12 km/h and general sidewalk fallback). Evaluating dedicated infrastructure alone understates real-world cycling reach in cities where formal bikeways are fragmented, while evaluating everyday riding alone hides high-stress arterial gaps and pedestrian-cyclist conflicts.
- Tartu precision (90.8% on 65 decided of 72 sampled items) reflects cross-register desk auditing of OSM tags and ETAK/municipal geometry; orthophoto field confirmation of the 7 unclear items and all 72 Riga sample items remains pending.
- Topology-repaired accessibility gains are a sensitivity upper bound assuming all candidate crossing and gap bridges are physically passable.
- Riga's open authoritative street register covers named streets and cycleways without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap compared with Tartu's full ETAK topographic database.
- Legal sidewalk cycling in Estonia (Liiklusseadus § 32) and Latvia (Ceļu satiksmes noteikumi) is conditional on hampered or unsafe carriageways and requires yielding to pedestrians at walking speed; high low-stress or everyday reach along unprotected arterials does not mean safe dedicated bike infrastructure exists.
- Tallinn's authoritative network includes 77,605 TAR polygon-derived paved walkway centerlines (1,774 km), making Tallinn's authoritative-vs-OSM conflation benchmark substantially more granular than Tartu's ETAK or Riga's named street register.

[Project, sources and definitions](../project.yaml)
 · [Validation report](../validation/latest-report.json)
