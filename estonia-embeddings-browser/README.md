# Estonia Satellite Embeddings Browser — OpenMapStack Project (`openmapstack-project/v1`)

A deterministic, reproducible **OpenMapStack (`0.6.0`)** geospatial project and interactive MapLibre web viewer for two satellite embedding models over **Estonia** on one grid:

- **Google Satellite Embedding V1 Annual** (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`, AlphaEarth Foundations, 64-D, years **2018**, **2021**, **2025**);
- **TESSERA v1.1** (128-D, Feng et al. 2025, years **2018**, **2021**, **2025**; see [TESSERA v1.1](#tessera-v11-second-model-same-cells)).

Click anywhere on the map to decode the embedding vector of the selected model against **64 curated Estonian land-cover prototypes** (each model has its own prototype bank) plus live OpenStreetMap / CORINE hints, and compute instant country-wide heatmaps overlaid beneath vector labels on a **goplex.ee Protomaps** basemap. Zoomed in, the browser streams **native 10 m** pixels of either model directly from Source Cooperative.

---

## TESSERA v1.1: second model, same cells

- **Model selector.** *AlphaEarth · 64-D* / *TESSERA · 128-D* drives every operation below, the prototype decoding, the PCA overlay, the legend and the info text. TESSERA loads lazily, only when it is selected or compared.
- **Compare mode.** One click computes the single-year similarity in **both** models and shows the two heatmaps side by side in synchronised maps (stacked on phones). The second pane uses a **rank-matched cutoff**: among the cells valid in both models it shows the same share of cells as the first pane. The optional **agreement view** shows the percentile rank in the selected model minus the percentile rank in the other model (each model's own scores, ranked over the cells valid in both). It is rank-based on purpose. Hovering shows both scores with their ranks.
- **Never mixed.** The 64-D AlphaEarth and 128-D TESSERA spaces are unrelated, so a vector of one model is never combined with a vector of the other (the code checks dimensions and refuses). Each heatmap is computed in its own space; the models meet only through percentile ranks of scores. TESSERA's own thresholds (for example the RBF σ, the land/sea cut of the typicality mode, the analog floor and the default cutoffs) are the AlphaEarth values translated by quantile (`ui_params` in `data/derived/estonia_tessera_2025.json`).
- **What one TESSERA cell is.** The AlphaEarth cube holds, for every EPSG:3857 cell, one pixel of a COG overview, and each overview pixel is the mean of a 32 × 32 block of native 10 m pixels (320 m × 320 m). `scripts/fetch_tessera.py` finds that exact block for every cell (same tile, same UTM zone), then averages the 32 × 32 TESSERA pixels of the same block: each pixel vector is unit-normalised (an all-zero int8 vector is nodata), the mean is unit-normalised again, and the cell stores `round(127 · u)` as int8 (`-128` = nodata). The two layers therefore differ only by model.
- **Native 10 m TESSERA.** TESSERA has no overview levels, so mid zooms stay on the ~438 m cube. At zoom ≥ 11.5 the Map tab reads a capped native window of 13 × 13 inner chunks (416 × 416 pixels, 4.16 km) around the map centre straight from the Zarr shards (`HEAD` + HTTP `Range`, consecutive Morton-ordered chunks merged), decoded in the browser by `web/vendor/fzstd.js` and `web/vendor/blosc1-decode.js`. The status line shows the exact size and progress; with the mean inner-chunk size of the 2025 extraction (98.6 KB) a full window is about 16.7 MB.

### TESSERA cubes in this build

Values from `data/source/tessera_estonia_{year}_extract.json` and `validation/latest-report.json`:

| Year | Cube (`.bin.gz`) | Cells with data | Inner chunks read | Download | Range requests | Download time |
|---|---|---|---|---|---|---|
| 2018 | 31,296,650 bytes | 453,790 of 549,900 (82.52%) | 630,672 | 63.60 GB | 215,607 | 72.3 min |
| 2021 | 30,487,710 bytes | 453,838 of 549,900 (82.53%) | 630,770 | 62.80 GB | 215,630 | 71.1 min |
| 2025 | 29,978,049 bytes | 453,790 of 549,900 (82.52%) | 630,675 | 62.16 GB | 215,605 | 73.4 min |

Cells without data fall on empty chunks of the store; in 2025, 99.93% of them are sea-like in AlphaEarth (see `findings.md`). Cross-model agreement (Spearman ρ of the landmark cosine matrices and of the country-wide rankings for the quick sample locations) is reported in `findings.md` under `cross-model-rank-agreement`.

---

## Interactive Operations (8 Modes)

Every operation runs on the model chosen in the selector (AlphaEarth or TESSERA) and only on that model's vectors. The description below uses the AlphaEarth parameters; TESSERA uses its own rank-matched values (for example its RBF σ, shown in the measure list) and the Manhattan normaliser `2·√D` (16 for 64-D, 22.6 for 128-D). Multi-year change and the trajectory need the model's 2018/2021/2025 cubes.

1. **Single-Year Similarity (2018 / 2021 / 2025)** — Five similarity measures (Cosine as a fast dot product, Angular `1 - θ/π`, L2-based `1 - L2/2`, Manhattan L1, Gaussian RBF `σ=0.35`; see [Reading a score](#reading-a-score)) plus **Few-Shot Multi-Reference Mode** (or `Shift+Click`) supporting Spherical Centroid, Nearest Exemplar (`max`), and Strict Consensus (`min`) with leave-one-out coherence & outlier exclusion.
2. **Multi-Year Diff & Change Similarity (`A → B`)** — Total change magnitude (`1 - dot(v_A, v_B)`), click-on-diff **Same Change Type** (`cos(Δv)`), and **Same Change Amount**.
3. **Vector Arithmetic (`+ Pos / − Neg`)** — Interactive few-shot vector algebra (e.g., *Lake − Sea*, *Bog − Forest*, *Cities − Forest*) with adjustable negative weight `α`.
4. **Rarity & Boundary Anomaly Map** — Global rarity (`1 - dot(v, μ_Estonia)`) and 4-neighbor local edge/boundary contrast.
5. **Unsupervised Spherical K-Means++ Clustering** — Live client-side clustering (`K = 3..16`) auto-labeled against the `n = 64` Estonian prototype bank.
6. **3-Year Trajectory (`2018 → 2021 → 2025`)** — Abrupt jump (`|Δ21–25 − Δ18–21|`), sustained directional drift, and cumulative activity.
7. **Distant Analog Finder** — Excludes a configurable local radius (`5–120 km`) and ranks the top distant look-alike regions across Estonia.
8. **Global Mean / Land Mean / Density Mode Typicality** — Similarity heatmaps to the Land-Only Mean, Land-Only Mode, Global Mean, and Global Mode with one-click flight to the closest real pixel (medoid).

---

## Reading a score

**The map score is a fast approximation.** The query vector (one cell, or the mean of 3×3 cells) is scaled to length 1; the cells are used as stored. "Cosine" on the map is their dot product, limited to `[-1, 1]`, and the L2-based measure is the similarity `1 - L2/2` with `L2 = sqrt(2 - 2·dot)`. Both assume cells of length exactly 1. The stored lengths are only close to 1 (2025: 0.991–1.009 for AlphaEarth, 0.990–1.012 for TESSERA), so the fast score can differ from the exact cosine by about 0.01. In both models the vectors had length 1 before they were stored as 8-bit integers: the differences are rounding, not signal intensity.

**Clicked point.** For single-year similarity with one query point, the panel shows the model, year, cell size, normalization, the map score next to the exact cosine, and a percentile for the hovered cell and for the cutoff.

- *Population:* all cells of the selected model and year that have data, over the whole map extent (AlphaEarth 2025: 549,900 of 549,900; TESSERA 2025: 453,790). The score histogram is a preview that counts every second cell.
- *Ties:* equal scores share the lower rank; percentile = rank / (cells − 1). Many scores can tie at the limit 1.0, for example at sea, and then even the best cells are below 100.
- Compare mode is different: its ranks use only the cells valid in **both** models, so the single-model percentile is not shown there.

**Advanced: Does the Metric Matter?** This panel ranks the same cells by cosine distance, L2 distance and negative inner product (all ascending) and counts the cells shared by each pair of top-100 lists. The query's own cell is not a candidate; equal distances go to the lower cell index. It also shows the vector lengths and the cosine of 20,000 random cell pairs (seed 42) as a background level.

- *Unit vectors:* query and cells are scaled to length 1, and the three rankings must agree.
- *Raw vectors:* the decoded values as stored, with the query not scaled. In 2025 cosine and L2 share 97–100 of the top 100 for the sample locations we checked. The inner product can differ much more (2 of 100 for the Gulf of Finland in AlphaEarth, 99 of 100 for Tallinn): among nearly identical cells, small rounding differences in length decide its order. The fast map score orders cells in the same way as the inner product, so do not read meaning into the order of near-equal top scores.

The functions are in `web/metrics.js`, which has no dependencies and also loads in Node. Run its tests, which include both real 2025 cubes, with:

```bash
node --test tests/metrics.test.cjs
```

---

## Server Architecture & Data Prep Pipeline

The project cleanly separates **offline deterministic data preparation** (run once or via `openmapstack run`) from **lightweight runtime serving** (`server.py` + client-side browser compute).

### 1. Data Preparation & OpenMapStack Build Pipeline

```mermaid
flowchart LR
    subgraph EXT_IN["External Authoritative Sources (Fetch Once)"]
        SC["Source Cooperative\naef_index.parquet\n(UTM tile catalog)"]
        GCS["Google Cloud Storage\nalphaearth_foundations\n(35 COGs/year, 8192x8192x64 int8)"]
        CUR["Curated Reference\n64 Estonian Land-Cover\nPrototypes + CORINE CLC"]
        TZ["Source Cooperative\nTESSERA v1.1 Zarr\n(utm34/utm35, 128-D int8)"]
    end

    subgraph TFETCH["Stage 1b: TESSERA (scripts/fetch_tessera.py)"]
        TPLAN["Recover each cell's AlphaEarth\n320 m block; plan inner chunks\n(Morton ranges, <= 16 requests)"]
        TMEAN["Block mean of unit pixel vectors\n-> int8 round(127 u) cube"]
    end

    subgraph FETCH["Stage 1: Source Acquisition (scripts/fetch_sources.py)"]
        DQ["DuckDB HTTP Range Query\nFilter Estonia BBOX x Years 2018/2021/2025"]
        WARP["10-Thread GDAL /vsicurl/\nRead 256x256 COG Overviews\nNearest-Neighbor Warp -> EPSG:3857"]
    end

    subgraph SRC["Immutable Pinned Sources (data/source/, SHA-256 in project.yaml)"]
        PARQ["aef_estonia_{2018,2021,2025}_tiles.parquet"]
        TIF["aef_estonia_{2018,2021,2025}_overview.tif\n(900x611x64 int8 ZSTD GeoTIFF)"]
        LM["estonia_reference_landmarks.geojson\n(n=64, EPSG:4326)"]
    end

    subgraph PIPE["Stage 2: Deterministic Pipeline (pipeline.py / openmapstack run)"]
        CUBE["Export Raw Binary Cubes\n& 3-Channel PCA RGB Preview"]
        BENCH["Sample n=64 Prototypes\nCosine Matrix, 2018->2025 Diff,\nL-EST97 (EPSG:3301) Metrics"]
        OPTN["Optimal-n Analysis\n64-D PCA + Spherical K-Means++\nSweep (K=4..128)"]
        VAL["15+ Domain & Schema Checks\nvalidation/latest-report.json"]
        FIND["Generate findings.md\n& Parse via read_findings()"]
        RENDER["Render dashboard.html\n(4 Tabs + Bootstrap JSON + Evidence)"]
    end

    subgraph OUT["Derived & Delivery Artifacts"]
        BIN["data/derived/estonia_aef_{yr}.bin + .json\n(~34 MB raw int8 cube/year)"]
        TBL["data/derived/*.parquet, *.geojson,\n*.csv, *.xlsx, *_pca.png"]
        DEL["dashboard.html + findings.md\ndelivery/dashboard-evidence.json\nruns/run-*.json"]
    end

    SC --> DQ --> PARQ
    GCS --> WARP --> TIF
    CUR --> LM
    TZ --> TPLAN --> TMEAN
    PARQ --> TPLAN
    TIF --> TPLAN
    TMEAN --> TCUBE["data/derived/estonia_tessera_{yr}.bin.gz\n+ data/source/tessera_estonia_{yr}_extract.json"]
    TCUBE --> TVIEW["Stage 2b: TESSERA bank, PCA,\nrank-matched params,\ncross-model rank agreement"]
    TVIEW --> TBL
    TVIEW --> VAL

    PARQ --> CUBE
    TIF --> CUBE
    TIF --> BENCH
    TIF --> OPTN
    LM --> BENCH
    LM --> OPTN

    CUBE --> BIN
    CUBE --> TBL
    BENCH --> TBL
    OPTN --> TBL
    BENCH --> VAL
    OPTN --> VAL
    VAL --> FIND --> RENDER --> DEL
```

### 2. Runtime Services — Pure Static GitHub Pages Mode (Zero Backend!)

All runtime features now run **100% inside the browser** over static files and CORS-enabled HTTP `Range` requests — compatible with **GitHub Pages** or any plain static file server (`python3 -m http.server`, Nginx, Cloudflare Pages, S3).

- **Lazy year cubes (`data/derived/estonia_aef_{yr}.bin.gz`, ~19.97 MB each):** Band-major (`CHW`) gzip-compressed `int8` cubes decompressed natively in-browser via `DecompressionStream("gzip")`. Only `2025` loads on startup; `2021` and `2018` load lazily when needed.
- **Lazy TESSERA cubes (`data/derived/estonia_tessera_{yr}.bin.gz` + `.json`):** the same layout with 128 bands of requantised unit vectors; nothing TESSERA is fetched until the model is selected or compared. The sidecar JSON carries the store identity, the TESSERA prototype bank and the rank-matched parameters. Both 2025 cubes stay `int8` in memory (pixel-major `HWC`, no `Float32` copies of whole cubes).
- **Native 10 m TESSERA (`web/tessera-native.js` + `web/vendor/fzstd.js` + `web/vendor/blosc1-decode.js`):** lazily loaded on the first native fetch; reads `https://data.source.coop/tessera/tessera/zarr/v1.1-dclimate/{utm34,utm35}/embeddings/c/{t}/0/{y}/{x}` shard indexes and inner chunks by HTTP `Range` (`Access-Control-Allow-Origin: *`).
- **On-demand High-Res up to Native 10 m (`geotiff.js` + `fzstd` in `web/vendor/`):** Lazily loads `web/vendor/fzstd.js` (8 KB) and `web/vendor/geotiff.js` (538 KB) only when clicking **Fetch High-Res Viewport**, then reads the exact intersecting UTM 34N/35N window directly from **Source Cooperative** (`https://data.source.coop/tge-labs/aef/v1/annual/...`, `Access-Control-Allow-Origin: *`, `Accept-Ranges: bytes`) via HTTP `Range` requests.
- **Verbal OSM / CORINE decoding:** Instant decoding via the embedded `n=64` prototype bank + MapLibre rendered Protomaps tags, asynchronously enriched directly from the browser via Nominatim (`CORS: *`) and Overpass (cached per coordinate).

```mermaid
flowchart TB
    subgraph BROWSER["Client Browser (MapLibre GL JS + web/app.js)"]
        UI["4-Tab Dashboard UI\n(Analysis / Map / Findings / Provenance)"]
        ENG["In-Browser 64-D Compute Engine\n(DecompressionStream gzip + 8 Operations\nover 900x611x64 int8 Cubes)"]
        COG["Lazy Browser COG Reader\n(web/vendor/geotiff.js + fzstd.js\n+ UTM 34N/35N Projection)"]
        MAP["MapLibre GL Canvas\n(Heatmap/PCA Image Overlay\n+ 64 Prototype Markers)"]
    end

    subgraph STATIC["Static Host (GitHub Pages / python3 -m http.server)"]
        FILES["dashboard.html (or index.html), web/*,\nweb/vendor/*, findings.md,\ndata/derived/estonia_aef_{yr}.bin.gz + .json"]
    end

    subgraph EXT_RT["CORS-Enabled External Services (Direct from Browser)"]
        BASEMAP["goplex.ee Protomaps\nVector Basemap Tiles (Dark/Light)"]
        SCOOP["Source Cooperative\ndata.source.coop/tge-labs/aef\n(10 m ZSTD COGs, CORS *, HTTP Range)"]
        NOM["OpenStreetMap Nominatim\nReverse Geocode (CORS *)"]
        OVP["Overpass API\n(overpass-api.de -> kumi.systems)\n120 m Radius Landuse/CLC Query"]
    end

    UI <--> ENG <--> MAP
    UI <--> COG
    MAP -. "Vector Tiles" .-> BASEMAP
    UI -- "1. Static Assets & Lazy ~20 MB .bin.gz" --> FILES
    COG -- "2. Zoom >= 9.5 Windowed HTTP Range Reads\n(Native 10 m at Zoom >= 12.5)" --> SCOOP
    UI -- "3. Cached Async Verbal Hint" --> NOM
    UI -. "Optional CLC Tags" .-> OVP
```

*(The earlier server-backed `server.py` with `/api/hires` and `/api/describe` remains in the repository for reference / local GCS proxy testing, tagged as `estonia-embeddings-server-v1`.)*

---

## Project Architecture & Layout

This project follows the [`openmapstack-project/v1`](https://jaakla.github.io/openmapstack-skills/) contract (`openmapstack 0.6.0`), `openmapstack-views/0.1`, `openmapstack-delivery/v1`, and `openmapstack-findings/v1`:

```text
estonia-embeddings-browser/
├── project.yaml                     # Canonical OpenMapStack v1 manifest (sources, steps, outputs, controls, validation, runs)
├── pipeline.py                      # Deterministic canonical execution pipeline (single source of truth)
├── oms_helpers.py                   # OpenMapStack 0.6.0 helper facade (delivery evidence, credits, findings, read_findings)
├── server.py                        # Local/Tailscale HTTP server (dashboard.html, /api/hires up to native 10 m, /api/describe)
├── scripts/
│   ├── fetch_sources.py             # Reproducible multi-year source fetcher (Source Coop Parquet + 35 GCS COGs/year)
│   └── fetch_tessera.py             # TESSERA v1.1 extractor (Zarr range reads -> one cube per year + pinned record)
├── web/
│   ├── dashboard-template.html      # Accessible 4-tab dashboard template (Analysis / Map / Findings / Provenance)
│   ├── metrics.js                   # Exact metrics, percentiles, top-k overlap and diagnostics (browser + Node)
│   ├── app.js                       # Client-side similarity engine for both models (8 ops + Few-Shot + compare mode)
│   ├── tessera-native.js            # Lazy native 10 m TESSERA window reader (shard index + Morton-merged ranges)
│   ├── style.css                    # Light/dark theme styles (openmapstack-views/0.1 tokens)
│   └── vendor/                      # Lazy-loaded decoders (geotiff.js, fzstd.js, blosc1-decode.js; MIT, see LICENSE.txt)
├── tests/
│   └── metrics.test.cjs             # Node tests for web/metrics.js (fixtures + both 2025 cubes)
├── data/
│   ├── source/                      # Immutable pinned source snapshots (SHA-256 verified)
│   │   ├── aef_estonia_{2018,2021,2025}_tiles.parquet
│   │   ├── aef_estonia_{2018,2021,2025}_overview.tif
│   │   ├── tessera_estonia_{year}_extract.json   # pinned TESSERA extraction record (store identity, ETags, cube SHA-256)
│   │   └── estonia_reference_landmarks.geojson   # n=64 verified Estonian land-cover prototypes + CORINE CLC hints
│   └── derived/                     # Pipeline-generated analytical & view outputs
│       ├── estonia-aoi.geojson
│       ├── landmark-samples.parquet
│       ├── landmark-samples.geojson
│       ├── landmark-similarity.csv / .xlsx
│       ├── optimal-n-analysis.csv / .xlsx        # PCA dimensionality + Spherical K-Means++ K=4..128 sweep
│       ├── estonia_aef_{2018,2021,2025}.bin.gz / .json  # ~20 MB gzipped CHW cubes (lazy-loaded per year)
│       ├── estonia_aef_2025_pca.png
│       ├── estonia_tessera_{year}.bin.gz / .json  # TESSERA cube (the only committed copy) + sidecar
│       ├── estonia_tessera_2025_pca.png
│       └── landmark-similarity-tessera.csv       # the 64 prototypes in TESSERA space
├── delivery/
│   └── dashboard-evidence.json      # Input-bound openmapstack-delivery-evidence/v1 receipt
├── validation/
│   └── latest-report.json           # Machine-readable validation report (15 required + domain checks)
├── runs/
│   └── run-<YYYYMMDD>-<HHMMSS>.json # Timestamped run provenance + SHA-256 file-set inventories
├── dashboard.html                   # Canonical rendered interactive web view (with Findings ARIA tab)
└── findings.md                      # Evidence-bound openmapstack-findings/v1 Markdown report
```

---

## Data Sources & Methodology

| Source Key | Dataset | Provider | Access & Pin | License |
|---|---|---|---|---|
| `aef_tile_index_{2018,2021,2025}` | AlphaEarth Foundations V1 Annual GeoParquet Index (35 Estonia tiles/year) | Source Cooperative / Taylor Geospatial | `data/source/aef_estonia_{year}_tiles.parquet` (`local_snapshot`, SHA-256 pinned) | CC-BY 4.0 |
| `aef_embeddings_{2018,2021,2025}` | `GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL` (64 bands `A00`–`A63`) | Google & Google DeepMind | `data/source/aef_estonia_{year}_overview.tif` (`local_snapshot`, 64-band ZSTD GeoTIFF in EPSG:3857) | CC-BY 4.0 |
| `estonia_reference_landmarks` | 64 curated Estonian land-cover prototypes with CORINE CLC hints | Project author | `data/source/estonia_reference_landmarks.geojson` (`local_snapshot`, EPSG:4326) | CC0 1.0 |
| `tessera_embeddings_{year}` | TESSERA v1.1 annual embeddings, `dclimate` Zarr store (128-D int8, 10 m, UTM 34N/35N groups) | TESSERA project (Feng et al. 2025) via Source Cooperative | `data/source/tessera_estonia_{year}_extract.json` (`local_snapshot` record: store URL, `migration_id`, `zarr.json` and shard ETags, cube SHA-256); the cube itself is `data/derived/estonia_tessera_{year}.bin.gz` | CC0 1.0 (attribution requested) |

### Coordinate Reference Systems
- **Analysis CRS (`EPSG:3301`, L-EST97):** Metric AOI area (`area_km2_3301`) and projected Estonian prototype coordinates (`x_3301`, `y_3301`).
- **Storage / Interchange CRS (`EPSG:4326`, WGS84):** GeoParquet and GeoJSON outputs (`landmark-samples.parquet`, `landmark-samples.geojson`, `estonia-aoi.geojson`).
- **Web Raster Alignment CRS (`EPSG:3857`, Web Mercator):** `900 × 611 × 64` Estonia embedding cubes (~438 m at 58.65°N) aligned pixel-for-pixel with MapLibre `image` sources; `/api/hires` dynamically streams sharper GCS COG overviews and switches to **native 10 m** pixels at zoom ≥ 12.5.

### Embedding Math & Optimal Prototype Count (`n = 64`)
- AlphaEarth COGs store unit-length 64-D vectors as non-linearly quantized signed `int8` (`-127..127`, NoData `-128`).
- Exact dequantization is applied in both `pipeline.py` and `web/app.js`:
  $$\text{dequantized}(v) = \left(\frac{v}{127.5}\right)^2 \cdot \operatorname{sign}(v)$$
- Nearest-neighbor resampling preserves unit L2 norm (`0.997–1.005`) without nonlinear interpolation artifacts.
- **Optimal-$n$ analysis (`optimal-n-analysis.csv`):** PCA over Estonia's 2025 64-D embeddings captures 90%/95%/99% variance in 4/7/22 dims (all Estonia, eff. rank 3.28) and 9/16/33 dims (land-only, eff. rank 7.36). Spherical K-Means++ shows a macro elbow at `K=16–32` and a tail-coverage knee at `n=64` (`P01=0.9403`, marginal gain `< +0.00005/K` beyond 64).

---

## Reproducing, Validating, and Running

### 1. Validate, run, and verify a clean-room rerun with OpenMapStack CLI (`0.6.0`)

```bash
# Audit manifest, sources, graph, evidence, findings, and run hashes (strict)
uvx --from "openmapstack[geo,visual]==0.6.0" openmapstack validate project.yaml --strict

# Execute the canonical pipeline (rebuilds data/derived/, findings.md, dashboard.html, validation/, runs/)
uvx --from "openmapstack[geo,visual]==0.6.0" openmapstack run project.yaml

# Prove deterministic clean-room reproducibility + browser visual checks in an isolated workspace
uvx --from "openmapstack[geo,visual]==0.6.0" openmapstack verify project.yaml --rerun

# Run visual attribution check directly
uvx --from "openmapstack[geo,visual]==0.6.0" openmapstack check visual.credits_visible_in_browser .

# Inspect project summary
uvx --from "openmapstack[geo,visual]==0.6.0" openmapstack inspect project.yaml
```

### 2. Re-fetch immutable source snapshots from GCS & Source Cooperative (optional)

```bash
uv run --with duckdb --with rasterio --with numpy --with pyproj python3 scripts/fetch_sources.py --years 2018 2021 2025
```

### 2b. Re-extract TESSERA v1.1 (optional, long download)

```bash
# Plan only: shard indexes (~21 MB) and the exact byte ranges, no chunk download
uv run --python 3.13 --no-project --with "numpy>=2.0,<3" --with "numcodecs==0.16.1" --with "pyproj>=3.7,<4" \
  --with "requests==2.32.5" --with "duckdb>=1.2,<2" --with "rasterio>=1.4,<2" \
  python3 scripts/fetch_tessera.py --years 2025 --plan-only

# Full extraction (streams the needed inner chunks, at most 16 concurrent requests, resumable with --resume)
uv run --python 3.13 --no-project --with "numpy>=2.0,<3" --with "numcodecs==0.16.1" --with "pyproj>=3.7,<4" \
  --with "requests==2.32.5" --with "duckdb>=1.2,<2" --with "rasterio>=1.4,<2" \
  python3 scripts/fetch_tessera.py --years 2025 --resume
```

The script writes one committed cube per year (`data/derived/estonia_tessera_{year}.bin.gz`) and a pinned extraction record (`data/source/tessera_estonia_{year}_extract.json`: store URL, `migration_id`, `zarr.json` ETags, every shard's ETag, sampling definition, download statistics and the cube SHA-256). After a new extraction, update the `tessera_embeddings_{year}` pin in `project.yaml` with the record's SHA-256 and rerun the pipeline; the pipeline refuses a cube whose SHA-256 differs from its record (`tessera_cube_pinned`).

### 3. Serve statically (GitHub Pages / local / Tailscale — zero backend required)

```bash
# Pure static HTTP server (open /dashboard.html):
python3 -m http.server 8788 --bind 127.0.0.1

# Over Tailscale (private tailnet IP only):
python3 -m http.server 8788 --bind "$(tailscale ip -4)"
# -> http://<tailscale-ip>:8788/dashboard.html
```

---

## Attribution & Credits

- **Generated with:** AI using the free [OpenMapStack](https://jaakla.github.io/openmapstack-skills/) toolkit.
- **Embeddings:** The AlphaEarth Foundations Satellite Embedding dataset (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`, [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/)) is produced by Google and Google DeepMind.
- **TESSERA:** TESSERA v1.1 embeddings ([CC0](https://creativecommons.org/publicdomain/zero/1.0/); attribution requested): Feng et al., “TESSERA: Temporal Embeddings of Surface Spectra for Earth Representation and Analysis”, [arXiv:2506.20380](https://arxiv.org/abs/2506.20380) (2025). About: <https://geotessera.org/about>; library: <https://github.com/ucam-eo/geotessera>. The browser reads the public `v1.1-dclimate` store on Source Cooperative.
- **Basemap:** © OpenStreetMap contributors, Protomaps tiles by goplex.ee.
