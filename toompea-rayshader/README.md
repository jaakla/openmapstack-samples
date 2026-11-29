# Toompea · optional rayshader 1.0 renderer

A separate, headless rendering PoC for the [Toompea Digital Atlas](https://jaakla.github.io/openmapstack-samples/toompea-3d/). The existing Three.js sample, manifest, data compiler and deployment remain unchanged. This is an offline still-image backend, not an R application embedded in the browser.

![Actual rayshader 1.0 render of the measured Toompea scene](docs/toompea-neutral.png)

The image above was actually rendered and visually inspected on 2026-11-29: 1800 × 1350 pixels, 256 samples per pixel, neutral materials, no vertical exaggeration. [Render report](docs/neutral-render-report.json) · [R session](docs/sessionInfo.txt). The full-resolution run took 636 seconds wall time in the tested environment, partly sharing CPU capacity with a second render. Neutral materials are intentionally muted; this is not a reproduction of the original photographic building textures.

[View the actual orthophoto variant](docs/toompea-orthophoto.png) · [Its render report](docs/orthophoto-render-report.json) · [Validation and remaining limits](docs/VALIDATION.md). This second 1800 × 1350, 256-sample render also completed and was visually inspected. Its 807-second wall time includes shared CPU use and a deliberate pause, so it is not an isolated performance benchmark.

## What is reused

All inputs come from `jaakla/openmapstack-samples` commit `3ef60511a7a6ddf8e2c744e6c2b747fae52366b5`. `inputs.lock.json` pins 401 files by Git blob hash and size; acquisition additionally records SHA-256 hashes. No live GIS service, new building estimate, replacement DEM, generated geographic imagery or hand-built landmark is used.

- **Terrain:** the original `data/derived/terrain.tif`, 601 × 601 nodes at 2 m spacing. The original compiler scanned the four 2023 LAZ tiles, selected class-2 minima and filled missing bins from the nearest occupied bin. This PoC reuses that canonical raster; it does not reacquire/reprocess the 1.2 GB raw LAZ archive.
- **Buildings:** original `data/source/oldtown/*/geometry.bin` and `node.json`, using the original root-child selection and triangle-bounding-overlap rule. Source longitude/latitude/height is transformed to EPSG:3301, and actual triangle faces are written as MULTIPOLYGON Z to `buildings.gpkg`. The export retains projected double coordinates, before browser quantization. It contains 195 contributing nodes and 1,506,527 measured triangles. Nodes are survey chunks, **not building counts**.
- **Independent parity check:** `prepare.py` also replays the original float32 local frame and 0.025 m browser quantization. Its complete triangle buffer must match the published Git blob `636a159731369ccabaae41d4e958bee88884d673` exactly. This check passed on the actual data.
- **Photography:** the original georeferenced `orthophoto.tif`, optionally resampled onto the terrain. This preserves georeferencing rather than stretching an arbitrary JPEG over the scene.
- **Places:** the original selected OSM/Nominatim `places.geojson` is included in the canonical package for inspection; this PoC does not draw labels. The original viewer's measurements, sections, sun-study controls, animated flag and LiDAR point-cloud display remain in the original viewer.

The existing `survey.gpkg` contains mesh bounding hulls, not building footprints. It is deliberately not extruded. The separate CityGML LoD2 reference also does not replace the more detailed city I3S survey.

## Reproduce

Requirements: Python **3.13.13**, `uv`, `curl`, Docker with Linux ARM64 support, network access for installation/acquisition, and roughly 2 GB free disk space. The tested platform is an Apple Silicon host with a Linux ARM64 container. An x86 host may emulate ARM64, but that route is untested and likely slower. The final render runs with networking disabled. Allocate at least 4 GB RAM to Docker; 8 GB was available during development.

Run these commands from this directory:

```sh
uv venv --python 3.13.13 .venv
uv pip install --python .venv/bin/python -r requirements.lock

# About 194 MB: original I3S geometry plus prepared rasters and provenance.
.venv/bin/python acquire.py inputs
.venv/bin/python prepare.py inputs canonical

# Download 17 checksum-pinned R-universe binaries (~38 MB).
python3 download_runtime.py .runtime-packages
docker build --platform linux/arm64 -t toompea-rayshader:1.0.0 .

# The original interactive renderer remains available separately.
python3 run.py --renderer rayshader --canonical canonical --output renders/preview --quality preview
python3 run.py --renderer rayshader --canonical canonical --output renders/high --quality high
python3 run.py --renderer rayshader --canonical canonical --output renders/orthophoto --quality high --terrain orthophoto
```

Each output directory must be new or empty. A successful run contains `toompea.png`, rendering settings/report, R session information, data provenance and SHA-256 output hashes. `run.py` invokes `Rscript render.R` in an isolated container, checks its exit status and copies the actual output back. It never substitutes a mock or pre-existing image on failure. `--runtime native` calls Rscript directly, but requires the exact locked R/package versions and is not the tested installation path.

On this Docker Desktop installation an initial `docker start` request sometimes left its command waiting with the container still in `created` state. The launcher bounds that response wait to 15 seconds, checks the same container's state, and retries once. It never starts a second rendering container for a retry. The orthophoto run exercised this recovery path.

## Runtime and API pinning

- R **4.6.2**, Ubuntu **26.04**, **aarch64**.
- Base image pinned by digest in `Dockerfile` and `renderer-packages.lock.json`.
- rayshader **1.0.0**, upstream commit `942a49eb456343f8954f266064eda1a885096fab`.
- rayrender **0.43.0**, rayvertex **0.16.1**, rayimage **0.28.0**; all 17 R-universe packages have binary SHA-256 pins.
- `apt-packages.lock` fixes system and CRAN binary package versions. Installation fails if a locked version disappears from its repository; it does not silently select a newer version. Long-term archival of the image/packages is still needed to guarantee future availability.
- `requirements.lock` fixes the complete Python preparation environment.

The API was checked against the exact 1.0 source, not older examples: `plot_3d`, `render_multipolygonz(sf_obj=...)`, and `render_highquality` with snake_case lighting arguments. Headless rendering uses `rgl.useNULL=TRUE` and CPU path tracing; it needs neither an X display nor Apple Metal. The upstream article is [Rayshader 1.0: Exit the Matrix](https://www.tylermw.com/posts/rayverse/rayshader-1-0-exit-the-matrix.html).

## Spatial and visual choices

The DEM GeoTIFF has an outer cell-edge extent of `[541449, 6588399, 542651, 6589601]`. Its **node centres** cover the original 1200 m square `[541450, 6588400, 542650, 6589600]`. The renderer explicitly uses this centre extent and `zscale=2`, with no vertical exaggeration. This prevents a half-cell registration shift at the scene edges. Each uploaded building node's XYZ bounds is independently checked against its canonical projected coordinates; the ground surface bounds and heights are checked too.

The default neutral colors and finite spherical studio light are presentation choices. They avoid relighting shadows already baked into city photographs. The optional orthophoto still contains recorded shadows and roof imagery at ground level; it is contextual imagery, not a physically reconstructed surface texture. No terrain/building height adjustment is made to hide discrepancies.

The new default disk-light path produced clipped black/white lighting in this Linux ARM64 environment, including on small diagnostic surfaces. The PoC explicitly disables that light, uses a finite area emitter and the CPU `rtiow` path tracer, and records those settings. It does not claim the default `nee`/disk-light combination, physical sky/solar-time lighting, Metal rendering or interactive browser integration was validated. Tone mapping is the supported `reinhard` option; no AI enhancement or image synthesis is applied to the render.

## Source attribution and limitations

- **City of Tallinn:** `Tallinn_vanalinn_2020`, I3S version `084A2D09-8129-499F-B2A0-2CF2007210FE`, snapshot retained by the original project in October 2026. [City model](https://www.tallinn.ee/en/tallinnovatsioon/tallinn-city-model), [Tallinn Open Spatial Data Simple Licence Agreement](https://www.tallinn.ee/et/media/307955). The original sample records the project owner's confirmation of redistribution under this licence.
- **Maa- ja Ruumiamet:** 2023 low-altitude LiDAR, sheets 588541, 588542, 589541, 589542; ground raster derived by the existing sample. National EESTIFOTO WMS snapshot retrieved **2026-10-15**; the image's flight epoch is unspecified. [Open-data licence](https://geoportaal.maaruum.ee/avaandmete-litsents).
- **OpenStreetMap contributors:** six selected Nominatim places, retrieved 2026-10-15, ODbL 1.0; retained as context, not a complete POI inventory.

City geometry declares **EGM96** heights; LiDAR terrain declares **EH2000**. Both are preserved as supplied. No verified transformation between these vertical datums is applied. Epochs also differ (2020 versus 2023). The two-millimetre renderer-coordinate tolerance is a software conversion check, **not** source accuracy or cross-source alignment certification. AOI-edge triangles follow the original bounding-overlap selection and can extend past the rectangle. This is a visualization PoC, not a current-condition survey or engineering-certified digital twin.

The output is reproducible from locked input bytes, package versions, fixed seed and documented settings. Identical PNG bytes across different CPUs or future emulation environments are not promised. The canonical GeoPackage may carry a different creation timestamp on rebuild, while its measured geometry remains the same.
