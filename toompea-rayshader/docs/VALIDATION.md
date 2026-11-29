# Executed validation · 2026-11-29

## Source and geometry

- Acquired and verified all 401 immutable inputs from commit `3ef60511a7a6ddf8e2c744e6c2b747fae52366b5` by file size and Git object hash; recorded SHA-256 inventories.
- Inspected the original `pipeline.py`, project manifest, README and scene camera implementation. Reused the actual derived DEM and orthophoto and replayed the raw I3S geometry path. Did not substitute the GeoPackage bounding hulls or the separate LoD2 CityGML reference for the surveyed city.
- Prepared the canonical GeoPackage twice. Both runs retained 195 contributing survey nodes and 1,506,527 triangles. Both reproduced the complete existing quantized browser mesh hash `636a159731369ccabaae41d4e958bee88884d673`.
- Verified the DEM's EPSG:3301 CRS, 601 × 601 dimensions, 2 m spacing, finite heights and northwest/southeast cell-centre coordinates.
- Both final R runs checked terrain XYZ bounds, every building node's XYZ bounds, and every node's uploaded triangle count. All 1,506,527 source triangles reached the rendering scene.
- A deliberately changed canonical input was rejected by the launcher before container creation.

## Runtime and execution

- Built the Dockerfile from the digest-pinned Ubuntu 26.04/R 4.6.2 image and exact apt package versions. Downloaded and SHA-256-verified 17 prebuilt R-universe packages. All locked packages loaded successfully.
- Confirmed rayshader 1.0.0 at upstream commit `942a49eb456343f8954f266064eda1a885096fab`, rayrender 0.43.0, rayvertex 0.16.1 and rayimage 0.28.0 in the actual running environment.
- Actual rendered image used local image ID `sha256:5fc7706d73db65a3d95d9fc2cfef9b4a74cd7579e4921182fdb0d618003babea`. The executed `render.R` SHA-256 exactly matched the delivered file: `ff0b97d0133d2d228f1b494d7cfc5682bf571612af49e63dec37b220918fe1ee`.
- Rendered with networking disabled, headless rgl, CPU RTIOW path tracing, 256 samples per pixel, fixed seed, finite area lighting, Reinhard tone mapping and no denoiser.
- The first neutral launch encountered a Docker Desktop start-response stall and was explicitly started; its completed output was retrieved and checked. The updated Python launcher then completed the orthophoto run end to end, recovering automatically from the same initial start-response timeout, checking exit status, copying results and writing provenance/hashes.
- Both PNGs were opened and visually inspected. They show the measured castle, cathedral, roof forms and terrain from the southwest. The orthophoto variant visibly adds the real aerial image context. Neither final PNG is an AI-generated, mock, or substitute result.
- Both files are 1800 × 1350 pixels; output hashes were independently rechecked after copying. See the JSON render reports and `output-hashes.json` beside this file.
- Python syntax compilation and Git whitespace checks passed. Existing `toompea-3d/` and deployment files are unchanged; their build/tests were not rerun because this PoC changes neither.

## Practical limits

This validates an optional offline still-image renderer on Linux ARM64, not browser integration, macOS-native R, Windows, x86 emulation, Metal acceleration, or a complete replacement of the Three.js instruments. The locked binary repository and apt versions must remain available for future rebuilds; no durable external container registry was published.

The new disk-light path produced clipped output in this runtime, including small diagnostic scenes. The delivered renderer uses a tested finite area light and RTIOW workaround. The default NEE/disk-light combination and physical solar/sky rendering are not validated. Failed diagnostic images are not presented as final results.

Neutral building materials do not reproduce source photographic textures. Colors and lighting are illustrative and muted. Orthophotography is resampled to the 2 m terrain grid and contains baked shadows and roof imagery at ground level; it is not a reconstructed facade texture. LiDAR point-cloud vegetation, place-label drawing, animated flag styling, measurements and cross sections remain in the original viewer.

Source epochs and datums remain mixed: 2020 city geometry declares EGM96, while 2023 ground is EH2000. No unsupported vertical correction is applied. Rendering-coordinate checks do not certify survey accuracy or cross-source alignment. The raw LAZ-to-DEM compiler, QGIS companion generation and live acquisition services were inspected where relevant but not rerun.
