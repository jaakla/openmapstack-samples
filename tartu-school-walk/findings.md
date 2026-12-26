---
schema: openmapstack-findings/v1
project_id: tartu-school-walk
question: 'Map dashboard showing Tartu schools within 15-minute walking coverage:
  what areas and what share of the population are not served?'
run_id: run-20261208-202132
scope: Tartu municipality (18 city districts and 12 settlements), 14,228 inhabited
  residential footprints, EPSG:3301 metric network (3124.7 km walkable).
validation:
  status: warning
  checks:
  - id: geometry_valid
    status: passed
  - id: crs_known
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_building_id
    status: passed
  - id: no_null_building_id
    status: passed
  - id: source_semantics_verified
    status: passed
  - id: source_result_complete
    status: passed
  - id: source_licenses_resolved
    status: warning
  - id: overrides_applied
    status: passed
  - id: manifest_graph_resolves
    status: passed
  - id: view_controls_match_pipeline
    status: passed
  - id: qgis_project_static_valid
    status: passed
  - id: qgis_runtime_load
    status: not_testable
  - id: population_conserved
    status: passed
  - id: tartu_population_plausible
    status: passed
  - id: school_snap_distance
    status: passed
  - id: network_connected
    status: passed
  - id: walk_distance_finite
    status: passed
  - id: coverage_monotonic
    status: passed
  - id: table_totals_consistent
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:aef73255daf5cdde5a90ee15a62be3e4bfc061cffb9c56f7c5cb197cf54377a1
assumptions:
- id: A1
  statement: '"Tartu" is the whole municipality (Tartu linn): the 18 city districts
    plus the 12 settlements of the former Tähtvere parish, as drawn in the city''s
    own administrative layer.'
  rationale: The city government is responsible for schooling in the whole municipality,
    and its population figures cover it. Results are also reported per district and
    settlement, so the urban core can be read separately.
- id: A2
  statement: 'A 15-minute walk is 1200 m of network distance: 4.8 km/h (80 m per minute),
    including the straight-line gap between a building centroid and the nearest path
    and between the school point and the nearest path.'
  rationale: 4.8 km/h is a common planning speed for adults; children walk slower,
    so 15 minutes is optimistic for the youngest pupils. Thresholds of 5, 10 and 20
    minutes are also materialised so the reader can test the sensitivity.
- id: A3
  statement: '"School" means a general-education school that teaches the basic stage
    (grades 1-9) to school-age children and has open enrolment: the city layer''s
    types 1 (school of residence), 2 (citywide municipal school) and 4 (other Tartu
    school, mostly private). Special-needs schools (type 3) and records that describe
    only an upper-secondary stage (type 6) do not count in the accepted result. Two
    alternative school sets are materialised for comparison.'
  rationale: The question is about everyday walking access to school for children.
    A gymnasium stage or a special-needs school is not a school an ordinary 7-15-year-old
    can attend. Private schools are kept because they are real basic schools; the
    municipal-only variant shows the result without them.
- id: A4
  statement: 'Residents are estimated per building: the population of each Statistics
    Estonia 1 km grid cell (reference year 2024) is shared among the residential building
    footprints whose centroid lies in the cell, in proportion to footprint area times
    estimated floors.'
  rationale: No open dataset gives residents per building. The official grid fixes
    the totals per square kilometre; footprint volume is the best available proxy
    for dwellings inside a cell.
- id: A5
  statement: A footprint is residential when Overture classes it as a dwelling, or
    when it has no use class and its centroid lies on a cadastral parcel whose intended
    use includes residential land (ELAMUMAA). Footprints under 40 m² and footprints
    with a non-residential class get no residents. Outside Tartu, where the parcel
    layer does not exist, unclassed footprints count.
  rationale: 85 % of the footprints carry no use class, so land-use evidence from
    the cadastre is needed to keep residents out of industrial and commercial buildings.
- id: A6
  statement: A building is served when its own measured walking distance is within
    the limit. The walkshed polygons are a drawing of the network reach (reached paths
    plus up to 50 m beside them) and never decide whether a building is served.
  rationale: Polygon overlap would count a large building as served when only a corner
    is in range.
- id: A7
  statement: Only schools inside Tartu municipality are considered, as listed by the
    city.
  rationale: The city layer holds no schools of neighbouring municipalities. Residents
    near the border (for example Märja, next to Tõrvandi and Ülenurme) may have a
    closer school outside Tartu, so their walking time is an upper bound.
warnings:
- id: METHOD-001
  severity: medium
  layer: residential_buildings
  issue: population_is_estimated
  statement: Residents per building are estimated by sharing each 1 km grid cell's
    official 2024 population among residential footprints by floor area. Totals per
    cell are exact; the split inside a cell is a model. Counts for small pockets are
    indicative.
  mitigation: Read percentages at district level or above with confidence; verify
    individual buildings against the population register before consequential decisions.
- id: METHOD-002
  severity: medium
  layer: walkshed_15min
  issue: network_model_limitations
  statement: Walking distances depend on OpenStreetMap paths, crossings and access
    tags as packaged by Overture. School locations are the city's points, not verified
    gates; the door-side leg is a straight line. Fences, missing footpaths or informal
    shortcuts are not modelled.
  mitigation: Check access on the ground for pockets close to the 15-minute limit.
- id: DATA-001
  severity: medium
  layer: schools
  issue: schools_outside_tartu_missing
  statement: Schools in neighbouring municipalities are not in the city layer, so
    walking times for border areas (Märja, parts of Raadi-Kruusamäe and Ihaste) are
    upper bounds.
  mitigation: Add neighbouring schools as an override layer if cross-border attendance
    matters.
- id: DATA-002
  severity: low
  layer: schools
  issue: license_not_stated
  statement: The Tartu city ArcGIS services do not publish explicit licence text for
    these layers.
  mitigation: Confirm reuse terms with Tartu City Government before redistributing
    the source snapshots.
- id: DATA-003
  severity: low
  layer: residential_buildings
  issue: temporal_mismatch
  statement: Population refers to 2024, schools and parcels to November 2026, network
    and footprints to October 2026. Homes built after 2024 carry no residents here.
  mitigation: Rerun when Statistics Estonia publishes a newer grid.
findings:
- id: F1
  statement: Under the accepted 15-minute (1,200 m at 4.8 km/h) network walk to the
    23 active general-education basic schools, 16.79% of estimated Tartu residents
    (16,693 of 99,425) live beyond a 15-minute walk.
  evidence:
  - coverage_matrix
  - residential_buildings
  limitations:
  - Per-building resident counts are dasymetric estimates from Statistics Estonia's
    2024 1 km population grid (METHOD-001).
  - Schools in neighbouring municipalities are excluded from Tartu's city layer (DATA-001).
- id: F2
  statement: 'Unserved residents concentrate in outer districts and settlements: the
    largest unserved pockets are Raadi-Kruusamäe, Kvissentali, Ülejõe (~4,589 residents,
    median 29 min); Ihaste (~3,239 residents, median 37 min); Tammelinna, Variku,
    Maarjamõisa (~1,952 residents, median 17 min). By administrative unit, the highest
    unserved counts are in Raadi-Kruusamäe (3,271 unserved, 74.0%), Ihaste (3,239
    unserved, 100.0%), Tammelinna (1,651 unserved, 20.8%), Ränilinna (1,412 unserved,
    100.0%).'
  evidence:
  - unserved_areas
  - area_summary
  limitations:
  - Pockets under 10 estimated residents are not drawn as polygons, though their buildings
    remain counted in every total.
- id: F3
  statement: 'Sensitivity across school sets and walk thresholds is substantial: at
    15 minutes, unserved share is 19.22% for municipal basic schools only (16 schools)
    and 14.82% across all school records (40 schools). For basic schools, shifting
    the walk threshold to 10 min or 20 min moves the unserved share to 36.31% and
    12.10%, respectively.'
  evidence:
  - coverage_matrix
evidence:
  coverage_matrix:
    definition:
      path: data/derived/coverage-matrix.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - variant
        columns:
        - name: variant
          type: string
          label: Variant
        - name: school_set
          type: string
          label: School set
        - name: walk_minutes
          type: integer
          unit: min
          label: Walk limit
        - name: schools
          type: integer
          label: Schools
        - name: population
          type: integer
          unit: residents
          label: Residents (est.)
        - name: pop_served
          type: integer
          unit: residents
          label: Within limit
        - name: pop_unserved
          type: integer
          unit: residents
          label: Beyond limit
        - name: pct_unserved
          type: number
          unit: '%'
          label: Beyond limit
        - name: canonical
          type: boolean
          label: Accepted result
      downloads:
      - csv
      - xlsx
    files:
    - path: data/derived/coverage-matrix.csv
      sha256: sha256:dd2c5a1d2e092d00a82954648496af8ffb8bfc1d35a3d4643ec04c4d6bddc4b2
    - path: data/derived/coverage-matrix.xlsx
      sha256: sha256:ce441209cf286070fa5c75c2bd76df83fe7b700d6d6babd41faac98c474fd306
  residential_buildings:
    definition:
      path: data/derived/residential-buildings.parquet
      format: GeoParquet (EPSG:3301)
      generated_by: measure_buildings
    files:
    - path: data/derived/residential-buildings.parquet
      sha256: sha256:6206d2e34e31754b5a1111134e77fbe6c66393035282e66b122a01cd4ae14eef
  unserved_areas:
    definition:
      path: data/derived/unserved-areas.geojson
      format: GeoJSON (EPSG:4326)
      generated_by: delineate_unserved_areas
    files:
    - path: data/derived/unserved-areas.geojson
      sha256: sha256:66a084424969541e93db185417dc6a5b608b80de9aa72ab0320429e6fbe58b26
  area_summary:
    definition:
      path: data/derived/area-summary.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - area_name
        columns:
        - name: area_name
          type: string
          label: Area
        - name: area_type
          type: string
          label: Type
        - name: population
          type: integer
          unit: residents
          label: Residents (est.)
        - name: residential_buildings
          type: integer
          label: Inhabited buildings
        - name: pop_unserved_15min
          type: integer
          unit: residents
          label: Beyond 15 min
        - name: pct_unserved_15min
          type: number
          unit: '%'
          label: Beyond 15 min
        - name: share_of_city_unserved_pct
          type: number
          unit: '%'
          label: Share of all unserved
        - name: pct_unserved_10min
          type: number
          unit: '%'
          label: Beyond 10 min
        - name: pct_unserved_20min
          type: number
          unit: '%'
          label: Beyond 20 min
        - name: median_walk_min
          type: number
          unit: min
          label: Median walk
      downloads:
      - csv
      - xlsx
    files:
    - path: data/derived/area-summary.csv
      sha256: sha256:e29ddd3c773911328f5ae9c10d9ecbb4b6b1a30da5979fcf4cb3a6cc4aa8607c
    - path: data/derived/area-summary.xlsx
      sha256: sha256:6bf99eacf4a394961d66ea8c0ba6e75be44d615fc7ba8f062b0c8b668e594efc
---
# Findings

Map dashboard showing Tartu schools within 15-minute walking coverage: what areas and what share of the population are not served?

Scope: Tartu municipality (18 city districts and 12 settlements), 14,228 inhabited residential footprints, EPSG:3301 metric network (3124.7 km walkable).. Run: `run-20261208-202132`. Validation: **warning**.

## F1

Under the accepted 15-minute (1,200 m at 4.8 km/h) network walk to the 23 active general-education basic schools, 16.79% of estimated Tartu residents (16,693 of 99,425) live beyond a 15-minute walk.

Evidence:

- [coverage_matrix](data/derived/coverage-matrix.csv)
- [coverage_matrix (xlsx)](data/derived/coverage-matrix.xlsx)
- [residential_buildings](data/derived/residential-buildings.parquet)

Limitation: Per-building resident counts are dasymetric estimates from Statistics Estonia's 2024 1 km population grid (METHOD-001).

Limitation: Schools in neighbouring municipalities are excluded from Tartu's city layer (DATA-001).

## F2

Unserved residents concentrate in outer districts and settlements: the largest unserved pockets are Raadi-Kruusamäe, Kvissentali, Ülejõe (~4,589 residents, median 29 min); Ihaste (~3,239 residents, median 37 min); Tammelinna, Variku, Maarjamõisa (~1,952 residents, median 17 min). By administrative unit, the highest unserved counts are in Raadi-Kruusamäe (3,271 unserved, 74.0%), Ihaste (3,239 unserved, 100.0%), Tammelinna (1,651 unserved, 20.8%), Ränilinna (1,412 unserved, 100.0%).

Evidence:

- [unserved_areas](data/derived/unserved-areas.geojson)
- [area_summary](data/derived/area-summary.csv)
- [area_summary (xlsx)](data/derived/area-summary.xlsx)

Limitation: Pockets under 10 estimated residents are not drawn as polygons, though their buildings remain counted in every total.

## F3

Sensitivity across school sets and walk thresholds is substantial: at 15 minutes, unserved share is 19.22% for municipal basic schools only (16 schools) and 14.82% across all school records (40 schools). For basic schools, shifting the walk threshold to 10 min or 20 min moves the unserved share to 36.31% and 12.10%, respectively.

Evidence:

- [coverage_matrix](data/derived/coverage-matrix.csv)
- [coverage_matrix (xlsx)](data/derived/coverage-matrix.xlsx)

## Assumptions and limitations

- "Tartu" is the whole municipality (Tartu linn): the 18 city districts plus the 12 settlements of the former Tähtvere parish, as drawn in the city's own administrative layer. The city government is responsible for schooling in the whole municipality, and its population figures cover it. Results are also reported per district and settlement, so the urban core can be read separately.
- A 15-minute walk is 1200 m of network distance: 4.8 km/h (80 m per minute), including the straight-line gap between a building centroid and the nearest path and between the school point and the nearest path. 4.8 km/h is a common planning speed for adults; children walk slower, so 15 minutes is optimistic for the youngest pupils. Thresholds of 5, 10 and 20 minutes are also materialised so the reader can test the sensitivity.
- "School" means a general-education school that teaches the basic stage (grades 1-9) to school-age children and has open enrolment: the city layer's types 1 (school of residence), 2 (citywide municipal school) and 4 (other Tartu school, mostly private). Special-needs schools (type 3) and records that describe only an upper-secondary stage (type 6) do not count in the accepted result. Two alternative school sets are materialised for comparison. The question is about everyday walking access to school for children. A gymnasium stage or a special-needs school is not a school an ordinary 7-15-year-old can attend. Private schools are kept because they are real basic schools; the municipal-only variant shows the result without them.
- Residents are estimated per building: the population of each Statistics Estonia 1 km grid cell (reference year 2024) is shared among the residential building footprints whose centroid lies in the cell, in proportion to footprint area times estimated floors. No open dataset gives residents per building. The official grid fixes the totals per square kilometre; footprint volume is the best available proxy for dwellings inside a cell.
- A footprint is residential when Overture classes it as a dwelling, or when it has no use class and its centroid lies on a cadastral parcel whose intended use includes residential land (ELAMUMAA). Footprints under 40 m² and footprints with a non-residential class get no residents. Outside Tartu, where the parcel layer does not exist, unclassed footprints count. 85 % of the footprints carry no use class, so land-use evidence from the cadastre is needed to keep residents out of industrial and commercial buildings.
- A building is served when its own measured walking distance is within the limit. The walkshed polygons are a drawing of the network reach (reached paths plus up to 50 m beside them) and never decide whether a building is served. Polygon overlap would count a large building as served when only a corner is in range.
- Only schools inside Tartu municipality are considered, as listed by the city. The city layer holds no schools of neighbouring municipalities. Residents near the border (for example Märja, next to Tõrvandi and Ülenurme) may have a closer school outside Tartu, so their walking time is an upper bound.
- Residents per building are estimated by sharing each 1 km grid cell's official 2024 population among residential footprints by floor area. Totals per cell are exact; the split inside a cell is a model. Counts for small pockets are indicative.
- Walking distances depend on OpenStreetMap paths, crossings and access tags as packaged by Overture. School locations are the city's points, not verified gates; the door-side leg is a straight line. Fences, missing footpaths or informal shortcuts are not modelled.
- Schools in neighbouring municipalities are not in the city layer, so walking times for border areas (Märja, parts of Raadi-Kruusamäe and Ihaste) are upper bounds.
- The Tartu city ArcGIS services do not publish explicit licence text for these layers.
- Population refers to 2024, schools and parcels to November 2026, network and footprints to October 2026. Homes built after 2024 carry no residents here.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
