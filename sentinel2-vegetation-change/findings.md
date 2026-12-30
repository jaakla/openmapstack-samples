---
schema: openmapstack-findings/v1
project_id: sentinel2-vegetation-change
question: Where did vegetation cover in Elva municipality change between the summers
  of 2022 and 2025, and how many hectares were lost or gained?
run_id: run-20261230-134606
scope: Elva vald, Tartu maakond (73,203 ha including its part of Lake Võrtsjärv),
  summers of 2022 and 2025, 10 m cells in EPSG:3301
validation:
  status: warning
  checks:
  - id: source_pins_match
    status: passed
  - id: source_result_complete
    status: passed
  - id: source_licenses_resolved
    status: passed
  - id: scene_windows_match_pins
    status: passed
  - id: crs_known
    status: passed
  - id: geometry_valid
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_patch_id
    status: passed
  - id: parameters_match_manifest
    status: passed
  - id: reflectance_offset_handled
    status: passed
  - id: same_season_window
    status: passed
  - id: clear_observation_minimum
    status: passed
  - id: area_accounting_closes
    status: passed
  - id: patches_match_raster
    status: passed
  - id: farmland_and_water_masked
    status: passed
  - id: threshold_sensitivity_reported
    status: passed
  - id: cross_check_forest_loss_location
    status: passed
  - id: cross_check_forest_loss_area
    status: warning
  - id: cross_check_forest_notices
    status: passed
  - id: manifest_report_parity
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:31125977bc976e752ee98c084287107ab2b9f9dd52fb8f0c2d8035ff03fc6499
assumptions:
- id: A1
  statement: The area is Elva municipality (Elva vald, Tartu county), 732 km² including
    its part of Lake Võrtsjärv, as drawn in the official register of administrative
    units. Results are reported for its 85 settlement units.
  rationale: A municipality of this size has enough forestry, farmland, wetland and
    water to meet every trap of the method, lies inside one Sentinel-2 tile (35VME),
    and is covered by two independent sources for loss, the Global Forest Change product
    and the forest notices of the forest register.
- id: A2
  statement: The two years are 2022 and 2025. The season window is 1 June to 31 August
    in both years.
  rationale: Both summers follow the Sentinel-2 processing baseline 04.00 of 25 January
    2022, so no scene pair crosses the reflectance offset change; the Global Forest
    Change product covers loss up to 2025. Trees are in full leaf for the whole window,
    and the same window in both years keeps the season out of the difference.
- id: A3
  statement: A scene is used when at least 60 % of the municipality is clear in its
    scene classification layer. Of these, the two clearest scenes of each calendar
    month on different dates are taken, six at most per summer.
  rationale: A fixed rule chooses the scenes, not the analyst. Spreading them over
    the three months keeps the two composites comparable; two per month keeps the
    pinned imagery near 600 MB.
- id: A4
  statement: A pixel observation is clear when the scene classification layer says
    vegetation, not vegetated or water (classes 4, 5 and 6), neither band is no data,
    and the red and near infrared reflectances together are at least 0.01. Cloud,
    cloud shadow, cirrus, saturated, dark area, unclassified and snow are masked.
  rationale: Classes 3, 8, 9 and 10 are the cloud and shadow classes. Dark area and
    unclassified pixels are mostly undetected shadow and cloud edge, so they are masked
    as well. Where red plus near infrared is below 0.01 the index is a ratio of two
    near-zero values, which is noise; such an observation has no NDVI and does not
    count towards the three clear observations.
- id: A5
  statement: The vegetation index is NDVI from the 10 m red (B04) and near infrared
    (B08) bands, on reflectance converted with the scale and offset of each scene's
    own metadata. The value of a summer is the highest NDVI among the clear observations
    of the pixel.
  rationale: NDVI is the standard measure of green vegetation cover and needs only
    10 m bands. Cloud and shadow that escape the mask lower NDVI, so the maximum is
    the composite least affected by them; it also catches a meadow before it is mown.
- id: A6
  statement: A pixel needs at least three clear observations in each summer. Otherwise
    it is no data, not “no change”.
  rationale: With one or two observations a single bad one decides the value. Three
    of five or six scenes is at least half of them.
- id: A7
  statement: Loss is an NDVI difference (2025 minus 2022) at or below the median minus
    4 robust standard deviations, gain at or above the median plus 4 (1.4826 × median
    absolute deviation), both taken over all compared pixels. The result is also given
    at 3.5 and 4.5.
  rationale: The median removes the difference between the two summers that all land
    shares, and the robust spread describes unchanged land without being stretched
    by the changed pixels. At 4 standard deviations chance alone would mark about
    1 ha of 40,000 ha; at 3 it would mark about 50 ha, the size of the result itself.
- id: A8
  statement: Loss and gain are mapped in patches of at least 0.25 ha (25 cells that
    share sides). Smaller groups count as stable.
  rationale: Single pixels and thin strings along edges are mostly mixed pixels and
    small shifts between images. 0.25 ha keeps small clearings and removes most of
    that noise.
- id: A9
  statement: Arable land and water of the Estonian Topographic Database, and one cell
    (10 m) beside them, are left out of the analysis. All other land is analysed;
    forest and shrub land is also reported separately.
  rationale: A field is bare, green or yellow depending on the crop and the week,
    so its NDVI difference says nothing about vegetation cover. The guard cell removes
    pixels that mix field and non-field.
- id: A10
  statement: Scenes are resampled from their UTM grid (EPSG:32635) to the 10 m grid
    in EPSG:3301 by taking the source pixel that contains each cell centre. Every
    cell is 100 m² in EPSG:3301.
  rationale: Nearest-neighbour resampling blends no values, and all scenes share one
    tile grid, so every scene of both years is resampled in exactly the same way.
warnings:
- id: METHOD-001
  severity: high
  layer: change_patches
  issue: two_date_difference_misses_regrown_clearings
  statement: 'The map compares two summers three years apart. A forest clearing of
    2022 or 2023 is green again with grass and shrubs by 2025, so its NDVI is back
    near the level of forest and it is not counted as loss. The loss figure is the
    area still clearly less green in 2025. It is not the area felled, and not a bound
    on it either: part of the loss is on peat fields and wetland, where nothing was
    felled.'
  mitigation: Read only the loss on forest and shrub land against felling, and expect
    it to be far below the felled area; see the cross-check by loss year. A yearly
    series or an index that uses the shortwave infrared would catch older clearings.
- id: METHOD-002
  severity: medium
  layer: change_patches
  issue: threshold_is_a_choice
  statement: The threshold of 4 robust standard deviations is a choice. At 3.5 and
    4.5 the lost and gained hectares differ by ten to thirty per cent, as the sensitivity
    table shows.
  mitigation: Quote the hectares with their range, not as a single exact figure.
- id: METHOD-003
  severity: medium
  layer: change_patches
  issue: mixed_pixels_and_residual_cloud
  statement: A 10 m pixel on an edge mixes two covers, and scenes are aligned to within
    a few metres, so thin strips along forest edges, roads and shores can show as
    change. Cloud and shadow that the scene classification missed can remain. Grassland
    outside mapped arable land is analysed, and a meadow mown or ploughed in one summer
    can show as loss.
  mitigation: The minimum patch of 0.25 ha, the guard band, the maximum composite
    and the minimum of three clear observations reduce these effects; they do not
    remove them. Check single patches against imagery before acting on them.
- id: METHOD-004
  severity: medium
  layer: change_patches
  issue: season_window_and_scene_dates
  statement: Both summers use 1 June to 31 August, but the clear scenes fall on different
    dates, mostly June and early July in 2025 and all three months in 2022. Vegetation
    that greens late, such as reed beds and bogs, can differ for that reason alone.
  mitigation: The median difference of all land is subtracted before thresholding.
    Treat change on wetland and lake shores with care; the land cover table shows
    it separately.
- id: DATA-001
  severity: low
  layer: change_patches
  issue: processing_baselines_differ
  statement: The 2022 scenes were processed with baseline 04.00 and the 2025 scenes
    with 05.11. Both carry the reflectance offset introduced in January 2022, which
    is handled from the metadata, but other processing differences between the baselines
    remain.
  mitigation: The median difference of all land absorbs a uniform shift. A reprocessed
    collection would remove the difference; Earth Search has none for 2022 over this
    area.
- id: DATA-002
  severity: low
  layer: change_patches
  issue: land_cover_is_current_state
  statement: The land cover mask is the topographic database of December 2026, not
    of 2022. Land that became arable or water after 2022 is masked, and former arable
    land is analysed.
  mitigation: Such changes are small in three years. The land cover table shows where
    change is found.
- id: CROSSCHECK-001
  severity: medium
  layer: change_patches
  issue: cross_check_definitions_differ
  statement: The Global Forest Change product maps tree cover loss by calendar year
    with Landsat pixels of about 28 m by 15 m here. This map shows lower summer greenness
    at 10 m between two summers. The periods overlap but do not match, and the two
    do not measure the same thing.
  mitigation: The accepted difference was fixed before the comparison. The result,
    pass or fail, is reported in the findings with the share mapped for each loss
    year.
findings:
- id: F1
  statement: Between the summers of 2022 and 2025, vegetation cover in Elva vald was
    lost on 520 ha and gained on 757 ha of the 39,700 ha of land that could be compared
    (net +236 ha). Loss is a fall of the summer maximum NDVI by at least 0.125, gain
    a rise by at least 0.069 (median change -0.028 -+ 4 robust standard deviations
    of 0.024), in patches of at least 0.25 ha. At k = 3.5 and 4.5 the loss is 596
    and 464 ha and the gain 984 and 591 ha.
  evidence:
  - change_patches
  - threshold_sensitivity
  - change_by_settlement
  limitations:
  - A two-date NDVI difference shows where the ground was less green in the second
    summer. A clearing that has regrown grass and shrubs by then is not counted as
    loss, and loss on peat fields and wetland is not felling, so the total is neither
    the area felled nor a bound on it (METHOD-001).
  - The threshold is a choice; the hectares move with it as the sensitivity table
    shows (METHOD-002).
- id: F2
  statement: '261 ha of the loss (50 %) and 404 ha of the gain (53 %) lie on forest
    and shrub land of the topographic database. The settlement units with the most
    loss are Teilma küla (110.4 ha), Väike-Rakke küla (109.3 ha), Astuvere küla (22.6
    ha), Rebaste küla (21.8 ha), Purtsi küla (19.3 ha); with the most gain Teilma
    küla (75.3 ha), Rebaste küla (58.4 ha), Verevi küla (52.4 ha), Koopsi küla (39.6
    ha), Väike-Rakke küla (29.5 ha). Of the gain on forest and shrub land, 247 ha
    lies where the Global Forest Change product dates a loss to 2022-2025 and 136
    ha where it dates one to 2001-2021: clearings that were bare in the first summer
    and green again in the second.'
  evidence:
  - change_by_settlement
  - change_by_land_cover
  - settlements
  limitations:
  - Gain on a clearing is ground vegetation and young trees, not the return of forest.
- id: F3
  statement: Arable land (38.0 % of the municipality, 38.7 % of its land), water (1.8
    %) and a 10 m guard band beside them (4.9 %) are left out, so crop rotation is
    not counted as change. Of the remaining 40,486 ha, 1.94 % had fewer than 3 clear
    observations in one of the summers and is no data.
  evidence:
  - change_by_land_cover
  - scenes
  limitations:
  - Mown or grazed grassland outside mapped arable land stays in the analysis (METHOD-003).
- id: F4
  statement: 'Cross-check with the Global Forest Change loss-year layer on the same
    forest and shrub cells: it reports 1,135 ha of loss for 2023-2025, against 261
    ha mapped here (-77 %; accepted -+30 %). The two totals are not the same land:
    of the product''s 1,135 ha, 205 ha (18 %) is mapped as loss here. 79 % of the
    mapped loss lies on loss pixels of 2022-2025 (required 70 %). By loss year the
    share mapped here is 2022: under 1 %, 2023: under 1 %, 2024: 14 %, 2025: 43 %.
    84 % of the mapped loss lies inside a forest notice for regeneration felling,
    clearing or sanitary felling decided from 2021-06-01 to 2025-08-31 (expected at
    least 75 %).'
  evidence:
  - forest_loss_cross_check
  - change_patches
  limitations:
  - The forest loss product has pixels of about 28 m by 15 m here, dates loss by calendar
    year, and counts tree cover, not greenness (CROSSCHECK-001).
  - A forest notice is a permission to fell, not a record of felling. No independent
    source was found for gain.
evidence:
  change_patches:
    definition:
      path: data/derived/change-patches.geojson
      format: GeoJSON (EPSG:4326)
      generated_by: export
    files:
    - path: data/derived/change-patches.geojson
      sha256: sha256:72db8b3d605dfc5ae1bdb76587aeb4ceda6f668b9fd99f1210d74abbda90a9d7
  threshold_sensitivity:
    definition:
      path: data/derived/threshold-sensitivity.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - k
        columns:
        - name: k
          type: number
          label: k
        - name: canonical
          type: boolean
          label: Accepted
        - name: loss_threshold_ndvi
          type: number
          label: Loss at or below
        - name: gain_threshold_ndvi
          type: number
          label: Gain at or above
        - name: loss_ha
          type: number
          unit: ha
          label: Loss
        - name: gain_ha
          type: number
          unit: ha
          label: Gain
        - name: woody_loss_ha
          type: number
          unit: ha
          label: Loss on forest and shrub land
        - name: woody_gain_ha
          type: number
          unit: ha
          label: Gain on forest and shrub land
        - name: loss_ha_before_minimum_patch
          type: number
          unit: ha
          label: Loss before minimum patch
        - name: gain_ha_before_minimum_patch
          type: number
          unit: ha
          label: Gain before minimum patch
      downloads:
      - csv
    files:
    - path: data/derived/threshold-sensitivity.csv
      sha256: sha256:588277ca2cfd6da15dd99ac0f70e720f2c8097ea11754f1e7e486e10a711d005
  change_by_settlement:
    definition:
      path: data/derived/change-by-settlement.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - ehak_code
        columns:
        - name: ehak_code
          type: string
          label: EHAK code
        - name: settlement
          type: string
          label: Settlement unit
        - name: type
          type: string
          label: Type
        - name: area_ha
          type: number
          unit: ha
          label: Area
        - name: arable_masked_ha
          type: number
          unit: ha
          label: Arable, masked
        - name: water_masked_ha
          type: number
          unit: ha
          label: Water, masked
        - name: guard_masked_ha
          type: number
          unit: ha
          label: Guard band, masked
        - name: analysed_ha
          type: number
          unit: ha
          label: Analysed
        - name: no_data_ha
          type: number
          unit: ha
          label: No data
        - name: compared_ha
          type: number
          unit: ha
          label: Compared
        - name: loss_ha
          type: number
          unit: ha
          label: Loss
        - name: gain_ha
          type: number
          unit: ha
          label: Gain
        - name: net_ha
          type: number
          unit: ha
          label: Net
        - name: woody_loss_ha
          type: number
          unit: ha
          label: Loss on forest and shrub land
        - name: woody_gain_ha
          type: number
          unit: ha
          label: Gain on forest and shrub land
        - name: loss_pct_of_compared
          type: number
          unit: '%'
          label: Loss share
        - name: gain_pct_of_compared
          type: number
          unit: '%'
          label: Gain share
      downloads:
      - csv
    files:
    - path: data/derived/change-by-settlement.csv
      sha256: sha256:fd01b3463cfef930d4f3287c1d3c2fa12ac82aa791e5f3add4549f222ad9fadb
  change_by_land_cover:
    definition:
      path: data/derived/change-by-land-cover.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - class_code
        columns:
        - name: class_code
          type: integer
          label: Class
        - name: land_cover
          type: string
          label: Land cover
        - name: role
          type: string
          label: Role
        - name: area_ha
          type: number
          unit: ha
          label: Area
        - name: guard_masked_ha
          type: number
          unit: ha
          label: Guard band, masked
        - name: analysed_ha
          type: number
          unit: ha
          label: Analysed
        - name: no_data_ha
          type: number
          unit: ha
          label: No data
        - name: compared_ha
          type: number
          unit: ha
          label: Compared
        - name: loss_ha
          type: number
          unit: ha
          label: Loss
        - name: gain_ha
          type: number
          unit: ha
          label: Gain
        - name: net_ha
          type: number
          unit: ha
          label: Net
        - name: loss_pct_of_compared
          type: number
          unit: '%'
          label: Loss share
        - name: gain_pct_of_compared
          type: number
          unit: '%'
          label: Gain share
      downloads:
      - csv
    files:
    - path: data/derived/change-by-land-cover.csv
      sha256: sha256:b6b5d5a47a47191978584fef0bd32b5ccec29812b24f791ffe1d1e6791712d05
  settlements:
    definition:
      path: data/derived/settlements.geojson
      format: GeoJSON (EPSG:4326)
      generated_by: export
    files:
    - path: data/derived/settlements.geojson
      sha256: sha256:90e4a3b01ae28dfe672bf21be7e388b45ddb538aa2f2e01dee22e011ebcc214b
  scenes:
    definition:
      path: data/derived/scenes.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - scene_id
        columns:
        - name: year
          type: integer
          label: Year
        - name: scene_id
          type: string
          label: Scene
        - name: date
          type: string
          label: Date
        - name: platform
          type: string
          label: Satellite
        - name: processing_baseline
          type: string
          label: Baseline
        - name: tile
          type: string
          label: Tile
        - name: tile_cloud_cover_pct
          type: number
          unit: '%'
          label: Tile cloud
        - name: clear_share_municipality_pct
          type: number
          unit: '%'
          label: Clear in the municipality
        - name: clear_share_analysed_land_pct
          type: number
          unit: '%'
          label: Clear on analysed land
        - name: low_reflectance_excluded_cells
          type: integer
          label: Clear-class cells without NDVI in the municipality
        - name: declared_scale
          type: number
          label: Declared scale
        - name: declared_offset
          type: number
          label: Declared offset
        - name: offset_already_applied
          type: boolean
          label: Offset already applied
        - name: applied_scale
          type: number
          label: Applied scale
        - name: applied_offset
          type: number
          label: Applied offset
        - name: product_uri
          type: string
          label: Product
      downloads:
      - csv
    files:
    - path: data/derived/scenes.csv
      sha256: sha256:a3a02fa8fa8da3f5d9a0295203a800f0e51ec28bc573b994e2e97e474700dcaf
  forest_loss_cross_check:
    definition:
      path: data/derived/forest-loss-cross-check.csv
      format: CSV
      kind: table
      generated_by: summarise
      table:
        key:
        - loss_year
        columns:
        - name: loss_year
          type: integer
          label: Loss year
        - name: hansen_loss_ha
          type: number
          unit: ha
          label: Forest loss product
        - name: of_which_mapped_as_loss_ha
          type: number
          unit: ha
          label: Of which mapped here
        - name: mapped_share_pct
          type: number
          unit: '%'
          label: Share mapped here
        - name: in_matched_period
          type: boolean
          label: In the compared years
      downloads:
      - csv
    files:
    - path: data/derived/forest-loss-cross-check.csv
      sha256: sha256:af139ed0011fe49f4304ae39285d8985ace3a5a515daa55a4862c86d6d25f58d
---
# Findings

Where did vegetation cover in Elva municipality change between the summers of 2022 and 2025, and how many hectares were lost or gained?

Scope: Elva vald, Tartu maakond (73,203 ha including its part of Lake Võrtsjärv), summers of 2022 and 2025, 10 m cells in EPSG:3301. Run: `run-20261230-134606`. Validation: **warning**.

## F1

Between the summers of 2022 and 2025, vegetation cover in Elva vald was lost on 520 ha and gained on 757 ha of the 39,700 ha of land that could be compared (net +236 ha). Loss is a fall of the summer maximum NDVI by at least 0.125, gain a rise by at least 0.069 (median change -0.028 -+ 4 robust standard deviations of 0.024), in patches of at least 0.25 ha. At k = 3.5 and 4.5 the loss is 596 and 464 ha and the gain 984 and 591 ha.

Evidence:

- [change_patches](data/derived/change-patches.geojson)
- [threshold_sensitivity](data/derived/threshold-sensitivity.csv)
- [change_by_settlement](data/derived/change-by-settlement.csv)

Limitation: A two-date NDVI difference shows where the ground was less green in the second summer. A clearing that has regrown grass and shrubs by then is not counted as loss, and loss on peat fields and wetland is not felling, so the total is neither the area felled nor a bound on it (METHOD-001).

Limitation: The threshold is a choice; the hectares move with it as the sensitivity table shows (METHOD-002).

## F2

261 ha of the loss (50 %) and 404 ha of the gain (53 %) lie on forest and shrub land of the topographic database. The settlement units with the most loss are Teilma küla (110.4 ha), Väike-Rakke küla (109.3 ha), Astuvere küla (22.6 ha), Rebaste küla (21.8 ha), Purtsi küla (19.3 ha); with the most gain Teilma küla (75.3 ha), Rebaste küla (58.4 ha), Verevi küla (52.4 ha), Koopsi küla (39.6 ha), Väike-Rakke küla (29.5 ha). Of the gain on forest and shrub land, 247 ha lies where the Global Forest Change product dates a loss to 2022-2025 and 136 ha where it dates one to 2001-2021: clearings that were bare in the first summer and green again in the second.

Evidence:

- [change_by_settlement](data/derived/change-by-settlement.csv)
- [change_by_land_cover](data/derived/change-by-land-cover.csv)
- [settlements](data/derived/settlements.geojson)

Limitation: Gain on a clearing is ground vegetation and young trees, not the return of forest.

## F3

Arable land (38.0 % of the municipality, 38.7 % of its land), water (1.8 %) and a 10 m guard band beside them (4.9 %) are left out, so crop rotation is not counted as change. Of the remaining 40,486 ha, 1.94 % had fewer than 3 clear observations in one of the summers and is no data.

Evidence:

- [change_by_land_cover](data/derived/change-by-land-cover.csv)
- [scenes](data/derived/scenes.csv)

Limitation: Mown or grazed grassland outside mapped arable land stays in the analysis (METHOD-003).

## F4

Cross-check with the Global Forest Change loss-year layer on the same forest and shrub cells: it reports 1,135 ha of loss for 2023-2025, against 261 ha mapped here (-77 %; accepted -+30 %). The two totals are not the same land: of the product's 1,135 ha, 205 ha (18 %) is mapped as loss here. 79 % of the mapped loss lies on loss pixels of 2022-2025 (required 70 %). By loss year the share mapped here is 2022: under 1 %, 2023: under 1 %, 2024: 14 %, 2025: 43 %. 84 % of the mapped loss lies inside a forest notice for regeneration felling, clearing or sanitary felling decided from 2021-06-01 to 2025-08-31 (expected at least 75 %).

Evidence:

- [forest_loss_cross_check](data/derived/forest-loss-cross-check.csv)
- [change_patches](data/derived/change-patches.geojson)

Limitation: The forest loss product has pixels of about 28 m by 15 m here, dates loss by calendar year, and counts tree cover, not greenness (CROSSCHECK-001).

Limitation: A forest notice is a permission to fell, not a record of felling. No independent source was found for gain.

## Assumptions and limitations

- The area is Elva municipality (Elva vald, Tartu county), 732 km² including its part of Lake Võrtsjärv, as drawn in the official register of administrative units. Results are reported for its 85 settlement units. A municipality of this size has enough forestry, farmland, wetland and water to meet every trap of the method, lies inside one Sentinel-2 tile (35VME), and is covered by two independent sources for loss, the Global Forest Change product and the forest notices of the forest register.
- The two years are 2022 and 2025. The season window is 1 June to 31 August in both years. Both summers follow the Sentinel-2 processing baseline 04.00 of 25 January 2022, so no scene pair crosses the reflectance offset change; the Global Forest Change product covers loss up to 2025. Trees are in full leaf for the whole window, and the same window in both years keeps the season out of the difference.
- A scene is used when at least 60 % of the municipality is clear in its scene classification layer. Of these, the two clearest scenes of each calendar month on different dates are taken, six at most per summer. A fixed rule chooses the scenes, not the analyst. Spreading them over the three months keeps the two composites comparable; two per month keeps the pinned imagery near 600 MB.
- A pixel observation is clear when the scene classification layer says vegetation, not vegetated or water (classes 4, 5 and 6), neither band is no data, and the red and near infrared reflectances together are at least 0.01. Cloud, cloud shadow, cirrus, saturated, dark area, unclassified and snow are masked. Classes 3, 8, 9 and 10 are the cloud and shadow classes. Dark area and unclassified pixels are mostly undetected shadow and cloud edge, so they are masked as well. Where red plus near infrared is below 0.01 the index is a ratio of two near-zero values, which is noise; such an observation has no NDVI and does not count towards the three clear observations.
- The vegetation index is NDVI from the 10 m red (B04) and near infrared (B08) bands, on reflectance converted with the scale and offset of each scene's own metadata. The value of a summer is the highest NDVI among the clear observations of the pixel. NDVI is the standard measure of green vegetation cover and needs only 10 m bands. Cloud and shadow that escape the mask lower NDVI, so the maximum is the composite least affected by them; it also catches a meadow before it is mown.
- A pixel needs at least three clear observations in each summer. Otherwise it is no data, not “no change”. With one or two observations a single bad one decides the value. Three of five or six scenes is at least half of them.
- Loss is an NDVI difference (2025 minus 2022) at or below the median minus 4 robust standard deviations, gain at or above the median plus 4 (1.4826 × median absolute deviation), both taken over all compared pixels. The result is also given at 3.5 and 4.5. The median removes the difference between the two summers that all land shares, and the robust spread describes unchanged land without being stretched by the changed pixels. At 4 standard deviations chance alone would mark about 1 ha of 40,000 ha; at 3 it would mark about 50 ha, the size of the result itself.
- Loss and gain are mapped in patches of at least 0.25 ha (25 cells that share sides). Smaller groups count as stable. Single pixels and thin strings along edges are mostly mixed pixels and small shifts between images. 0.25 ha keeps small clearings and removes most of that noise.
- Arable land and water of the Estonian Topographic Database, and one cell (10 m) beside them, are left out of the analysis. All other land is analysed; forest and shrub land is also reported separately. A field is bare, green or yellow depending on the crop and the week, so its NDVI difference says nothing about vegetation cover. The guard cell removes pixels that mix field and non-field.
- Scenes are resampled from their UTM grid (EPSG:32635) to the 10 m grid in EPSG:3301 by taking the source pixel that contains each cell centre. Every cell is 100 m² in EPSG:3301. Nearest-neighbour resampling blends no values, and all scenes share one tile grid, so every scene of both years is resampled in exactly the same way.
- The map compares two summers three years apart. A forest clearing of 2022 or 2023 is green again with grass and shrubs by 2025, so its NDVI is back near the level of forest and it is not counted as loss. The loss figure is the area still clearly less green in 2025. It is not the area felled, and not a bound on it either: part of the loss is on peat fields and wetland, where nothing was felled.
- The threshold of 4 robust standard deviations is a choice. At 3.5 and 4.5 the lost and gained hectares differ by ten to thirty per cent, as the sensitivity table shows.
- A 10 m pixel on an edge mixes two covers, and scenes are aligned to within a few metres, so thin strips along forest edges, roads and shores can show as change. Cloud and shadow that the scene classification missed can remain. Grassland outside mapped arable land is analysed, and a meadow mown or ploughed in one summer can show as loss.
- Both summers use 1 June to 31 August, but the clear scenes fall on different dates, mostly June and early July in 2025 and all three months in 2022. Vegetation that greens late, such as reed beds and bogs, can differ for that reason alone.
- The 2022 scenes were processed with baseline 04.00 and the 2025 scenes with 05.11. Both carry the reflectance offset introduced in January 2022, which is handled from the metadata, but other processing differences between the baselines remain.
- The land cover mask is the topographic database of December 2026, not of 2022. Land that became arable or water after 2022 is masked, and former arable land is analysed.
- The Global Forest Change product maps tree cover loss by calendar year with Landsat pixels of about 28 m by 15 m here. This map shows lower summer greenness at 10 m between two summers. The periods overlap but do not match, and the two do not measure the same thing.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
