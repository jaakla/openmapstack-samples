# Estonia Satellite Embeddings Browser — OpenMapStack Project (`openmapstack-project/v1`)

A deterministic, reproducible **OpenMapStack (`0.6.0`)** geospatial project and interactive MapLibre web viewer for **Google Satellite Embedding V1 Annual** (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`, years **2018**, **2021**, and **2025**, AlphaEarth Foundations) over **Estonia**.

Click anywhere on the map to decode its 64-D unit-length embedding vector against **64 curated Estonian land-cover prototypes** (plus live OpenStreetMap / CORINE hints via `/api/describe`) and compute instant country-wide heatmaps overlaid beneath vector labels on a **goplex.ee Protomaps** basemap, with on-demand COG streaming up to **native 10 m** resolution directly from Google Cloud Storage.

---

## Interactive Operations (8 Modes)

1. **Single-Year Similarity (2018 / 2021 / 2025)** — Five similarity measures (Cosine dot product, Angular `1 - θ/π`, Euclidean L2, Manhattan L1, Gaussian RBF `σ=0.35`) plus **Few-Shot Multi-Reference Mode** (or `Shift+Click`) supporting Spherical Centroid, Nearest Exemplar (`max`), and Strict Consensus (`min`) with leave-one-out coherence & outlier exclusion.
2. **Multi-Year Diff & Change Similarity (`A → B`)** — Total change magnitude (`1 - dot(v_A, v_B)`), click-on-diff **Same Change Type** (`cos(Δv)`), and **Same Change Amount**.
3. **Vector Arithmetic (`+ Pos / − Neg`)** — Interactive few-shot vector algebra (e.g., *Lake − Sea*, *Bog − Forest*, *Cities − Forest*) with adjustable negative weight `α`.
4. **Rarity & Boundary Anomaly Map** — Global rarity (`1 - dot(v, μ_Estonia)`) and 4-neighbor local edge/boundary contrast.
5. **Unsupervised Spherical K-Means++ Clustering** — Live client-side clustering (`K = 3..16`) auto-labeled against the `n = 64` Estonian prototype bank.
6. **3-Year Trajectory (`2018 → 2021 → 2025`)** — Abrupt jump (`|Δ21–25 − Δ18–21|`), sustained directional drift, and cumulative activity.
7. **Distant Analog Finder** — Excludes a configurable local radius (`5–120 km`) and ranks the top distant look-alike regions across Estonia.
8. **Global Mean / Land Mean / Density Mode Typicality** — Similarity heatmaps to the Land-Only Mean, Land-Only Mode, Global Mean, and Global Mode with one-click flight to the closest real pixel (medoid).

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

### 2. Runtime Services & Server Perspective (`server.py`)

In normal use, **the server does almost zero similarity math** — all 8 country-wide operations (cosine/L2/L1/angular/RBF similarity, few-shot, multi-year diff, vector arithmetic, anomaly, K-Means++, 3-year trajectory, distant analog, global mean/mode) execute in **20–40 ms inside the browser** against the downloaded ~34 MB `int8` cube.

`server.py` (Python `ThreadingHTTPServer`, bound to `127.0.0.1` or the private Tailscale IP) has three focused responsibilities:

```mermaid
flowchart TB
    subgraph BROWSER["Client Browser (MapLibre GL JS + web/app.js)"]
        UI["4-Tab Dashboard UI\n(Analysis / Map / Findings / Provenance)"]
        ENG["In-Browser 64-D Compute Engine\n(DEQUANT LUT + 8 Operations\nover 900x611x64 int8 Cubes)"]
        MAP["MapLibre GL Canvas\n(Heatmap/PCA Image Overlay\n+ 64 Prototype Markers)"]
    end

    subgraph SRV["server.py (ThreadingHTTPServer on Tailscale / localhost:8787)"]
        STATIC["Static + Byte-Range File Handler\nGET /, /web/*, /data/derived/*,\n/findings.md, /project.yaml"]
        HIRES["GET /api/hires\n(west, south, east, north, size, year)\n6-Thread GDAL /vsicurl/ Mosaic\nAuto-snaps to Native 10 m at z >= 12.5"]
        DESC["GET /api/describe\n(lon, lat)\nIn-Memory LRU Cache (256 coords)\nOSM + CORINE CLC Tag Aggregator"]
    end

    subgraph DISK["Local Project Disk"]
        FILES["dashboard.html, web/*,\ndata/derived/estonia_aef_{yr}.bin + .json"]
    end

    subgraph EXT_RT["Live External Services"]
        BASEMAP["goplex.ee Protomaps\nVector Basemap Tiles (Dark/Light)"]
        GCS_LIVE["Google Cloud Storage\nAlphaEarth 10 m COGs\n(HTTP Multi-Range Reads)"]
        NOM["OpenStreetMap Nominatim\nReverse Geocode (~0.3s)"]
        OVP["Overpass API\n(overpass-api.de -> kumi.systems)\n120 m Radius Landuse/CLC Query"]
    end

    UI <--> ENG <--> MAP
    MAP -. "Direct Vector Tiles\n(Browser -> CDN)" .-> BASEMAP

    UI -- "1. Initial Load & Year Switch\n(34 MB .bin cube, HTTP Range)" --> STATIC
    STATIC --> FILES

    UI -- "2. Zoom >= 9.5 High-Res Request\n(Returns X-Cube-Meta + raw int8)" --> HIRES
    HIRES -- "Windowed COG Range Reads\n(<= 8 intersecting UTM tiles)" --> GCS_LIVE

    UI -- "3. On Map Click Verbal Hint\n(Async JSON enrichment)" --> DESC
    DESC --> NOM
    DESC --> OVP
```

| Endpoint / Layer | What Runs on the Server | Payload & Latency |
|---|---|---|
| `GET /`, `/web/*`, `/findings.md` | Pure static file serving with allowlisted paths (`dashboard.html`, `web/`, `data/derived/`, `validation/`, `delivery/`). | `< 200 KB`, `< 5 ms` |
| `GET /data/derived/estonia_aef_{yr}.bin` | Streams the pre-built `900 × 611 × 64` `int8` cube in 256 KB chunks with `HTTP 206 Partial Content` byte-range support; loaded once per year into browser RAM. | `~33.6 MB`, `< 0.5 s` on LAN/Tailscale |
| `GET /api/hires?west&south&east&north&size&year` | Looks up intersecting tiles in cached `estonia_aef_{yr}.json` (≤ 8 tiles), opens up to 6 GCS COGs in parallel via GDAL `/vsicurl/` HTTP multi-range reads, picks power-of-2 COG overview (`ovr_factor=1` = native 10 m at zoom ≥ 12.5), nearest-neighbor reprojects to `EPSG:3857`, returns metadata in `X-Cube-Meta` header + raw `int8` HWC bytes. | `~4–16 MB` raw bytes, `~1.5–4 s` |
| `GET /api/describe?lon&lat` | Checks 256-entry in-memory coordinate cache (`round(lon/lat, 4)`), queries Nominatim reverse geocode + Overpass 120 m radius (`landuse`/`natural`/`wetland`/`CLC:code` with `kumi.systems` fallback), maps 3-digit CORINE codes to labels, returns compact JSON. | `< 1 KB` JSON, `~0.4–1.5 s` (cached `< 2 ms`) |
| Basemap vector tiles | **Not proxied by `server.py`** — MapLibre fetches Protomaps vector styles and tiles directly from `tiles.goplex.ee`. | Direct client CDN |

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
│   └── fetch_sources.py             # Reproducible multi-year source fetcher (Source Coop Parquet + 35 GCS COGs/year)
├── web/
│   ├── dashboard-template.html      # Accessible 4-tab dashboard template (Analysis / Map / Findings / Provenance)
│   ├── app.js                       # Client-side 64-D similarity engine (8 operations + Few-Shot) & MapLibre GL viewer
│   └── style.css                    # Light/dark theme styles (openmapstack-views/0.1 tokens)
├── data/
│   ├── source/                      # Immutable pinned source snapshots (SHA-256 verified)
│   │   ├── aef_estonia_{2018,2021,2025}_tiles.parquet
│   │   ├── aef_estonia_{2018,2021,2025}_overview.tif
│   │   └── estonia_reference_landmarks.geojson   # n=64 verified Estonian land-cover prototypes + CORINE CLC hints
│   └── derived/                     # Pipeline-generated analytical & view outputs
│       ├── estonia-aoi.geojson
│       ├── landmark-samples.parquet
│       ├── landmark-samples.geojson
│       ├── landmark-similarity.csv / .xlsx
│       ├── optimal-n-analysis.csv / .xlsx        # PCA dimensionality + Spherical K-Means++ K=4..128 sweep
│       ├── estonia_aef_{2018,2021,2025}.bin / .json
│       └── estonia_aef_2025_pca.png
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

### 3. Serve the interactive dashboard (local or over Tailscale)

```bash
# Local only:
uv run --with rasterio --with numpy --with pyproj python3 server.py --host 127.0.0.1 --port 8787

# Over Tailscale (private tailnet IP only):
uv run --with rasterio --with numpy --with pyproj python3 server.py --host "$(tailscale ip -4)" --port 8787
```

---

## Attribution & Credits

- **Generated with:** AI using the free [OpenMapStack](https://jaakla.github.io/openmapstack-skills/) toolkit.
- **Embeddings:** The AlphaEarth Foundations Satellite Embedding dataset (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`, [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/)) is produced by Google and Google DeepMind.
- **Basemap:** © OpenStreetMap contributors, Protomaps tiles by goplex.ee.
