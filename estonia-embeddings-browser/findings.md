---
schema: openmapstack-findings/v1
project_id: estonia-satellite-embeddings-browser
question: Build an interactive OpenMapStack browser for Google Satellite Embedding
  V1 Annual (GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL) over Estonia supporting click-to-similarity
  heatmaps across multiple similarity metrics, multi-year change detection and change-vector
  similarity (2018/2021/2025), semantic land-cover hints (prototypes + OSM/CORINE),
  and on-demand high-res up to native 10 m streaming over a reference basemap.
run_id: run-20261208-201225
scope: Estonia PoC bounding box (21.50°E–28.30°E, 57.45°N–59.85°N) across 2018, 2021,
  and 2025 with n=64 curated land-cover prototypes and optimal-n coverage sweep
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
validation_report: validation/latest-report.json
context_sha256: sha256:914377b21f28b593d05bf5802169bc887bd472ab8b91a8c63bb0ef0f9c304d27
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
---
# Findings

Build an interactive OpenMapStack browser for Google Satellite Embedding V1 Annual (GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL) over Estonia supporting click-to-similarity heatmaps across multiple similarity metrics, multi-year change detection and change-vector similarity (2018/2021/2025), semantic land-cover hints (prototypes + OSM/CORINE), and on-demand high-res up to native 10 m streaming over a reference basemap.

Scope: Estonia PoC bounding box (21.50°E–28.30°E, 57.45°N–59.85°N) across 2018, 2021, and 2025 with n=64 curated land-cover prototypes and optimal-n coverage sweep. Run: `run-20261208-201225`. Validation: **passed**.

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

## Assumptions and limitations

- Single-year similarity compares dequantized 64-D unit-length AlphaEarth vectors via ((v / 127.5)^2) * sign(v), with cosine similarity (dot product) as canonical default and Angular, Euclidean L2, Manhattan L1, and Gaussian RBF as exploratory similarity alternatives. AlphaEarth vectors lie on the 64-D unit hypersphere; cosine similarity is the native metric, while geodesic angular distance, L2, L1, and RBF kernels expose finer separation near high similarity or sparse axes.
- Multi-year change between Year A and Year B is measured by cosine change distance (1 - dot(v_A, v_B)), and clicking a changed location computes either change-direction similarity cos(v_B - v_A, Δv_click) or change-magnitude similarity 1 - |Δ(p) - Δ(click)|. Because AlphaEarth embeddings are linearly composable on the unit sphere, difference vectors Δv = v_B - v_A encode semantic land-cover transitions (e.g. forest clearcuts vs urban construction).
- Estonia-wide overviews use 900 x 611 pixels in EPSG:3857 (~438 m ground resolution at 58.65°N) from built-in 256 x 256 unit-norm COG overviews; metric AOI area and reference coordinates use EPSG:3301 (L-EST97), and on-demand /api/hires reaches native 10 m at local zoom (>= 12.5). EPSG:3857 aligns MapLibre image overlays with zero latitude skew, nearest-neighbor resampling preserves quantized unit vectors, and EPSG:3301 provides metric accuracy for Estonia.
- The canonical similarity transparency cutoff is 0.60 on year 2025 with Gulf of Finland as initial reference probe; departing from canonical controls labels the view exploratory with one-click reset. A 0.60 cutoff cleanly highlights matching land-cover classes over the reference basemap while letting analysts inspect full distributions.
- The Estonia-wide overview cubes (2018, 2021, 2025) use ~438 m ground resolution (built-in 256 x 256 COG overviews); zoom to >= 12.5 and use Fetch High-Res Viewport for native 10 m pixels.
- AlphaEarth COGs store 64-D embeddings as non-linearly quantized signed 8-bit integers, introducing up to ±0.004 L2 norm tolerance relative to raw float32 Earth Engine outputs.

[Project, sources and definitions](project.yaml)
 · [Validation report](validation/latest-report.json)
