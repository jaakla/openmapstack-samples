---
schema: openmapstack-findings/v1
project_id: tallinn-building-footprints
question: How up to date are the building footprints of OpenStreetMap and Overture
  in Tallinn, how much of them comes from the official map, and where do they disagree
  with it today?
run_id: run-20261230-142047
scope: Tallinn (8 city districts, 51,329 official buildings, 55,260 OpenStreetMap
  and 58,943 Overture footprints), matched in EPSG:3301
validation:
  status: warning
  checks:
  - id: geometry_valid
    status: passed
  - id: crs_known
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_feature_id
    status: passed
  - id: no_null_feature_id
    status: passed
  - id: source_semantics_verified
    status: passed
  - id: source_result_complete
    status: passed
  - id: source_dates_within_14_days
    status: passed
  - id: overrides_applied
    status: passed
  - id: manifest_graph_resolves
    status: passed
  - id: view_controls_match_pipeline
    status: passed
  - id: classes_partition
    status: passed
  - id: totals_consistent
    status: passed
  - id: sensitivity_monotonic
    status: passed
  - id: official_id_tag_agrees_with_matching
    status: passed
  - id: register_join_consistent
    status: passed
  - id: trial_cell_regression
    status: passed
  - id: published_cover_reproduces_classes
    status: passed
  - id: photo_review_confirms_official_map
    status: warning
  - id: census_dwelling_buildings_agree
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:5f9327de7f36a044be82e9a685d51134272ec9374cd8650b81113f6730c12f62
assumptions:
- id: A1
  statement: The reference is the official topographic map (ETAK), not the Building
    Register. The register only supplies status and main use, joined by etak_id.
  rationale: ETAK holds the surveyed footprints; the register holds what was declared.
    Neither proves that a building stands today, so the word used is 'official map',
    and the photo review reports how often it is right.
- id: A2
  statement: OpenStreetMap and Overture are not treated as independent of the reference.
    The shares that descend from official data are reported before any completeness
    figure, and the matched share is read as 'follows the official map', not as accuracy.
  rationale: Most OpenStreetMap buildings in Tallinn were imported from official data
    in 2008 and later, and the official map is the mappers' list of what to add. A
    high matched share is partly built in.
- id: A3
  statement: Two footprints are linked when they overlap by at least 30 % of the smaller
    one and by at least 2 m². Linked footprints form groups (1:1, 1:n, n:1, n:m).
    A footprint is matched when its linked partners together (their union) cover at
    least 50 % of it, has an outdated or different shape when linked but covered less,
    and is missing or surplus when nothing is linked. A footprint with a smaller overlap
    than the link rule asks is not linked.
  rationale: Measuring against the smaller footprint catches annexes and terrace houses,
    the 30 % share ignores slivers along shared walls, and groups keep a terrace drawn
    as one polygon or as ten from counting as an error. The headline is published
    for cover thresholds of 30, 50 and 70 %.
- id: A4
  statement: Core reference buildings are official buildings of 20 m² or more that
    are not ruins, foundations or buildings under construction, and that the register
    does not list as planned or under construction. The other groups are matched too
    and reported separately. A building that the register lists as demolished or being
    demolished stays in the core set as long as the official map shows it.
  rationale: The official map's guide sets 16 m² as the lower limit for a building
    and smaller ones are recorded only here and there, so the smallest sizes are at
    its own limit; ruins, foundations and planned buildings are not something an open
    map should be expected to show.
- id: A5
  statement: A footprint of OpenStreetMap or Overture counts as surplus only if it
    is 20 m² or more and is not tagged as a greenhouse, roof, ruin, building site,
    carport, container, kiosk, tent or shelter, and is not underground. Surplus that
    lies on something the official map records in another layer (a canopy, a greenhouse,
    another structure or an underground building) is counted and shown separately,
    by kind.
  rationale: The official map does not record those kinds of structure as buildings,
    so their absence from its building layer is not a disagreement.
- id: A6
  statement: A building belongs to Tallinn, to a district and to a 500 m cell by its
    centroid. Footprints up to 100 m outside the city are loaded so that buildings
    on the boundary find their partners.
  rationale: The centroid gives every building exactly one place; the margin avoids
    false gaps at the edge.
- id: A7
  statement: A shape counts as copied from the official map when at least 90 % of
    its vertices lie within 0.3 m of a vertex of today's official map.
  rationale: Every vertex counts once; the coordinate that closes a ring is not a
    second vertex. Independent drawing puts a vertex that close only by chance (the
    chance level is measured by moving the vertices 3 m east and is reported). Centroid
    offsets are shown separately for copied and other shapes, because the offset of
    a copy says nothing about positional accuracy.
- id: A8
  statement: 'Overture is shown as what it adds to OpenStreetMap: its footprints from
    other origins, what they match and what they add without an official counterpart.'
  rationale: About 94 % of Overture's Tallinn buildings are OpenStreetMap objects
    of an earlier date, so comparing the two as equals would count the same data twice.
- id: A9
  statement: 'The photo review asks one question for every sampled case: does the
    2025 orthophoto agree with what the official map says at this place? Left out
    of the sample are official buildings whose geometry last changed on or after 10
    May 2025, the first flight day, and OpenStreetMap footprints whose only version
    dates from that day or later. An OpenStreetMap footprint that was edited after
    the flight stays in and is flagged.'
  rationale: A comparison with a reference is only as good as the reference, so the
    check measures how often the official map is right in each class. The photo cannot
    judge what was built after it was taken; for an edited OpenStreetMap footprint
    the snapshot does not say what the edit changed, so it cannot be excluded on that
    ground.
warnings:
- id: DATA-001
  severity: high
  layer: osm_buildings
  issue: shared_origin
  statement: OpenStreetMap buildings in Tallinn largely descend from official data,
    and Overture largely from OpenStreetMap. The matched share shows how closely they
    follow the official map, not how accurate they are on their own.
  mitigation: The shares of imported and copied footprints are shown before any completeness
    figure; position is reported separately for copied shapes; heights are labelled
    as largely imported.
- id: DATA-002
  severity: medium
  layer: overture_buildings
  issue: different_dates
  statement: The official map and OpenStreetMap are of 30 December 2026. Overture
    is release 2026-12-16.0, and the OpenStreetMap content inside it dates from 28
    November 2026, 32 days earlier than the official snapshot.
  mitigation: All dates are stated on the page. Overture's result is read as what
    the release offers today, not as a like-for-like comparison with OpenStreetMap.
- id: DATA-003
  severity: medium
  layer: etak_buildings
  issue: reference_limits
  statement: The official map is not ground truth. Its newest geometry in Tallinn
    is of 11 December 2026 and most shapes are years old; its guide sets 16 m² as
    the lower limit for a building, puts greenhouses and canopies in other layers
    and leaves out temporary structures; and the photo review finds official buildings
    that do not stand and standing buildings it lacks.
  mitigation: Buildings under 20 m² are reported separately; surplus on structures
    of the official map's other layers is counted separately, by kind; the photo review
    reports how often the official map is right.
- id: DATA-004
  severity: low
  layer: ehr_attributes
  issue: register_status_missing
  statement: About a third of the official buildings in Tallinn, mostly ancillary
    ones, have no Building Register record, and 1,265 buildings of the snapshot are
    not in the national combined file at all. Their status is unknown.
  mitigation: 'A building without a status is treated like any other: it is in the
    core set unless its size or type leaves it out (17,773 have no status; 14,273
    of them are in the core set). Only a stated planned or under-construction status
    moves a building out because of the register.'
- id: METHOD-001
  severity: medium
  layer: osm_buildings
  issue: not_comparable_structures
  statement: 'Sheds, greenhouses, canopies and buildings under construction are compared
    only as far as their tags and the official layers allow. An untagged glasshouse
    or a shed the official map does not record counts as surplus although nobody is
    wrong. Overture gives no class to some footprints whose OpenStreetMap source is
    tagged as a ruin, building site or similar: 192 objects of the same version are
    left out for OpenStreetMap but counted for Overture, 52 of them as surplus.'
  mitigation: Footprints under 20 m² and tagged greenhouses, roofs, building sites
    and similar are left out of the surplus count; the photo review lists what the
    remaining surplus looks like.
- id: METHOD-002
  severity: medium
  layer: photo_review
  issue: single_ai_reader
  statement: The photo review was done by one AI reader. No person has checked the
    verdicts. The photo is of 10 to 19 May 2025, with leaves on the trees; a fifth
    of the outlines could not be judged. Official buildings changed since the first
    flight day were left out of the sample, but an OpenStreetMap footprint was left
    out only if its single version is that recent, so a few sampled footprints were
    edited after the flight. On the sheets the reader saw, the outline was displaced
    from the photo by up to 0.71 m, and by more than 0.3 m in 228 of the 300 cases
    (36 of the 47 cases where the fit of the outline decides), because the photo was
    requested for a box rounded to whole metres. Whether a building stands is hardly
    affected by that; the judgement of outline fit can be. The verdicts were not redone.
  mitigation: Every case is published with its verdict, a link to the same photo and
    a link to the map, so that a person can spot-check; the review counts as a warning,
    not a pass, if a class is below its threshold.
- id: METHOD-003
  severity: low
  layer: reference_buildings
  issue: threshold_dependence
  statement: 'The matched share depends on the cover threshold: it is about one point
    higher at 30 % and about three points lower at 70 %.'
  mitigation: The headline is published for 30, 50 and 70 %, and the map can be switched
    between them.
- id: LICENCE-001
  severity: low
  layer: osm_buildings
  issue: licence_reading
  statement: Outputs that hold OpenStreetMap or Overture footprints, or results derived
    from them, are published under ODbL 1.0 with the official map's attribution and
    date kept. This is a reading of the licences, not legal advice.
  mitigation: Every output names its licence and attribution in project.yaml and on
    the page.
findings:
- id: F1
  statement: OpenStreetMap's building footprints in Tallinn are not independent of
    the official map. Of 55,260 OpenStreetMap buildings, 58.6 % still have a way id
    from the bulk import of September 2008, 80.3 % carry an official map id, 87.9
    % carry any official-data tag (that id, or a source tag that names the mapping
    agency or the address register), 92.7 % have the import id or any official-data
    tag, and 23.4 % have a shape copied from today's official map (chance level 0.54
    % per vertex). Overture takes 93.8 % of its Tallinn buildings from OpenStreetMap.
  evidence:
  - origin
  - osm_buildings
  - overture_additions_table
  limitations:
  - An official id or address tag shows a link to official data, not that the shape
    was copied; the copied-shape share is the direct evidence on shape.
  - The 2008 import is identified by its way id range, as described on the OpenStreetMap
    wiki; its source is undocumented and only probably the official base map.
- id: F2
  statement: 'Against the official map of 2026-12-30, OpenStreetMap (2026-12-30) matches
    44,216 of 45,734 core official buildings (96.68 %; 98.74 % by footprint area),
    has an outdated shape for 610 and has no linked footprint for 908. The share depends
    on the cover threshold: 97.72 % at 30 %, 96.68 % at the accepted 50 % and 93.41
    % at 70 %. Because of F1 this measures how well OpenStreetMap follows the official
    map, not how accurate it is on its own.'
  evidence:
  - district_summary
  - sensitivity
  - reference_buildings
  - cells
  limitations:
  - Core official buildings are 20 m² or larger, standing, and not listed as planned
    or under construction in the Building Register; the other groups are reported
    separately.
  - 17,773 official buildings in Tallinn have no register status; 14,273 of them are
    in the core set and the others are left out by size or type.
  - Linked means an overlap of at least 30 % of the smaller footprint and at least
    2 m²; a missing building may still be touched by a footprint below that rule.
- id: F3
  statement: OpenStreetMap lags on recent changes. Of the 2,105 core official buildings
    whose geometry changed in the 12 months before the snapshot it matches 78.4 %,
    and 84.0 % of the 3,402 changed in 24 months. In the other direction 2,930 comparable
    OpenStreetMap footprints (6.17 %) have no linked official building; 956 of them
    lie on something the official map records in another layer (765 on a canopy, 29
    on a greenhouse, 116 on another structure, 46 on an underground building).
  evidence:
  - lag_by_year
  - district_summary
  - disagreements
  - worst_cells
  limitations:
  - The date is the last change of the official geometry, not the year of construction.
  - The worst cell is E538500N6588000 in Haabersti (82.5 % matched of 57).
- id: F4
  statement: 'Overture release 2026-12-16.0 adds 3,679 footprints to its OpenStreetMap
    part: 1,004 from Esri Community Maps (median 21 m², 90 % with a shape copied from
    the official map); 2,675 from Microsoft ML Buildings (median 24 m², 0 % with a
    shape copied from the official map). Of the 1,518 core official buildings that
    OpenStreetMap does not match, these footprints match 430 on their own and help
    to match 5 more together with Overture''s OpenStreetMap part; 1,645 comparable
    ones have no linked official building. Overture as a whole matches 97.62 % of
    the core official buildings, although its OpenStreetMap content dates from 2026-11-28,
    32 days before the official snapshot.'
  evidence:
  - overture_additions_table
  - overture_additions
  - district_summary
  limitations:
  - Overture is shown as what it adds to OpenStreetMap, not as a second independent
    dataset.
  - Overture gives no class to some footprints whose OpenStreetMap source is tagged
    as a ruin, building site or similar. 192 objects of the same version are left
    out of the comparable set for OpenStreetMap but counted for Overture, 52 of them
    as surplus.
- id: F5
  statement: 'Where a shape is copied from the official map the centroid offset says
    nothing: median 0.0 m over 11,753 one-to-one pairs. For the other 27,167 pairs
    the median offset is 0.39 m and the 90th percentile 1.41 m. 68.9 % of OpenStreetMap
    buildings have a height and 98.7 % of the comparable heights are within 0.5 m
    of the official one, so heights are largely imported; 20.7 % have a number of
    floors and 31.1 % a specific use.'
  evidence:
  - city_summary
  - district_summary
  - validity
  limitations:
  - The offset of pairs that are not copies still includes shapes that were copied
    earlier and changed in the official map since.
- id: F6
  statement: 'Cross-checks. A blind review of 300 sampled cases on the 2025 orthophoto
    asked whether the photo agrees with the official map: matched 94 of 100 (94 %,
    needed 95 %); missing or outdated 55 of 100 (55 %, needed 80 %); surplus or shape
    differs 48 of 100 (48 %, needed 80 %). 63 outlines could not be judged and count
    as no agreement (the reader''s notes name trees or shadow for 47 of them); of
    the clear verdicts the shares are 98.9 %, 87.3 %, 60.8 %. The third class holds
    87 surplus footprints and 13 whose shape differs from a linked official building.
    At 27 of the 87 surplus footprints a building stands that fits the OpenStreetMap
    outline; at 40 there is nothing or no building. Dwelling buildings of the reference
    differ from the 2021 census by -1.6 % for the city and by -3.1 % to +2.0 % by
    district (tolerance ±5 %).'
  evidence:
  - photo_check_summary
  - photo_check_by_result
  - photo_check_cases
  - census_check
  limitations:
  - One AI reader judged the photos and no person has checked the verdicts; the case
    list is published for spot checks.
  - 'Official buildings whose geometry changed on or after the first flight day (10
    May 2025) were left out of the sample, and so were OpenStreetMap footprints whose
    only version is that recent. An OpenStreetMap footprint that was edited later
    stayed in: 5 of the 100 sampled were last edited after the flight, and the snapshot
    does not say whether their outline existed on that day.'
  - 'On the sheets the reader saw, the outline was displaced from the photo by up
    to 0.71 m, and by more than 0.3 m in 228 of the 300 cases (36 of the 47 cases
    where the fit of the outline decides): the photo was requested for a box rounded
    to whole metres and the outline drawn at its exact coordinates. Whether a building
    stands is hardly affected; the judgement of outline fit can be. The verdicts were
    not redone.'
  - The census is register based and five years older than the reference.
evidence:
  origin:
    definition:
      path: data/derived/origin.csv
      format: CSV
      kind: table
      generated_by: trace_origin
      table:
        key:
        - dataset
        - evidence
        columns:
        - name: dataset
          type: string
          label: Dataset
        - name: evidence
          type: string
          label: Evidence
        - name: label
          type: string
          label: Meaning
        - name: buildings
          type: integer
          label: Buildings
        - name: of_buildings
          type: integer
          label: Of buildings
        - name: share_pct
          type: number
          unit: '%'
          label: Share
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/origin.csv
      sha256: sha256:b55cb356c4db92d4c377216d51c95842c57e381c15d76944c45e3edd2d7a2494
  osm_buildings:
    definition:
      path: data/derived/osm-buildings.parquet
      format: Parquet (table keyed by feature_id; geometry is in data/source/osm-buildings-tallinn.parquet)
      kind: table
      generated_by: export
      table:
        key:
        - feature_id
        columns:
        - name: feature_id
          type: string
          label: OpenStreetMap id (w = way, r = relation)
        - name: version
          type: integer
          label: Object version
        - name: timestamp
          type: datetime
          label: Last edit
        - name: building
          type: string
          label: building=* value
        - name: height_m
          type: number
          unit: m
          label: Height
        - name: levels
          type: number
          label: Floors
        - name: etak_tag
          type: integer
          label: Official map id in the tags
        - name: has_official_tag
          type: boolean
          label: Has an official-data tag
        - name: import_2008_id
          type: boolean
          label: Way id of the 2008 import
        - name: area_m2
          type: number
          unit: m²
          label: Footprint
        - name: district
          type: string
          label: District
        - name: cell_id
          type: string
          label: Cell (500 m)
        - name: in_city
          type: boolean
          label: Centroid in Tallinn
        - name: scope
          type: string
          label: Scope
        - name: result
          type: string
          label: Result
        - name: cover
          type: number
          label: Share covered by official buildings
        - name: group
          type: string
          label: Group kind
        - name: vertex_share
          type: number
          label: Share of vertices on official vertices
        - name: on_other_official_structure
          type: boolean
          label: Lies on another official structure
      license: ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors)
        matched against the Estonian Topographic Database (Republic of Estonia Land
        and Spatial Development Board, 30.12.2026)
    files:
    - path: data/derived/osm-buildings.parquet
      sha256: sha256:2d32c3c8656ae26fd76825d1373ff25c913ead771d8c83d43b1468f6a1fa65d6
  overture_additions_table:
    definition:
      path: data/derived/overture-additions.csv
      format: CSV
      kind: table
      generated_by: trace_origin
      table:
        key:
        - source
        columns:
        - name: source
          type: string
          label: Origin in Overture
        - name: buildings
          type: integer
          label: Buildings
        - name: share_pct
          type: number
          unit: '%'
          label: Share
        - name: median_area_m2
          type: number
          unit: m²
          label: Median footprint
        - name: comparable
          type: integer
          label: Comparable
        - name: matched
          type: integer
          label: Matched
        - name: shape_differs
          type: integer
          label: Shape differs
        - name: surplus
          type: integer
          label: Surplus
        - name: shape_identical_pct
          type: number
          unit: '%'
          label: Shape copied from the official map
        - name: with_height_pct
          type: number
          unit: '%'
          label: With height
        - name: fills_osm_gap_alone
          type: integer
          label: 'Official buildings OSM does not match: matched by this origin alone'
        - name: fills_osm_gap_jointly
          type: integer
          label: 'Official buildings OSM does not match: matched only together with
            other Overture footprints'
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/overture-additions.csv
      sha256: sha256:f96c0db087881820b88f3175b2867cc1ff990fa11c616db011a5c4b3bf878361
  district_summary:
    definition:
      path: data/derived/district-summary.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - dataset
        - district
        columns:
        - name: dataset
          type: string
          label: Dataset
        - name: district
          type: string
          label: District
        - name: core_reference
          type: integer
          label: Core official buildings
        - name: core_area_m2
          type: integer
          unit: m²
          label: Core footprint area
        - name: matched
          type: integer
          label: Matched
        - name: matched_area_m2
          type: integer
          unit: m²
          label: Matched area
        - name: outdated_shape
          type: integer
          label: Outdated shape
        - name: outdated_shape_area_m2
          type: integer
          unit: m²
          label: Outdated shape area
        - name: missing
          type: integer
          label: Missing
        - name: missing_area_m2
          type: integer
          unit: m²
          label: Missing area
        - name: matched_pct
          type: number
          unit: '%'
          label: Matched
        - name: matched_area_pct
          type: number
          unit: '%'
          label: Matched by area
        - name: candidates
          type: integer
          label: Footprints
        - name: comparable_candidates
          type: integer
          label: Comparable footprints
        - name: surplus
          type: integer
          label: Surplus
        - name: surplus_area_m2
          type: integer
          unit: m²
          label: Surplus area
        - name: surplus_pct
          type: number
          unit: '%'
          label: Surplus
        - name: surplus_on_other_official_structure
          type: integer
          label: Surplus on a structure of the official map's other layers
        - name: surplus_on_canopy
          type: integer
          label: Surplus on an official canopy
        - name: surplus_on_greenhouse
          type: integer
          label: Surplus on an official greenhouse
        - name: surplus_on_other_structure
          type: integer
          label: Surplus on an official structure of the type 'other'
        - name: surplus_on_underground_garage
          type: integer
          label: Surplus on an official underground garage
        - name: surplus_on_underground_cellar
          type: integer
          label: Surplus on an official underground cellar
        - name: surplus_on_underground_building_other
          type: integer
          label: Surplus on another official underground building
        - name: shape_differs
          type: integer
          label: Shape differs
        - name: shape_differs_area_m2
          type: integer
          unit: m²
          label: Shape differs area
        - name: offset_identical_n
          type: integer
          label: 1:1 pairs, copied shape
        - name: offset_identical_median_m
          type: number
          unit: m
          label: Offset median, copied shape
        - name: offset_identical_p90_m
          type: number
          unit: m
          label: Offset 90th pct, copied shape
        - name: iou_identical_median
          type: number
          label: IoU median, copied shape
        - name: offset_other_n
          type: integer
          label: 1:1 pairs, other shape
        - name: offset_other_median_m
          type: number
          unit: m
          label: Offset median, other shape
        - name: offset_other_p90_m
          type: number
          unit: m
          label: Offset 90th pct, other shape
        - name: iou_other_median
          type: number
          label: IoU median, other shape
        - name: height_pct
          type: number
          unit: '%'
          label: With height (largely imported)
        - name: levels_pct
          type: number
          unit: '%'
          label: With floors
        - name: height_or_levels_pct
          type: number
          unit: '%'
          label: With height or floors
        - name: specific_use_pct
          type: number
          unit: '%'
          label: With a specific use
        - name: invalid_geometry
          type: integer
          label: Invalid geometries
        - name: duplicate_pairs
          type: integer
          label: Near-duplicate pairs
        - name: overlap_pairs
          type: integer
          label: Overlapping pairs
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/district-summary.csv
      sha256: sha256:d82e03540153e9c5a426cc2d92309a3af52535ddca23e3257e54e4ba678aa793
  sensitivity:
    definition:
      path: data/derived/sensitivity.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - dataset
        - link_share_pct
        - cover_share_pct
        columns:
        - name: dataset
          type: string
          label: Dataset
        - name: link_share_pct
          type: integer
          unit: '%'
          label: Link threshold
        - name: cover_share_pct
          type: integer
          unit: '%'
          label: Cover threshold
        - name: accepted_rule
          type: boolean
          label: Accepted rule
        - name: core_reference
          type: integer
          label: Core official buildings
        - name: matched
          type: integer
          label: Matched
        - name: outdated_shape
          type: integer
          label: Outdated shape
        - name: missing
          type: integer
          label: Missing
        - name: matched_pct
          type: number
          unit: '%'
          label: Matched
        - name: matched_area_pct
          type: number
          unit: '%'
          label: Matched by area
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/sensitivity.csv
      sha256: sha256:30f90fca9faa352ae7e5ade5472bee901fbe5c73f85ad1fbbece9efce830bef3
  reference_buildings:
    definition:
      path: data/derived/reference-buildings.parquet
      format: Parquet (table keyed by etak_id; geometry is in data/source/etak-buildings-tallinn.parquet)
      kind: table
      generated_by: export
      table:
        key:
        - etak_id
        columns:
        - name: etak_id
          type: integer
          label: Official map id
        - name: tyyp_tekst
          type: string
          label: Official building type
        - name: ehr_gid
          type: string
          label: Building Register id
        - name: ehr_status
          type: string
          label: Register status
        - name: use_code
          type: string
          label: Main use code
        - name: korgus_m
          type: number
          unit: m
          label: Official height
        - name: geom_muutmisaeg
          type: datetime
          label: Last change of the official geometry
        - name: area_m2
          type: number
          unit: m²
          label: Footprint
        - name: district
          type: string
          label: District
        - name: cell_id
          type: string
          label: Cell (500 m)
        - name: in_city
          type: boolean
          label: Centroid in Tallinn
        - name: scope
          type: string
          label: Scope
        - name: osm_result
          type: string
          label: Result in OpenStreetMap
        - name: osm_cover
          type: number
          label: Share covered by OpenStreetMap
        - name: osm_group
          type: string
          label: Group kind, OpenStreetMap
        - name: overture_result
          type: string
          label: Result in Overture
        - name: overture_cover
          type: number
          label: Share covered by Overture
        - name: overture_group
          type: string
          label: Group kind, Overture
      license: 'Official attributes: Republic of Estonia Land and Spatial Development
        Board open data licence (Estonian Topographic Database, 30.12.2026). Result
        columns: ODbL 1.0, because they are derived from OpenStreetMap and Overture'
    files:
    - path: data/derived/reference-buildings.parquet
      sha256: sha256:3a9e2eaf1dc178483dff05907eabb3ad5e62ecfcbe134d37b51c99e87d43a445
  cells:
    definition:
      path: data/derived/cells.geojson
      format: GeoJSON (EPSG:4326)
      kind: geodata
      generated_by: export
      license: ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors)
        and Overture Maps data (Overture Maps Foundation, release 2026-12-16.0; includes
        Microsoft ML Buildings, ODbL, and Esri Community Maps, CC BY 4.0), matched
        against the Estonian Topographic Database (Republic of Estonia Land and Spatial
        Development Board, 30.12.2026)
    files:
    - path: data/derived/cells.geojson
      sha256: sha256:8a111f95e6f614c24b8aaf12155e0358160ac133fe19966f2a18fb6c379d10fb
  lag_by_year:
    definition:
      path: data/derived/lag-by-year.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - geometry_year
        columns:
        - name: geometry_year
          type: integer
          label: Year of last official geometry change
        - name: core_reference
          type: integer
          label: Core official buildings
        - name: osm_matched
          type: integer
          label: OSM matched
        - name: osm_matched_pct
          type: number
          unit: '%'
          label: OSM matched
        - name: osm_missing
          type: integer
          label: OSM missing
        - name: overture_matched
          type: integer
          label: Overture matched
        - name: overture_matched_pct
          type: number
          unit: '%'
          label: Overture matched
        - name: overture_missing
          type: integer
          label: Overture missing
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/lag-by-year.csv
      sha256: sha256:e82b02a319169b7976e9d43f3ce2292c53cf3b7c9b6f17088ac7b055ca4edc5d
  disagreements:
    definition:
      path: data/derived/disagreements.geojson
      format: GeoJSON (EPSG:4326)
      kind: geodata
      generated_by: export
      license: ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors)
        and Overture Maps data (Overture Maps Foundation, release 2026-12-16.0; includes
        Microsoft ML Buildings, ODbL, and Esri Community Maps, CC BY 4.0), matched
        against the Estonian Topographic Database (Republic of Estonia Land and Spatial
        Development Board, 30.12.2026); official footprints under the Land and Spatial
        Development Board open data licence
    files:
    - path: data/derived/disagreements.geojson
      sha256: sha256:965bc7ae9fdd453e44a8c0671c17181b0ca45cdcabb164e196ebf72c604c2480
  worst_cells:
    definition:
      path: data/derived/worst-cells.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - rank
        columns:
        - name: rank
          type: integer
          label: Rank
        - name: cell_id
          type: string
          label: Cell (500 m)
        - name: district
          type: string
          label: District
        - name: core_reference
          type: integer
          label: Core official buildings
        - name: osm_matched
          type: integer
          label: OSM matched
        - name: osm_outdated_shape
          type: integer
          label: OSM outdated shape
        - name: osm_missing
          type: integer
          label: OSM missing
        - name: osm_matched_pct
          type: number
          unit: '%'
          label: OSM matched
        - name: overture_matched_pct
          type: number
          unit: '%'
          label: Overture matched
        - name: osm_surplus
          type: integer
          label: OSM surplus
        - name: lon
          type: number
          label: Longitude
        - name: lat
          type: number
          label: Latitude
        - name: osm_map_url
          type: string
          label: OpenStreetMap link
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/worst-cells.csv
      sha256: sha256:dd7cba628f26c932f947f25e328b0ebbea7b6b6e78e74d3d8e13fa56dd73c642
  overture_additions:
    definition:
      path: data/derived/overture-additions.parquet
      format: GeoParquet (EPSG:3301)
      kind: geodata
      generated_by: export
      license: ODbL 1.0; Overture Maps Foundation release 2026-12-16.0 (Microsoft
        ML Buildings ODbL, Esri Community Maps CC BY 4.0), matched against the Estonian
        Topographic Database (Republic of Estonia Land and Spatial Development Board,
        30.12.2026)
    files:
    - path: data/derived/overture-additions.parquet
      sha256: sha256:41cfc9bdaffdfabb45c3366cf793428d7dfcd0588700d8cc282741133bfaba26
  city_summary:
    definition:
      path: data/derived/city-summary.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - measure
        columns:
        - name: measure
          type: string
          label: Measure
        - name: label
          type: string
          label: Meaning
        - name: unit
          type: string
          label: Unit
        - name: osm
          type: number
          label: OpenStreetMap
        - name: overture
          type: number
          label: Overture
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/city-summary.csv
      sha256: sha256:1058fc1085881700af54859a9fc35fbe5448c582f25c80b34e68f97a382f4598
  validity:
    definition:
      path: data/derived/validity.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - dataset
        columns:
        - name: dataset
          type: string
          label: Dataset
        - name: features
          type: integer
          label: Footprints
        - name: invalid_geometry
          type: integer
          label: Invalid geometries
        - name: overlap_pairs
          type: integer
          label: Overlapping pairs
        - name: duplicate_pairs
          type: integer
          label: Near-duplicate pairs
        - name: features_in_overlap
          type: integer
          label: Footprints in an overlap
      downloads:
      - csv
      license: 'ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors)
        and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched
        against the Estonian Topographic Database: Republic of Estonia Land and Spatial
        Development Board, 30.12.2026'
    files:
    - path: data/derived/validity.csv
      sha256: sha256:4a18eac6048b18e8dc8dce3ee77dc7e360215d4e697755f6d4301de9ee0e6bf3
  photo_check_summary:
    definition:
      path: data/derived/photo-check-summary.csv
      format: CSV
      kind: table
      generated_by: cross_check_photo
      table:
        key:
        - sample_class
        columns:
        - name: sample_class
          type: string
          label: Sample class
        - name: frame_size
          type: integer
          label: Cases the sample was drawn from
        - name: cases
          type: integer
          label: Cases
        - name: building
          type: integer
          label: Building
        - name: building_other_shape
          type: integer
          label: Building, other shape
        - name: other_structure
          type: integer
          label: Other structure
        - name: nothing
          type: integer
          label: Nothing
        - name: unclear
          type: integer
          label: Unclear
        - name: not_reviewed
          type: integer
          label: Not reviewed
        - name: official_map_confirmed
          type: integer
          label: Photo agrees with the official map
        - name: confirmed_pct
          type: number
          unit: '%'
          label: Agrees
        - name: decided
          type: integer
          label: Cases with a clear verdict
        - name: confirmed_of_decided_pct
          type: number
          unit: '%'
          label: Agrees, of clear verdicts
        - name: ci95_low_pct
          type: number
          unit: '%'
          label: 95 % interval, low
        - name: ci95_high_pct
          type: number
          unit: '%'
          label: 95 % interval, high
        - name: required_pct
          type: number
          unit: '%'
          label: Required
        - name: passed
          type: boolean
          label: Passed
      downloads:
      - csv
      license: 'ODbL 1.0 for the case list and results, which are derived from OpenStreetMap
        (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic
        of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this
        project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of
        Estonia Land and Spatial Development Board'
    files:
    - path: data/derived/photo-check-summary.csv
      sha256: sha256:3ade2ea502f2994ee8e40b0f5d9018cc3c786b15b1c79a6ecba838d1d57d485e
  photo_check_by_result:
    definition:
      path: data/derived/photo-check-by-result.csv
      format: CSV
      kind: table
      generated_by: cross_check_photo
      table:
        key:
        - pipeline_result
        columns:
        - name: pipeline_result
          type: string
          label: Pipeline result
        - name: sample_class
          type: string
          label: Sample class
        - name: cases
          type: integer
          label: Cases
        - name: building
          type: integer
          label: Building
        - name: building_other_shape
          type: integer
          label: Building, other shape
        - name: other_structure
          type: integer
          label: Other structure
        - name: nothing
          type: integer
          label: Nothing
        - name: unclear
          type: integer
          label: Unclear
        - name: not_reviewed
          type: integer
          label: Not reviewed
        - name: official_map_confirmed
          type: integer
          label: Photo agrees with the official map
        - name: confirmed_pct
          type: number
          unit: '%'
          label: Agrees
        - name: decided
          type: integer
          label: Cases with a clear verdict
        - name: confirmed_of_decided_pct
          type: number
          unit: '%'
          label: Agrees, of clear verdicts
        - name: ci95_low_pct
          type: number
          unit: '%'
          label: 95 % interval, low
        - name: ci95_high_pct
          type: number
          unit: '%'
          label: 95 % interval, high
      downloads:
      - csv
      license: 'ODbL 1.0 for the case list and results, which are derived from OpenStreetMap
        (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic
        of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this
        project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of
        Estonia Land and Spatial Development Board'
    files:
    - path: data/derived/photo-check-by-result.csv
      sha256: sha256:83ce64f41b467b42d431f11723a68c0b5849c4960b203ba200a434d95fab58f2
  photo_check_cases:
    definition:
      path: data/derived/photo-check-cases.csv
      format: CSV
      kind: table
      generated_by: cross_check_photo
      table:
        key:
        - case_id
        columns:
        - name: case_id
          type: string
          label: Case
        - name: sample_class
          type: string
          label: Sample class
        - name: pipeline_result
          type: string
          label: Pipeline result
        - name: outline_from
          type: string
          label: Outline shown
        - name: frame_size
          type: integer
          label: Cases the sample was drawn from
        - name: area_m2
          type: number
          unit: m²
          label: Footprint
        - name: district
          type: string
          label: District
        - name: x_3301
          type: number
          label: Easting (L-EST97)
        - name: y_3301
          type: number
          label: Northing (L-EST97)
        - name: lon
          type: number
          label: Longitude
        - name: lat
          type: number
          label: Latitude
        - name: last_change
          type: string
          label: Last change (official geometry, or last OpenStreetMap edit)
        - name: osm_version
          type: number
          label: OpenStreetMap version
        - name: changed_after_photo
          type: boolean
          label: Changed on or after the first flight day
        - name: photo_url
          type: string
          label: Orthophoto link
        - name: osm_map_url
          type: string
          label: OpenStreetMap link
        - name: verdict
          type: string
          label: Verdict
        - name: note
          type: string
          label: Note
        - name: official_map_confirmed
          type: boolean
          label: Photo agrees with the official map
      downloads:
      - csv
      license: 'ODbL 1.0 for the case list and results, which are derived from OpenStreetMap
        (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic
        of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this
        project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of
        Estonia Land and Spatial Development Board'
    files:
    - path: data/derived/photo-check-cases.csv
      sha256: sha256:b81c14ec5db14b160670414a0285a4b77f04124d7518698b9d001765baa2647e
  census_check:
    definition:
      path: data/derived/census-check.csv
      format: CSV
      kind: table
      generated_by: cross_check_census
      table:
        key:
        - area
        columns:
        - name: area
          type: string
          label: Area
        - name: census_2021_residential_buildings
          type: integer
          label: 'Census 2021: residential buildings with dwellings'
        - name: census_2021_all_buildings_with_dwellings
          type: integer
          label: 'Census 2021: all buildings with dwellings'
        - name: reference_existing_dwelling_buildings
          type: integer
          label: 'Reference: existing dwelling buildings'
        - name: difference_pct
          type: number
          unit: '%'
          label: Difference
        - name: tolerance_pct
          type: number
          unit: '%'
          label: Tolerance
        - name: within_tolerance
          type: boolean
          label: Within tolerance
      downloads:
      - csv
      license: 'CC BY-SA 4.0. Contains counts of Statistics Estonia, census 2021,
        table RL21202 (Source: Statistics Estonia). Reference counts from ETAK buildings
        with Building Register attributes: Republic of Estonia Land and Spatial Development
        Board, 28.12.2026'
    files:
    - path: data/derived/census-check.csv
      sha256: sha256:094500fbffab78fd9b26ea5e40af8bc59890b354b9d1173fc0c366a28a7c3b5c
---
# Findings

How up to date are the building footprints of OpenStreetMap and Overture in Tallinn, how much of them comes from the official map, and where do they disagree with it today?

Scope: Tallinn (8 city districts, 51,329 official buildings, 55,260 OpenStreetMap and 58,943 Overture footprints), matched in EPSG:3301. Run: `run-20261230-142047`. Validation: **warning**.

## F1

OpenStreetMap's building footprints in Tallinn are not independent of the official map. Of 55,260 OpenStreetMap buildings, 58.6 % still have a way id from the bulk import of September 2008, 80.3 % carry an official map id, 87.9 % carry any official-data tag (that id, or a source tag that names the mapping agency or the address register), 92.7 % have the import id or any official-data tag, and 23.4 % have a shape copied from today's official map (chance level 0.54 % per vertex). Overture takes 93.8 % of its Tallinn buildings from OpenStreetMap.

Evidence:

- [origin](data/derived/origin.csv)
- [osm_buildings](data/derived/osm-buildings.parquet)
- [overture_additions_table](data/derived/overture-additions.csv)

Limitation: An official id or address tag shows a link to official data, not that the shape was copied; the copied-shape share is the direct evidence on shape.

Limitation: The 2008 import is identified by its way id range, as described on the OpenStreetMap wiki; its source is undocumented and only probably the official base map.

## F2

Against the official map of 2026-12-30, OpenStreetMap (2026-12-30) matches 44,216 of 45,734 core official buildings (96.68 %; 98.74 % by footprint area), has an outdated shape for 610 and has no linked footprint for 908. The share depends on the cover threshold: 97.72 % at 30 %, 96.68 % at the accepted 50 % and 93.41 % at 70 %. Because of F1 this measures how well OpenStreetMap follows the official map, not how accurate it is on its own.

Evidence:

- [district_summary](data/derived/district-summary.csv)
- [sensitivity](data/derived/sensitivity.csv)
- [reference_buildings](data/derived/reference-buildings.parquet)
- [cells](data/derived/cells.geojson)

Limitation: Core official buildings are 20 m² or larger, standing, and not listed as planned or under construction in the Building Register; the other groups are reported separately.

Limitation: 17,773 official buildings in Tallinn have no register status; 14,273 of them are in the core set and the others are left out by size or type.

Limitation: Linked means an overlap of at least 30 % of the smaller footprint and at least 2 m²; a missing building may still be touched by a footprint below that rule.

## F3

OpenStreetMap lags on recent changes. Of the 2,105 core official buildings whose geometry changed in the 12 months before the snapshot it matches 78.4 %, and 84.0 % of the 3,402 changed in 24 months. In the other direction 2,930 comparable OpenStreetMap footprints (6.17 %) have no linked official building; 956 of them lie on something the official map records in another layer (765 on a canopy, 29 on a greenhouse, 116 on another structure, 46 on an underground building).

Evidence:

- [lag_by_year](data/derived/lag-by-year.csv)
- [district_summary](data/derived/district-summary.csv)
- [disagreements](data/derived/disagreements.geojson)
- [worst_cells](data/derived/worst-cells.csv)

Limitation: The date is the last change of the official geometry, not the year of construction.

Limitation: The worst cell is E538500N6588000 in Haabersti (82.5 % matched of 57).

## F4

Overture release 2026-12-16.0 adds 3,679 footprints to its OpenStreetMap part: 1,004 from Esri Community Maps (median 21 m², 90 % with a shape copied from the official map); 2,675 from Microsoft ML Buildings (median 24 m², 0 % with a shape copied from the official map). Of the 1,518 core official buildings that OpenStreetMap does not match, these footprints match 430 on their own and help to match 5 more together with Overture's OpenStreetMap part; 1,645 comparable ones have no linked official building. Overture as a whole matches 97.62 % of the core official buildings, although its OpenStreetMap content dates from 2026-11-28, 32 days before the official snapshot.

Evidence:

- [overture_additions_table](data/derived/overture-additions.csv)
- [overture_additions](data/derived/overture-additions.parquet)
- [district_summary](data/derived/district-summary.csv)

Limitation: Overture is shown as what it adds to OpenStreetMap, not as a second independent dataset.

Limitation: Overture gives no class to some footprints whose OpenStreetMap source is tagged as a ruin, building site or similar. 192 objects of the same version are left out of the comparable set for OpenStreetMap but counted for Overture, 52 of them as surplus.

## F5

Where a shape is copied from the official map the centroid offset says nothing: median 0.0 m over 11,753 one-to-one pairs. For the other 27,167 pairs the median offset is 0.39 m and the 90th percentile 1.41 m. 68.9 % of OpenStreetMap buildings have a height and 98.7 % of the comparable heights are within 0.5 m of the official one, so heights are largely imported; 20.7 % have a number of floors and 31.1 % a specific use.

Evidence:

- [city_summary](data/derived/city-summary.csv)
- [district_summary](data/derived/district-summary.csv)
- [validity](data/derived/validity.csv)

Limitation: The offset of pairs that are not copies still includes shapes that were copied earlier and changed in the official map since.

## F6

Cross-checks. A blind review of 300 sampled cases on the 2025 orthophoto asked whether the photo agrees with the official map: matched 94 of 100 (94 %, needed 95 %); missing or outdated 55 of 100 (55 %, needed 80 %); surplus or shape differs 48 of 100 (48 %, needed 80 %). 63 outlines could not be judged and count as no agreement (the reader's notes name trees or shadow for 47 of them); of the clear verdicts the shares are 98.9 %, 87.3 %, 60.8 %. The third class holds 87 surplus footprints and 13 whose shape differs from a linked official building. At 27 of the 87 surplus footprints a building stands that fits the OpenStreetMap outline; at 40 there is nothing or no building. Dwelling buildings of the reference differ from the 2021 census by -1.6 % for the city and by -3.1 % to +2.0 % by district (tolerance ±5 %).

Evidence:

- [photo_check_summary](data/derived/photo-check-summary.csv)
- [photo_check_by_result](data/derived/photo-check-by-result.csv)
- [photo_check_cases](data/derived/photo-check-cases.csv)
- [census_check](data/derived/census-check.csv)

Limitation: One AI reader judged the photos and no person has checked the verdicts; the case list is published for spot checks.

Limitation: Official buildings whose geometry changed on or after the first flight day (10 May 2025) were left out of the sample, and so were OpenStreetMap footprints whose only version is that recent. An OpenStreetMap footprint that was edited later stayed in: 5 of the 100 sampled were last edited after the flight, and the snapshot does not say whether their outline existed on that day.

Limitation: On the sheets the reader saw, the outline was displaced from the photo by up to 0.71 m, and by more than 0.3 m in 228 of the 300 cases (36 of the 47 cases where the fit of the outline decides): the photo was requested for a box rounded to whole metres and the outline drawn at its exact coordinates. Whether a building stands is hardly affected; the judgement of outline fit can be. The verdicts were not redone.

Limitation: The census is register based and five years older than the reference.

## Assumptions and limitations

- The reference is the official topographic map (ETAK), not the Building Register. The register only supplies status and main use, joined by etak_id. ETAK holds the surveyed footprints; the register holds what was declared. Neither proves that a building stands today, so the word used is 'official map', and the photo review reports how often it is right.
- OpenStreetMap and Overture are not treated as independent of the reference. The shares that descend from official data are reported before any completeness figure, and the matched share is read as 'follows the official map', not as accuracy. Most OpenStreetMap buildings in Tallinn were imported from official data in 2008 and later, and the official map is the mappers' list of what to add. A high matched share is partly built in.
- Two footprints are linked when they overlap by at least 30 % of the smaller one and by at least 2 m². Linked footprints form groups (1:1, 1:n, n:1, n:m). A footprint is matched when its linked partners together (their union) cover at least 50 % of it, has an outdated or different shape when linked but covered less, and is missing or surplus when nothing is linked. A footprint with a smaller overlap than the link rule asks is not linked. Measuring against the smaller footprint catches annexes and terrace houses, the 30 % share ignores slivers along shared walls, and groups keep a terrace drawn as one polygon or as ten from counting as an error. The headline is published for cover thresholds of 30, 50 and 70 %.
- Core reference buildings are official buildings of 20 m² or more that are not ruins, foundations or buildings under construction, and that the register does not list as planned or under construction. The other groups are matched too and reported separately. A building that the register lists as demolished or being demolished stays in the core set as long as the official map shows it. The official map's guide sets 16 m² as the lower limit for a building and smaller ones are recorded only here and there, so the smallest sizes are at its own limit; ruins, foundations and planned buildings are not something an open map should be expected to show.
- A footprint of OpenStreetMap or Overture counts as surplus only if it is 20 m² or more and is not tagged as a greenhouse, roof, ruin, building site, carport, container, kiosk, tent or shelter, and is not underground. Surplus that lies on something the official map records in another layer (a canopy, a greenhouse, another structure or an underground building) is counted and shown separately, by kind. The official map does not record those kinds of structure as buildings, so their absence from its building layer is not a disagreement.
- A building belongs to Tallinn, to a district and to a 500 m cell by its centroid. Footprints up to 100 m outside the city are loaded so that buildings on the boundary find their partners. The centroid gives every building exactly one place; the margin avoids false gaps at the edge.
- A shape counts as copied from the official map when at least 90 % of its vertices lie within 0.3 m of a vertex of today's official map. Every vertex counts once; the coordinate that closes a ring is not a second vertex. Independent drawing puts a vertex that close only by chance (the chance level is measured by moving the vertices 3 m east and is reported). Centroid offsets are shown separately for copied and other shapes, because the offset of a copy says nothing about positional accuracy.
- Overture is shown as what it adds to OpenStreetMap: its footprints from other origins, what they match and what they add without an official counterpart. About 94 % of Overture's Tallinn buildings are OpenStreetMap objects of an earlier date, so comparing the two as equals would count the same data twice.
- The photo review asks one question for every sampled case: does the 2025 orthophoto agree with what the official map says at this place? Left out of the sample are official buildings whose geometry last changed on or after 10 May 2025, the first flight day, and OpenStreetMap footprints whose only version dates from that day or later. An OpenStreetMap footprint that was edited after the flight stays in and is flagged. A comparison with a reference is only as good as the reference, so the check measures how often the official map is right in each class. The photo cannot judge what was built after it was taken; for an edited OpenStreetMap footprint the snapshot does not say what the edit changed, so it cannot be excluded on that ground.
- OpenStreetMap buildings in Tallinn largely descend from official data, and Overture largely from OpenStreetMap. The matched share shows how closely they follow the official map, not how accurate they are on their own.
- The official map and OpenStreetMap are of 30 December 2026. Overture is release 2026-12-16.0, and the OpenStreetMap content inside it dates from 28 November 2026, 32 days earlier than the official snapshot.
- The official map is not ground truth. Its newest geometry in Tallinn is of 11 December 2026 and most shapes are years old; its guide sets 16 m² as the lower limit for a building, puts greenhouses and canopies in other layers and leaves out temporary structures; and the photo review finds official buildings that do not stand and standing buildings it lacks.
- About a third of the official buildings in Tallinn, mostly ancillary ones, have no Building Register record, and 1,265 buildings of the snapshot are not in the national combined file at all. Their status is unknown.
- Sheds, greenhouses, canopies and buildings under construction are compared only as far as their tags and the official layers allow. An untagged glasshouse or a shed the official map does not record counts as surplus although nobody is wrong. Overture gives no class to some footprints whose OpenStreetMap source is tagged as a ruin, building site or similar: 192 objects of the same version are left out for OpenStreetMap but counted for Overture, 52 of them as surplus.
- The photo review was done by one AI reader. No person has checked the verdicts. The photo is of 10 to 19 May 2025, with leaves on the trees; a fifth of the outlines could not be judged. Official buildings changed since the first flight day were left out of the sample, but an OpenStreetMap footprint was left out only if its single version is that recent, so a few sampled footprints were edited after the flight. On the sheets the reader saw, the outline was displaced from the photo by up to 0.71 m, and by more than 0.3 m in 228 of the 300 cases (36 of the 47 cases where the fit of the outline decides), because the photo was requested for a box rounded to whole metres. Whether a building stands is hardly affected by that; the judgement of outline fit can be. The verdicts were not redone.
- The matched share depends on the cover threshold: it is about one point higher at 30 % and about three points lower at 70 %.
- Outputs that hold OpenStreetMap or Overture footprints, or results derived from them, are published under ODbL 1.0 with the official map's attribution and date kept. This is a reading of the licences, not legal advice.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
