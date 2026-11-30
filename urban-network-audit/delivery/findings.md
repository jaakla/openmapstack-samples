---
schema: openmapstack-findings/v1
project_id: urban-network-audit
question: How accurately do OpenStreetMap street and walkway networks represent walkable
  urban infrastructure compared with authoritative municipal and national registers
  in Tartu and Riga, which topology and semantic defects most distort pedestrian access
  to transit and schools, and how little engineering effort is needed to port the
  audit workflow across national borders?
run_id: run-20261130-141601
scope: Urban districts of Tartu (18 districts, EPSG:3301) and Riga (58 neighbourhoods,
  EPSG:3059).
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
  - id: portability_thin_adapter
    status: passed
  - id: cycling_tiers_monotonic
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:441d54df351b96774df30f17ffb8e48e2f38ba6ddea989c71a3761bde86459a7
assumptions:
- id: A1
  statement: 'Each city''s geometry, distances, and graph lengths are measured strictly
    in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and EPSG:3059
    (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery only.'
  rationale: Avoids Web Mercator or geographic degree distortion across two different
    Baltic UTM/TM zones.
- id: A2
  statement: OSM graph connectivity is constructed strictly from shared OSM node IDs,
    so geometrically crossing ways without a shared node remain disconnected in the
    as-mapped routing graph.
  rationale: Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave
    and ensures un-noded crossings surface as genuine routing defects.
- id: A3
  statement: Walkable OSM edges exclude ways with foot=no/private/use_sidepath, access=no/private
    (unless foot is explicitly permitted), and streets tagged sidewalk=separate.
  rationale: Preserves OSM pedestrian access semantics and avoids double-routing pedestrians
    onto carriageways when separate sidewalks exist.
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
    dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu
    and equally across authoritative municipal address points inside each cell in
    Riga.
  rationale: Uses the highest-resolution open authoritative population and residential
    location registers available in each country.
- id: A8
  statement: Authoritative conflation compares Tartu against both ETAK e_501_tee_j
    (streets, paths, walkways) and municipal LI_kergliiklusteed, whereas Riga is compared
    against municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg
    excluding planned corridors).
  rationale: Uses the best open authoritative network register published by each city;
    scope differences in courtyard/park path coverage are reported explicitly in findings.
- id: A9
  statement: Tartu's 72-item stratified review sample was audited via cross-register
    desk inspection of OSM tags and authoritative ETAK/municipal geometry; Riga's
    72-item sample is preserved as unreviewed pending local orthophoto inspection.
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
findings:
- id: two_city_benchmark
  statement: Across the two Baltic test cities, Tartu scores 84.7/100 on walking network
    quality (1,046 walk defects across 1,155.1 km) and 83.5/100 on cycling (654 cycling
    defects across 6 classes), while Riga scores 74.0/100 on walking (8,661 walk defects
    across 6,505.2 km) and 54.7/100 on cycling (2,425 cycling defects).
  evidence:
  - mode_scorecard
  - city_scorecard
  - cycling_scorecard
  - defect_class_summary
  - cycling_defect_class_summary
  limitations:
  - Riga's conflation score (61.7 vs Tartu's 91.6) reflects narrower scope in Riga's
    open authoritative street register (named streets and cycleways without park/courtyard
    footpaths) rather than poorer OSM street completeness (95.2% of Riga authoritative
    streets match OSM within 20 m).
- id: cycling_network_and_law_gap
  statement: 'Dedicated cycling networks are heavily fragmented—especially in Riga
    (165.3 km across 146 islands, only 14.9% in the main component, leaving 343.1
    km / 80.9% of arterials unprotected) versus Tartu (145.6 km, 64.9% main component,
    25.0 km arterial gaps). Consequently, 10-minute cycling reach to schools jumps
    dramatically when country-specific traffic laws and real Baltic riding practices
    (calm ≤30 km/h streets + legal arterial sidewalk fallback under Estonia''s Liiklusseadus
    § 31–32 and Latvia''s CSN) are modelled: Tartu rises from 51.5% (dedicated only)
    → 90.9% (legal low-stress) → 93.1% (everyday), and Riga rises from 18.9% → 77.0%
    → 86.8%.'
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
    road crossings, and near-miss junctions) improves walking access for up to 945
    residents in Tartu (+336 newly within 5 min of GTFS transit, +598 newly within
    15 min of a basic school) and up to 16,853 residents in Riga (+3,399 newly within
    5 min of Rīgas Satiksme transit, +2,331 newly within 15 min of a general school).
  evidence:
  - city_scorecard
  - district_summary
  - tartu_defects
  - riga_defects
  limitations:
  - Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate
    topology bridges are physically passable; field or orthophoto verification is
    required before treating any candidate crossing as buildable.
- id: semantic_completeness_gap
  statement: 'Pedestrian lighting and surface tagging are the largest semantic gaps
    in both cities: Tartu tags surface on 82.4% and lighting on 32.8% of dedicated
    walkways (arterial sidewalk/parallel footway coverage 88.4%); Riga tags surface
    on 66.9% and lighting on 21.9% (arterial sidewalk/parallel footway coverage 88.1%).'
  evidence:
  - city_scorecard
  - defect_class_summary
- id: precision_audit
  statement: 'On Tartu''s deterministic 72-defect stratified sample, cross-register
    desk auditing confirms 59 true positives, 6 false positives, and 7 unclear cases
    requiring orthophoto inspection, yielding 90.8% precision (95% Wilson CI: 81.3%–95.7%).
    Riga''s 72-defect stratified sample is exported with LGIA orthophoto links and
    remains unreviewed (72 pending).'
  evidence:
  - precision_audit
  - review_sample
  limitations:
  - Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto
    field confirmation of the 7 unclear cases and all 72 Riga sample items remains
    pending.
- id: portability_effort
  statement: Adapting the audit workflow from Tartu (EPSG:3301) to Riga (EPSG:3059)
    required 126 non-blank lines of city-specific adapter and YAML config (3.9% of
    total code) across 9 pinned open sources, with zero forks to the shared core engine
    (2025 LOC).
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
      sha256: sha256:00fb7b8b6a2f319afc58c4a765c82a67087b5a4daec4acd518b27f7492cc118f
    - path: data/derived/mode-scorecard.xlsx
      sha256: sha256:34e88a280aee2a860a8a14fb9f5852541aca5aa210a681cd1c3e075dda367bdd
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
      sha256: sha256:0e8f1d299ea6e2655ce9cca266f03a90854aeafdb21863838560e2dbc69cfd03
    - path: data/derived/city-scorecard.xlsx
      sha256: sha256:06cc501632d9cbe4eaecf88825fd7486ed2515f144f2f24da08da649db81bc2e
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
      sha256: sha256:6ebc22d273ac7a8cbded3d6da2f59a0a41dc281b08adaf7351720fba8ba3957a
    - path: data/derived/cycling-scorecard.xlsx
      sha256: sha256:62508f2c147ff2cc93dabccee4a24e3562ca0352b1f63bde2b9c097b33574cba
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
      sha256: sha256:427e505b48b1569542d0391f3bc46b31325b531fba47331a62ac39f8c3716cb0
    - path: data/derived/defect-class-summary.xlsx
      sha256: sha256:c6156069303af3f7c35eef40bfcbe8ae58ae116c2ba4ef18b8ed1f56999dd92d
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
      sha256: sha256:5843bbb5e0a71fc78db785819dad908a1904f0cd3946df73cab7c53dbd17330d
    - path: data/derived/cycling-defect-class-summary.xlsx
      sha256: sha256:ba89808f08fac58c1a9672282fe5d7d53f491ab4ed3596877b24594590fa9cf1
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
      sha256: sha256:cda40ea056a0709c962d8d4f483e1b95d4bbe373b1f362bc3f2dbe16735115c5
    - path: data/derived/cycling-district-summary.xlsx
      sha256: sha256:99e6c32d5b27a0cd8e49cb3471aae9973d996031b2a19c4e7e813e6945b74844
  cycling_stress_gaps:
    definition:
      path: data/derived/cycling-stress-gaps.geojson
      format: GeoJSON (EPSG:4326)
      generated_by: export_results
    files:
    - path: data/derived/cycling-stress-gaps.geojson
      sha256: sha256:4d409aac68f06d68079227523e45e7a03dff2a9dc1bbbd55da9d131a01101489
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
      sha256: sha256:268ac21d777c4c109619351a9cb7815a6f6515ee70bc9bb357d381ea1c5d125f
    - path: data/derived/district-summary.xlsx
      sha256: sha256:ffce9b2c39efd38a394b929de503cf435eccb2a5123777db9f3c176cdb95ace1
  tartu_defects:
    definition:
      path: data/derived/tartu-defects.parquet
      format: GeoParquet (EPSG:3301)
      generated_by: export_results
    files:
    - path: data/derived/tartu-defects.parquet
      sha256: sha256:c5a1d2a30bca21111f6236d7135a8997f339b240a727d1986972ca9ceaa68a6c
  riga_defects:
    definition:
      path: data/derived/riga-defects.parquet
      format: GeoParquet (EPSG:3059)
      generated_by: export_results
    files:
    - path: data/derived/riga-defects.parquet
      sha256: sha256:2cce002b358347b24ff021e778188bf4aa4f6aefe0205d0fb1f65c78efdb0a96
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
      sha256: sha256:12b99d28464d23c99f64596176ecbc270d9052230d371aa5e1062ecf2710852e
    - path: data/derived/precision-audit.xlsx
      sha256: sha256:961e0531bb2760775bba26146a4551b68af0a9f5aa7933e6747696686d93bc24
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
      sha256: sha256:8a7597b8aaa8f1827e35283fd33447b89a620cbd774a04ab24de3161d62e4014
    - path: data/derived/review-sample.xlsx
      sha256: sha256:2fe96518be592962ff15a249def31764e882a928f405bb4eeda171171e836bf3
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
      sha256: sha256:f89022dfef7e3338f5cca4c6f694e690081a810f00ce74e6ceb18895d826dd63
    - path: data/derived/portability-metrics.xlsx
      sha256: sha256:aaa2141568841ee730e10f435593eacf3cc5c45e96e2a23ba602ed42924b4cef
---
# Findings

How accurately do OpenStreetMap street and walkway networks represent walkable urban infrastructure compared with authoritative municipal and national registers in Tartu and Riga, which topology and semantic defects most distort pedestrian access to transit and schools, and how little engineering effort is needed to port the audit workflow across national borders?

Scope: Urban districts of Tartu (18 districts, EPSG:3301) and Riga (58 neighbourhoods, EPSG:3059).. Run: `run-20261130-141601`. Validation: **warning**.

## two_city_benchmark

Across the two Baltic test cities, Tartu scores 84.7/100 on walking network quality (1,046 walk defects across 1,155.1 km) and 83.5/100 on cycling (654 cycling defects across 6 classes), while Riga scores 74.0/100 on walking (8,661 walk defects across 6,505.2 km) and 54.7/100 on cycling (2,425 cycling defects).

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

Limitation: Riga's conflation score (61.7 vs Tartu's 91.6) reflects narrower scope in Riga's open authoritative street register (named streets and cycleways without park/courtyard footpaths) rather than poorer OSM street completeness (95.2% of Riga authoritative streets match OSM within 20 m).

## cycling_network_and_law_gap

Dedicated cycling networks are heavily fragmented—especially in Riga (165.3 km across 146 islands, only 14.9% in the main component, leaving 343.1 km / 80.9% of arterials unprotected) versus Tartu (145.6 km, 64.9% main component, 25.0 km arterial gaps). Consequently, 10-minute cycling reach to schools jumps dramatically when country-specific traffic laws and real Baltic riding practices (calm ≤30 km/h streets + legal arterial sidewalk fallback under Estonia's Liiklusseadus § 31–32 and Latvia's CSN) are modelled: Tartu rises from 51.5% (dedicated only) → 90.9% (legal low-stress) → 93.1% (everyday), and Riga rises from 18.9% → 77.0% → 86.8%.

Evidence:

- [cycling_scorecard](../data/derived/cycling-scorecard.csv)
- [cycling_scorecard (xlsx)](../data/derived/cycling-scorecard.xlsx)
- [cycling_district_summary](../data/derived/cycling-district-summary.csv)
- [cycling_district_summary (xlsx)](../data/derived/cycling-district-summary.xlsx)
- [cycling_stress_gaps](../data/derived/cycling-stress-gaps.geojson)

Limitation: Legal sidewalk fallback in Estonia (Liiklusseadus § 32) and Latvia (CSN) is conditional on hampered/unsafe carriageways and requires yielding to pedestrians at walking speed; high everyday reach therefore masks pedestrian-cyclist conflict along unprotected arterials.

## topology_accessibility_impact

Bridging candidate OSM topology defects (disconnected islands, missing road crossings, and near-miss junctions) improves walking access for up to 945 residents in Tartu (+336 newly within 5 min of GTFS transit, +598 newly within 15 min of a basic school) and up to 16,853 residents in Riga (+3,399 newly within 5 min of Rīgas Satiksme transit, +2,331 newly within 15 min of a general school).

Evidence:

- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [district_summary](../data/derived/district-summary.csv)
- [district_summary (xlsx)](../data/derived/district-summary.xlsx)
- [tartu_defects](../data/derived/tartu-defects.parquet)
- [riga_defects](../data/derived/riga-defects.parquet)

Limitation: Repaired-graph numbers are an upper-bound sensitivity test assuming all candidate topology bridges are physically passable; field or orthophoto verification is required before treating any candidate crossing as buildable.

## semantic_completeness_gap

Pedestrian lighting and surface tagging are the largest semantic gaps in both cities: Tartu tags surface on 82.4% and lighting on 32.8% of dedicated walkways (arterial sidewalk/parallel footway coverage 88.4%); Riga tags surface on 66.9% and lighting on 21.9% (arterial sidewalk/parallel footway coverage 88.1%).

Evidence:

- [city_scorecard](../data/derived/city-scorecard.csv)
- [city_scorecard (xlsx)](../data/derived/city-scorecard.xlsx)
- [defect_class_summary](../data/derived/defect-class-summary.csv)
- [defect_class_summary (xlsx)](../data/derived/defect-class-summary.xlsx)

## precision_audit

On Tartu's deterministic 72-defect stratified sample, cross-register desk auditing confirms 59 true positives, 6 false positives, and 7 unclear cases requiring orthophoto inspection, yielding 90.8% precision (95% Wilson CI: 81.3%–95.7%). Riga's 72-defect stratified sample is exported with LGIA orthophoto links and remains unreviewed (72 pending).

Evidence:

- [precision_audit](../data/derived/precision-audit.csv)
- [precision_audit (xlsx)](../data/derived/precision-audit.xlsx)
- [review_sample](../data/derived/review-sample.csv)
- [review_sample (xlsx)](../data/derived/review-sample.xlsx)

Limitation: Tartu's desk audit verified tags and cross-register geometry; municipal orthophoto field confirmation of the 7 unclear cases and all 72 Riga sample items remains pending.

## portability_effort

Adapting the audit workflow from Tartu (EPSG:3301) to Riga (EPSG:3059) required 126 non-blank lines of city-specific adapter and YAML config (3.9% of total code) across 9 pinned open sources, with zero forks to the shared core engine (2025 LOC).

Evidence:

- [portability_metrics](../data/derived/portability-metrics.csv)
- [portability_metrics (xlsx)](../data/derived/portability-metrics.xlsx)

## Assumptions and limitations

- Each city's geometry, distances, and graph lengths are measured strictly in its own national projected CRS: EPSG:3301 (L-EST97) for Tartu and EPSG:3059 (LKS-92) for Riga; EPSG:4326 is used for interchange/web delivery only. Avoids Web Mercator or geographic degree distortion across two different Baltic UTM/TM zones.
- OSM graph connectivity is constructed strictly from shared OSM node IDs, so geometrically crossing ways without a shared node remain disconnected in the as-mapped routing graph. Matches how real OSM pedestrian routing engines (OSRM, Valhalla) behave and ensures un-noded crossings surface as genuine routing defects.
- Walkable OSM edges exclude ways with foot=no/private/use_sidepath, access=no/private (unless foot is explicitly permitted), and streets tagged sidewalk=separate. Preserves OSM pedestrian access semantics and avoids double-routing pedestrians onto carriageways when separate sidewalks exist.
- Missing road crossings are flagged only where dedicated non-step walkway dead-ends face across a carriageway within 6–26 m, have no mapped OSM crossing node within 14 m, and incur a >120 m graph detour or disconnection. The detour and existing-crossing filters eliminate trivial driveway stubs and already-mapped crosswalks.
- Walking speed is 4.8 km/h (80 m/min) with canonical thresholds of 5 min (400 m) to public transit stops and 15 min (1,200 m) to general-education schools, including straight-line building-to-node snap distances. Standard urban planning walking speed and thresholds, consistent with tartu-school-walk; sensitivity thresholds of 10 and 20 minutes are also computed.
- The topology-repaired accessibility scenario adds candidate repair bridges for Classes 1–3 (short island gaps <= 25 m, missing crossings, and near-miss/un-noded junctions) as an upper-bound sensitivity test. Quantifies the maximum resident benefit of fixing topology defects; physical feasibility of each crossing must be verified on orthophoto or in the field.
- Population from each 1 km official statistical grid cell is allocated dasymetrically to residential ETAK buildings (area × estimated floors) in Tartu and equally across authoritative municipal address points inside each cell in Riga. Uses the highest-resolution open authoritative population and residential location registers available in each country.
- Authoritative conflation compares Tartu against both ETAK e_501_tee_j (streets, paths, walkways) and municipal LI_kergliiklusteed, whereas Riga is compared against municipal named streets (ielas.gpkg) and built cycleways (veloinfrastruktura.gpkg excluding planned corridors). Uses the best open authoritative network register published by each city; scope differences in courtyard/park path coverage are reported explicitly in findings.
- Tartu's 72-item stratified review sample was audited via cross-register desk inspection of OSM tags and authoritative ETAK/municipal geometry; Riga's 72-item sample is preserved as unreviewed pending local orthophoto inspection. Maintains strict audit honesty: verified evidence is recorded per feature and unreviewed items remain explicitly unreviewed rather than assumed true.
- Cycling quality and 10-minute accessibility are modelled across three nested regimes grounded in national traffic law and real Baltic riding practice: (1) dedicated_only (cycleways and bicycle-designated paths, 18/14 km/h), (2) legal_low_stress (adding calm <=30 km/h residential/living streets at 15 km/h plus legal arterial-adjacent sidewalk fallback under Estonia's Liiklusseadus § 31–32 at 10 km/h and Latvia's CSN at 9 km/h), and (3) everyday_practical (adding legally permitted urban arterial carriageways at 11.5–12 km/h and general sidewalk fallback). Evaluating dedicated infrastructure alone understates real-world cycling reach in cities where formal bikeways are fragmented, while evaluating everyday riding alone hides high-stress arterial gaps and pedestrian-cyclist conflicts.
- Tartu precision (90.8% on 65 decided of 72 sampled items) reflects cross-register desk auditing of OSM tags and ETAK/municipal geometry; orthophoto field confirmation of the 7 unclear items and all 72 Riga sample items remains pending.
- Topology-repaired accessibility gains are a sensitivity upper bound assuming all candidate crossing and gap bridges are physically passable.
- Riga's open authoritative street register covers named streets and cycleways without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap compared with Tartu's full ETAK topographic database.
- Legal sidewalk cycling in Estonia (Liiklusseadus § 32) and Latvia (Ceļu satiksmes noteikumi) is conditional on hampered or unsafe carriageways and requires yielding to pedestrians at walking speed; high low-stress or everyday reach along unprotected arterials does not mean safe dedicated bike infrastructure exists.

[Project, sources and definitions](../project.yaml)
 · [Validation report](../validation/latest-report.json)
