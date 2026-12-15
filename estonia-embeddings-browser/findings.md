---
schema: openmapstack-findings/v1
project_id: estonia-satellite-embeddings-browser
question: 'Build an interactive OpenMapStack browser for Google Satellite Embedding
  V1 Annual (GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL) over Estonia supporting click-to-similarity
  heatmaps across multiple similarity metrics, multi-year change detection and change-vector
  similarity (2018/2021/2025), semantic land-cover hints (prototypes + OSM/CORINE),
  and on-demand high-res up to native 10 m streaming over a reference basemap. Adds
  TESSERA v1.1 embeddings as a second, never-mixed model on the same grid: a model
  selector drives every operation and a compare mode shows both models'' similarity
  heatmaps side by side.'
run_id: run-20261215-212145
scope: Estonia PoC bounding box (21.50°E–28.30°E, 57.45°N–59.85°N) across 2018, 2021,
  and 2025 with n=64 curated land-cover prototypes and optimal-n coverage sweep; TESSERA
  v1.1 2018, 2021, 2025 on the same grid as a second, never-mixed embedding model
validation:
  status: passed
  checks:
  - id: geometry_valid
    status: passed
  - id: crs_known
    status: passed
  - id: row_count_gt_zero
    status: passed
  - id: no_duplicate_landmark_id
    status: passed
  - id: no_null_landmark_id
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
  - id: manifest_report_parity
    status: passed
  - id: multiyear_valid_coverage_pct
    status: passed
  - id: unit_norm_tolerance
    status: passed
  - id: sea_similarity_coherence
    status: passed
  - id: urban_and_bog_coherence
    status: passed
  - id: temporal_change_range
    status: passed
  - id: prototype_count_n64
    status: passed
  - id: tessera_cube_pinned
    status: passed
  - id: tessera_grid_alignment
    status: passed
  - id: tessera_valid_coverage_pct
    status: passed
  - id: tessera_unit_norm_tolerance
    status: passed
  - id: tessera_nodata_rule_verified
    status: passed
  - id: tessera_prototype_classes_covered
    status: passed
validation_report: validation/latest-report.json
context_sha256: sha256:a26816f2468b7abd9b6d88196ec5f48cc406a9a15ef1f5a4de5b3d832a1224f1
assumptions:
- id: A1
  statement: Single-year similarity compares dequantized 64-D unit-length AlphaEarth
    vectors via ((v / 127.5)^2) * sign(v), with cosine similarity (dot product) as
    canonical default and Angular, Euclidean L2, Manhattan L1, and Gaussian RBF as
    exploratory similarity alternatives.
  rationale: AlphaEarth vectors lie on the 64-D unit hypersphere; cosine similarity
    is the native metric, while geodesic angular distance, L2, L1, and RBF kernels
    expose finer separation near high similarity or sparse axes.
- id: A2
  statement: Multi-year change between Year A and Year B is measured by cosine change
    distance (1 - dot(v_A, v_B)), and clicking a changed location computes either
    change-direction similarity cos(v_B - v_A, Δv_click) or change-magnitude similarity
    1 - |Δ(p) - Δ(click)|.
  rationale: Because AlphaEarth embeddings are linearly composable on the unit sphere,
    difference vectors Δv = v_B - v_A encode semantic land-cover transitions (e.g.
    forest clearcuts vs urban construction).
- id: A3
  statement: Estonia-wide overviews use 900 x 611 pixels in EPSG:3857 (~438 m ground
    resolution at 58.65°N) from built-in 256 x 256 unit-norm COG overviews; metric
    AOI area and reference coordinates use EPSG:3301 (L-EST97), and on-demand /api/hires
    reaches native 10 m at local zoom (>= 12.5).
  rationale: EPSG:3857 aligns MapLibre image overlays with zero latitude skew, nearest-neighbor
    resampling preserves quantized unit vectors, and EPSG:3301 provides metric accuracy
    for Estonia.
- id: A4
  statement: The canonical similarity transparency cutoff is 0.60 on year 2025 with
    Gulf of Finland as initial reference probe; departing from canonical controls
    labels the view exploratory with one-click reset.
  rationale: A 0.60 cutoff cleanly highlights matching land-cover classes over the
    reference basemap while letting analysts inspect full distributions.
- id: A5
  statement: A TESSERA cell is the unit-normalised mean of the unit-normalised TESSERA
    v1.1 10 m pixel vectors inside the same 320 m x 320 m UTM block whose overview
    value the AlphaEarth cell holds; the cube stores round(127 * u) in int8 with -128
    as nodata.
  rationale: AlphaEarth overview pixels are 32 x 32 block means, so averaging the
    same TESSERA pixels makes the two layers differ only by model; cosine-type measures
    need only the direction, which the int8 values fully give.
- id: A6
  statement: Vectors of the two models are never combined in one computation; the
    browser compares the models only through percentile ranks of scores (rank-matched
    cutoffs and the rank-agreement view), and TESSERA thresholds are the AlphaEarth
    ones translated by quantile.
  rationale: The 64-D AlphaEarth and 128-D TESSERA spaces are unrelated, so raw scores
    are not comparable.
warnings:
- id: DATA-001
  severity: medium
  layer: aef_embeddings_2025
  issue: overview_resolution_generalization
  statement: The Estonia-wide overview cubes (2018, 2021, 2025) use ~438 m ground
    resolution (built-in 256 x 256 COG overviews); zoom to >= 12.5 and use Fetch High-Res
    Viewport for native 10 m pixels.
  mitigation: Use the Map tab's On-Demand High-Res Viewport streaming (reaches native
    10 m at local scale) for parcel-level verification.
- id: DATA-002
  severity: low
  layer: aef_embeddings_2025
  issue: int8_quantization_tolerance
  statement: AlphaEarth COGs store 64-D embeddings as non-linearly quantized signed
    8-bit integers, introducing up to ±0.004 L2 norm tolerance relative to raw float32
    Earth Engine outputs.
  mitigation: Exact dequantization ((v / 127.5)^2) * sign(v) is applied prior to similarity
    and change calculations and validated per run against [0.98, 1.02].
- id: DATA-003
  severity: medium
  layer: tessera_embeddings_2025
  issue: no_overview_levels
  statement: 'The TESSERA store has no overview levels: the country-wide ~438 m TESSERA
    cube is built offline, and the browser can read native 10 m TESSERA pixels only
    for a capped window of about 4 x 4 km.'
  mitigation: Use Fetch TESSERA native 10 m in the Map tab at zoom >= 11.5 for local
    checks.
- id: DATA-004
  severity: low
  layer: tessera_embeddings_2025
  issue: partial_coverage_open_sea
  statement: TESSERA cells over open sea outside the store's coverage are nodata,
    so TESSERA heatmaps leave them blank.
  mitigation: Compare mode and the agreement view only rank cells that are valid in
    both models.
- id: DATA-005
  severity: medium
  layer: tessera_embeddings_2025
  issue: scores_not_comparable_across_models
  statement: AlphaEarth and TESSERA similarity values live in different embedding
    spaces and cannot be compared numerically.
  mitigation: 'Compare the two heatmaps by rank: rank-matched cutoffs and the percentile-rank
    agreement view.'
findings:
- id: multiyear-coverage-and-norm
  statement: Multi-year AlphaEarth Foundations Estonia cubes (2018, 2021, 2025) each
    cover 105,383.9 km² (EPSG:3301) across 35 UTM 34N/35N tiles at ~438 m ground resolution
    (900 × 611 px, 100.00% valid coverage). Dequantized 64-D vectors at all 64 curated
    land-cover prototypes have unit L2 norm 0.9959–1.0051.
  evidence:
  - estonia_aoi
  - landmark_samples_parquet
  limitations:
  - Country-wide cubes use ~438 m COG overviews; zoom to >= 12.5 and use Fetch High-Res
    Viewport for native 10 m pixels.
- id: cross-landcover-similarity
  statement: In 2025, Gulf of Finland sea matches Gulf of Riga at +0.9961 and Lake
    Peipsi at +0.9436 vs +0.2378 at Tallinn Center. Tallinn Center aligns with Tartu
    (+0.8897) and Narva (+0.8806), while Soomaa Kuresoo bog matches Endla bog at +0.9373.
  evidence:
  - landmark_similarity
  - landmark_samples_geojson
- id: temporal-change-2018-2025
  statement: Across the 64 Estonian reference prototypes between 2018 and 2025, cosine
    change distance (1 - dot(v_2018, v_2025)) ranges from 0.0064 to 0.1406, with highest
    shift observed at Kasari Floodplain Meadow (0.1406).
  evidence:
  - landmark_similarity
  - landmark_samples_parquet
- id: optimal-prototype-count-n
  statement: PCA of Estonia's 2025 64-D embeddings captures 90%/95%/99% of variance
    in 4/7/22 dimensions (effective rank 3.26). Spherical K-Means++ shows the macro
    elbow around K=16–32 (high top-1/top-2 margin), while n=64 lifts worst-1% tail
    coverage to 0.9403 before marginal gain drops below +0.00005/K. The 64 curated
    Estonian prototypes achieve mean nearest cosine 0.9758 (median 0.9824, P05 0.9269).
  evidence:
  - optimal_n_analysis
  - landmark_similarity
- id: tessera-cube-and-cell-definition
  statement: TESSERA v1.1 (2018, 2021, 2025) is stored on the same 900 × 611 EPSG:3857
    grid as AlphaEarth. One TESSERA cell is the unit-normalised mean of the unit-normalised
    10 m pixel vectors inside the same 320 m × 320 m block (32 × 32 pixels, same UTM
    zone) whose AlphaEarth overview value the AlphaEarth cell holds; that block was
    recovered for 549,900 of 549,900 cells by exact int8 equality (528,259 by the
    mosaic rule, 21,641 after a neighbour search). In 2025 82.52% of cells hold TESSERA
    data; the other 96,110 cells fall on empty store chunks, and 99.93% of them are
    sea-like in AlphaEarth (cosine ≥ 0.75 to its Gulf of Finland prototype), i.e.
    open sea outside the TESSERA coverage. The extraction read 630,675 inner chunks
    (62.2 GB in 215,605 range requests).
  evidence:
  - landmark_similarity_tessera
  - estonia_aoi
  limitations:
  - 'TESSERA has no overview levels: in the browser only a capped native 10 m window
    (about 4 x 4 km) can be read from the Zarr shards; mid zooms use the ~438 m cube.'
- id: tessera-landcover-similarity
  statement: In TESSERA 2025 space, with its own prototype bank of 64 landmarks, Gulf
    of Finland sea matches Gulf of Riga at +0.9760 and Lake Peipsi at +0.8898 vs +0.6146
    at Tallinn Center; Tallinn Center aligns with Tartu at +0.9245 and Soomaa Kuresoo
    bog with Endla bog at +0.9154. These cosines are TESSERA values and are not on
    the AlphaEarth scale. Between TESSERA 2018 and 2025 the cosine change distance
    at the 64 prototypes ranges from 0.0194 to 0.2430, highest at Järvamaa Grain Plain.
  evidence:
  - landmark_similarity_tessera
- id: cross-model-rank-agreement
  statement: 'The two models are compared only by rank. Over the 2,016 landmark pairs
    valid in both, the Spearman correlation of the AlphaEarth and TESSERA cosine matrices
    is +0.890. For the browser''s quick sample locations, the country-wide similarity
    rankings over the 82.52% of cells valid in both models give: Gulf of Finland ρ=+0.920,
    top-decile overlap 60.7%; Tallinn Center ρ=+0.779, top-decile overlap 41.6%; Soomaa
    Kuresoo Bog ρ=+0.850, top-decile overlap 55.5%; Alutaguse Boreal Forest ρ=+0.954,
    top-decile overlap 76.2%; Järvamaa Grain Plain ρ=+0.927, top-decile overlap 72.9%.'
  evidence:
  - landmark_similarity
  - landmark_similarity_tessera
  limitations:
  - Raw similarity values of the two models are not comparable; compare mode matches
    cutoffs and the agreement view by percentile rank only.
evidence:
  estonia_aoi:
    definition:
      path: data/derived/estonia-aoi.geojson
      format: GeoJSON (EPSG:4326)
      kind: geodata
      generated_by: build_estonia_aoi
    files:
    - path: data/derived/estonia-aoi.geojson
      sha256: sha256:ea2cca133fc8305c80fb8d63cf6f6f35f2bd217150269adf277d07807ddf52d2
  landmark_samples_parquet:
    definition:
      path: data/derived/landmark-samples.parquet
      format: GeoParquet (EPSG:4326)
      kind: geodata
      generated_by: sample_reference_landmarks
    files:
    - path: data/derived/landmark-samples.parquet
      sha256: sha256:d9bd5aa0f484f91bebf1320bfbe4484845b2ab4a412cb422137a9946d4639337
  landmark_similarity:
    definition:
      path: data/derived/landmark-similarity.csv
      format: CSV
      kind: table
      generated_by: compute_similarity_benchmarks
      table:
        key:
        - landmark_id
        columns:
        - name: landmark_id
          type: string
          label: Landmark ID
        - name: name
          type: string
          label: Location
        - name: land_cover_class
          type: string
          label: Land Cover
        - name: clc_hint
          type: string
          label: CORINE CLC Hint
        - name: lon
          type: number
          unit: deg
          label: Longitude
        - name: lat
          type: number
          unit: deg
          label: Latitude
        - name: x_3301
          type: number
          unit: m
          label: L-EST97 Easting
        - name: y_3301
          type: number
          unit: m
          label: L-EST97 Northing
        - name: l2_norm
          type: number
          unit: unitless
          label: Vector L2 Norm (2025)
        - name: sim_to_sea
          type: number
          unit: cosine
          label: Sim to Sea
        - name: sim_to_tallinn
          type: number
          unit: cosine
          label: Sim to Tallinn
        - name: sim_to_soomaa_bog
          type: number
          unit: cosine
          label: Sim to Soomaa Bog
        - name: change_2018_2025
          type: number
          unit: cosine_dist
          label: Change 2018–2025
      downloads:
      - csv
      - xlsx
    files:
    - path: data/derived/landmark-similarity.csv
      sha256: sha256:b2bac18b35a3d0cba4e1fdcec9a80acf11d407758307ab683ac10f7d9b01eb13
    - path: data/derived/landmark-similarity.xlsx
      sha256: sha256:163f6903daf68c5ccaee951d5f81364e954c0f031143e8c2a5487e6698927b4b
  landmark_samples_geojson:
    definition:
      path: data/derived/landmark-samples.geojson
      format: GeoJSON (EPSG:4326)
      kind: geodata
      generated_by: sample_reference_landmarks
    files:
    - path: data/derived/landmark-samples.geojson
      sha256: sha256:e911188fe692d89f50cbccd4c2756061a53c5e2e92f1eae8b40727e78322fe9d
  optimal_n_analysis:
    definition:
      path: data/derived/optimal-n-analysis.csv
      format: CSV
      kind: table
      generated_by: analyze_optimal_prototype_n
      table:
        key:
        - k_prototypes
        columns:
        - name: k_prototypes
          type: integer
          unit: count
          label: Prototypes (K)
        - name: mean_cos_sim
          type: number
          unit: cosine
          label: Mean Nearest Cos
        - name: median_cos_sim
          type: number
          unit: cosine
          label: Median Cos
        - name: p05_cos_sim
          type: number
          unit: cosine
          label: 5th Pct Cos
        - name: p01_cos_sim
          type: number
          unit: cosine
          label: 1st Pct (Worst Tail)
        - name: mean_margin
          type: number
          unit: cosine
          label: Top1-Top2 Margin
        - name: proto_redundancy
          type: number
          unit: cosine
          label: Prototype NN Cos
        - name: marginal_gain_per_k
          type: number
          unit: cosine/k
          label: Marginal Gain / K
      downloads:
      - csv
      - xlsx
    files:
    - path: data/derived/optimal-n-analysis.csv
      sha256: sha256:f739d39ef17eae3bd8964722252160f4da5031ad6cf03ec2b76be690177e9f27
    - path: data/derived/optimal-n-analysis.xlsx
      sha256: sha256:86d9f5aa6e482238f3bb702ee7d088fa2e99644deabe141ac29d6079dcaaab5b
  landmark_similarity_tessera:
    definition:
      path: data/derived/landmark-similarity-tessera.csv
      format: CSV
      kind: table
      generated_by: build_tessera_views
      table:
        key:
        - landmark_id
        columns:
        - name: landmark_id
          type: string
          label: Landmark ID
        - name: name
          type: string
          label: Location
        - name: land_cover_class
          type: string
          label: Land Cover
        - name: clc_hint
          type: string
          label: CORINE CLC Hint
        - name: lon
          type: number
          unit: deg
          label: Longitude
        - name: lat
          type: number
          unit: deg
          label: Latitude
        - name: tessera_valid
          type: boolean
          label: TESSERA data at cell
        - name: sim_to_sea
          type: number
          unit: cosine
          label: TESSERA Sim to Sea
        - name: sim_to_tallinn
          type: number
          unit: cosine
          label: TESSERA Sim to Tallinn
        - name: sim_to_soomaa_bog
          type: number
          unit: cosine
          label: TESSERA Sim to Soomaa Bog
        - name: change_2018_2025
          type: number
          unit: cosine_dist
          label: TESSERA Change 2018–2025
      downloads:
      - csv
    files:
    - path: data/derived/landmark-similarity-tessera.csv
      sha256: sha256:7449894c44efc22653bd86a9e86662401670b6560d447b9eab137e8c58078f95
---
# Findings

Build an interactive OpenMapStack browser for Google Satellite Embedding V1 Annual (GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL) over Estonia supporting click-to-similarity heatmaps across multiple similarity metrics, multi-year change detection and change-vector similarity (2018/2021/2025), semantic land-cover hints (prototypes + OSM/CORINE), and on-demand high-res up to native 10 m streaming over a reference basemap. Adds TESSERA v1.1 embeddings as a second, never-mixed model on the same grid: a model selector drives every operation and a compare mode shows both models' similarity heatmaps side by side.

Scope: Estonia PoC bounding box (21.50°E–28.30°E, 57.45°N–59.85°N) across 2018, 2021, and 2025 with n=64 curated land-cover prototypes and optimal-n coverage sweep; TESSERA v1.1 2018, 2021, 2025 on the same grid as a second, never-mixed embedding model. Run: `run-20261215-212145`. Validation: **passed**.

## multiyear-coverage-and-norm

Multi-year AlphaEarth Foundations Estonia cubes (2018, 2021, 2025) each cover 105,383.9 km² (EPSG:3301) across 35 UTM 34N/35N tiles at ~438 m ground resolution (900 × 611 px, 100.00% valid coverage). Dequantized 64-D vectors at all 64 curated land-cover prototypes have unit L2 norm 0.9959–1.0051.

Evidence:

- [estonia_aoi](data/derived/estonia-aoi.geojson)
- [landmark_samples_parquet](data/derived/landmark-samples.parquet)

Limitation: Country-wide cubes use ~438 m COG overviews; zoom to >= 12.5 and use Fetch High-Res Viewport for native 10 m pixels.

## cross-landcover-similarity

In 2025, Gulf of Finland sea matches Gulf of Riga at +0.9961 and Lake Peipsi at +0.9436 vs +0.2378 at Tallinn Center. Tallinn Center aligns with Tartu (+0.8897) and Narva (+0.8806), while Soomaa Kuresoo bog matches Endla bog at +0.9373.

Evidence:

- [landmark_similarity](data/derived/landmark-similarity.csv)
- [landmark_similarity (xlsx)](data/derived/landmark-similarity.xlsx)
- [landmark_samples_geojson](data/derived/landmark-samples.geojson)

## temporal-change-2018-2025

Across the 64 Estonian reference prototypes between 2018 and 2025, cosine change distance (1 - dot(v_2018, v_2025)) ranges from 0.0064 to 0.1406, with highest shift observed at Kasari Floodplain Meadow (0.1406).

Evidence:

- [landmark_similarity](data/derived/landmark-similarity.csv)
- [landmark_similarity (xlsx)](data/derived/landmark-similarity.xlsx)
- [landmark_samples_parquet](data/derived/landmark-samples.parquet)

## optimal-prototype-count-n

PCA of Estonia's 2025 64-D embeddings captures 90%/95%/99% of variance in 4/7/22 dimensions (effective rank 3.26). Spherical K-Means++ shows the macro elbow around K=16–32 (high top-1/top-2 margin), while n=64 lifts worst-1% tail coverage to 0.9403 before marginal gain drops below +0.00005/K. The 64 curated Estonian prototypes achieve mean nearest cosine 0.9758 (median 0.9824, P05 0.9269).

Evidence:

- [optimal_n_analysis](data/derived/optimal-n-analysis.csv)
- [optimal_n_analysis (xlsx)](data/derived/optimal-n-analysis.xlsx)
- [landmark_similarity](data/derived/landmark-similarity.csv)
- [landmark_similarity (xlsx)](data/derived/landmark-similarity.xlsx)

## tessera-cube-and-cell-definition

TESSERA v1.1 (2018, 2021, 2025) is stored on the same 900 × 611 EPSG:3857 grid as AlphaEarth. One TESSERA cell is the unit-normalised mean of the unit-normalised 10 m pixel vectors inside the same 320 m × 320 m block (32 × 32 pixels, same UTM zone) whose AlphaEarth overview value the AlphaEarth cell holds; that block was recovered for 549,900 of 549,900 cells by exact int8 equality (528,259 by the mosaic rule, 21,641 after a neighbour search). In 2025 82.52% of cells hold TESSERA data; the other 96,110 cells fall on empty store chunks, and 99.93% of them are sea-like in AlphaEarth (cosine ≥ 0.75 to its Gulf of Finland prototype), i.e. open sea outside the TESSERA coverage. The extraction read 630,675 inner chunks (62.2 GB in 215,605 range requests).

Evidence:

- [landmark_similarity_tessera](data/derived/landmark-similarity-tessera.csv)
- [estonia_aoi](data/derived/estonia-aoi.geojson)

Limitation: TESSERA has no overview levels: in the browser only a capped native 10 m window (about 4 x 4 km) can be read from the Zarr shards; mid zooms use the ~438 m cube.

## tessera-landcover-similarity

In TESSERA 2025 space, with its own prototype bank of 64 landmarks, Gulf of Finland sea matches Gulf of Riga at +0.9760 and Lake Peipsi at +0.8898 vs +0.6146 at Tallinn Center; Tallinn Center aligns with Tartu at +0.9245 and Soomaa Kuresoo bog with Endla bog at +0.9154. These cosines are TESSERA values and are not on the AlphaEarth scale. Between TESSERA 2018 and 2025 the cosine change distance at the 64 prototypes ranges from 0.0194 to 0.2430, highest at Järvamaa Grain Plain.

Evidence:

- [landmark_similarity_tessera](data/derived/landmark-similarity-tessera.csv)

## cross-model-rank-agreement

The two models are compared only by rank. Over the 2,016 landmark pairs valid in both, the Spearman correlation of the AlphaEarth and TESSERA cosine matrices is +0.890. For the browser's quick sample locations, the country-wide similarity rankings over the 82.52% of cells valid in both models give: Gulf of Finland ρ=+0.920, top-decile overlap 60.7%; Tallinn Center ρ=+0.779, top-decile overlap 41.6%; Soomaa Kuresoo Bog ρ=+0.850, top-decile overlap 55.5%; Alutaguse Boreal Forest ρ=+0.954, top-decile overlap 76.2%; Järvamaa Grain Plain ρ=+0.927, top-decile overlap 72.9%.

Evidence:

- [landmark_similarity](data/derived/landmark-similarity.csv)
- [landmark_similarity (xlsx)](data/derived/landmark-similarity.xlsx)
- [landmark_similarity_tessera](data/derived/landmark-similarity-tessera.csv)

Limitation: Raw similarity values of the two models are not comparable; compare mode matches cutoffs and the agreement view by percentile rank only.

## Assumptions and limitations

- Single-year similarity compares dequantized 64-D unit-length AlphaEarth vectors via ((v / 127.5)^2) * sign(v), with cosine similarity (dot product) as canonical default and Angular, Euclidean L2, Manhattan L1, and Gaussian RBF as exploratory similarity alternatives. AlphaEarth vectors lie on the 64-D unit hypersphere; cosine similarity is the native metric, while geodesic angular distance, L2, L1, and RBF kernels expose finer separation near high similarity or sparse axes.
- Multi-year change between Year A and Year B is measured by cosine change distance (1 - dot(v_A, v_B)), and clicking a changed location computes either change-direction similarity cos(v_B - v_A, Δv_click) or change-magnitude similarity 1 - |Δ(p) - Δ(click)|. Because AlphaEarth embeddings are linearly composable on the unit sphere, difference vectors Δv = v_B - v_A encode semantic land-cover transitions (e.g. forest clearcuts vs urban construction).
- Estonia-wide overviews use 900 x 611 pixels in EPSG:3857 (~438 m ground resolution at 58.65°N) from built-in 256 x 256 unit-norm COG overviews; metric AOI area and reference coordinates use EPSG:3301 (L-EST97), and on-demand /api/hires reaches native 10 m at local zoom (>= 12.5). EPSG:3857 aligns MapLibre image overlays with zero latitude skew, nearest-neighbor resampling preserves quantized unit vectors, and EPSG:3301 provides metric accuracy for Estonia.
- The canonical similarity transparency cutoff is 0.60 on year 2025 with Gulf of Finland as initial reference probe; departing from canonical controls labels the view exploratory with one-click reset. A 0.60 cutoff cleanly highlights matching land-cover classes over the reference basemap while letting analysts inspect full distributions.
- A TESSERA cell is the unit-normalised mean of the unit-normalised TESSERA v1.1 10 m pixel vectors inside the same 320 m x 320 m UTM block whose overview value the AlphaEarth cell holds; the cube stores round(127 * u) in int8 with -128 as nodata. AlphaEarth overview pixels are 32 x 32 block means, so averaging the same TESSERA pixels makes the two layers differ only by model; cosine-type measures need only the direction, which the int8 values fully give.
- Vectors of the two models are never combined in one computation; the browser compares the models only through percentile ranks of scores (rank-matched cutoffs and the rank-agreement view), and TESSERA thresholds are the AlphaEarth ones translated by quantile. The 64-D AlphaEarth and 128-D TESSERA spaces are unrelated, so raw scores are not comparable.
- The Estonia-wide overview cubes (2018, 2021, 2025) use ~438 m ground resolution (built-in 256 x 256 COG overviews); zoom to >= 12.5 and use Fetch High-Res Viewport for native 10 m pixels.
- AlphaEarth COGs store 64-D embeddings as non-linearly quantized signed 8-bit integers, introducing up to ±0.004 L2 norm tolerance relative to raw float32 Earth Engine outputs.
- The TESSERA store has no overview levels: the country-wide ~438 m TESSERA cube is built offline, and the browser can read native 10 m TESSERA pixels only for a capped window of about 4 x 4 km.
- TESSERA cells over open sea outside the store's coverage are nodata, so TESSERA heatmaps leave them blank.
- AlphaEarth and TESSERA similarity values live in different embedding spaces and cannot be compared numerically.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
