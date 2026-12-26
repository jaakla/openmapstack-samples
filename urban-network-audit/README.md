# Urban Walking & Cycling Network Quality & Accessibility Audit (Tartu · Tallinn · Riga)

An end-to-end **OpenMapStack + OpenMapBench** demonstration showing how municipalities can audit OpenStreetMap (OSM) street, walkway, and cycling networks against open authoritative public registers (including Tallinn's public TAR base map and prepared walkway centerline network), detect actionable mode-specific topology, conflation, barrier, and semantic defects (6 walking defect classes + 6 cycling defect classes), compute mode-specific city scores and accessibility to transit and schools, and port the exact same engine across national borders.

- **Canonical manifest:** [project.yaml](project.yaml) (`openmapstack-project/v1` + `openmapstack-delivery/v1`)
- **Human-readable findings & caveats:** [findings.md](findings.md) *(pure Markdown report; machine-readable `openmapstack-findings/v1` frontmatter record lives at [delivery/findings.md](delivery/findings.md))*
- **Interactive dashboard:** [dashboard.html](dashboard.html) *(includes dedicated **Findings** tab alongside Audit, Defects, Benchmark, and Provenance)*
- **OpenMapBench task pack:** [benchmark/README.md](benchmark/README.md)

## Two-city architecture & portability

All analytical logic lives in one shared, city-agnostic Python package (`core/`):

- `core/network.py` — Builds the OSM walkable graph from exact OSM node IDs (preserving un-noded crossings as real routing disconnects) and detects **disconnected walkway islands**, **missing road crossings**, and **near-miss / un-noded junctions**.
- `core/conflation.py` — Compares OSM against authoritative municipal/national registers (**authoritative-vs-OSM mismatches**), checks **pedestrian semantic completeness** (`surface`, `lit`, `sidewalk`), allocates 1 km statistical population grids dasymetrically to residential buildings/addresses, and flags **building reach gaps** (> 50 m from the connected network).
- `core/accessibility.py` — Runs dual-graph multi-source Dijkstra walking routing (4.8 km/h) to GTFS transit stops (5 min / 10 min) and general-education schools (10 / 15 / 20 min) on both the **as-mapped OSM network** and a **topology-repaired sensitivity graph**.
- `core/cycling.py` — Models three nested cycling regimes grounded in country-specific traffic laws (**Estonian Traffic Act / *Liiklusseadus* § 31–32** for Tartu and **Latvian *Ceļu satiksmes noteikumi*** for Riga) and real-life Baltic riding practices (**dedicated bikeways only**, **legal low-stress**, and **everyday practical**), detects **6 dedicated cycling defect classes** (disconnected dedicated bikeway islands, unprotected ≥50 km/h arterial gaps, steps/dismount barriers, official cycleway register mismatches, rough/untagged cycling surfaces, and dedicated bikeway reach gap clusters), and computes 4 symmetric cycling sub-scores + a 0–100 Cycling Quality Index and 10-minute cycling reach to transit and schools.
- `core/precision.py` — Exports a deterministic 72-defect stratified review sample per city (12 per class) with clickable OSM and national orthophoto links, and computes per-class precision with 95% Wilson confidence intervals from `reviews/*_defect_review.csv`.
- `core/scorecard.py` — Computes the 0–100 Network Quality & Accessibility Index and measures exact shared vs city-specific LOC (`portability-metrics.csv`).

Each city is a thin declarative profile + source normalizer in its own national metric CRS:

| City | CRS | Adapter + config | Core forks | Authoritative open sources |
|---|---|---|---|---|
| **Tartu, Estonia** | `EPSG:3301` (L-EST97) | `cities/tartu/` | `0` | Tartu GIS (`KT_haldusjaotus`, `LI_kergliiklusteed`, `LU_haridus_avalik`), Maa- ja Ruumiamet ETAK (`e_501_tee_j`, `e_401_hoone_ka`), Statistics Estonia 1 km INSPIRE grid, Tartu GTFS |
| **Tallinn, Estonia** | `EPSG:3301` (L-EST97) | `cities/tallinn/` | `0` | Public Tallinn TAR (`t10_31_t2navav6rk`), prepared TAR paved walkway centerlines (`kergliiklustee_teljed_v2`, 77,605 lines / 1,774 km), municipal & ETAK/Teeregister cycleways (`HD III lisa 3 & 4`), Tallinn GIS (`asumid`, `ETAK_EHR_hooned`, schools), Tallinn GTFS, Statistics Estonia 1 km grid |
| **Riga, Latvia** | `EPSG:3059` (LKS-92) | `cities/riga/` | `0` | `data.gov.lv` (`rigas_apkaimes`, `ielas.gpkg`, `adreses.gpkg`, `veloinfrastruktura.gpkg`, IKSD schools), Rīgas Satiksme GTFS (Oct 2026), CSB Latvia 2026 1 km population grid |

## Rebuild and verify

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/openmapstack run project.yaml
.venv/bin/openmapstack validate project.yaml
.venv/bin/openmapstack verify project.yaml --rerun
```

To re-acquire fresh upstream snapshots from live open endpoints (not needed for reproducible reruns):

```bash
.venv/bin/python acquire.py
```

## Precision audit and limits

- **Tartu (`reviews/tartu_defect_review.csv`):** 72 stratified defects were audited via cross-register desk inspection against OSM tags and authoritative ETAK / municipal geometry (58 true positives, 7 false positives, 7 unclear cases requiring orthophoto confirmation; **89.2% precision**, 95% Wilson CI 79.4%–94.7%).
- **Tallinn (`reviews/tallinn_defect_review.csv`) & Riga (`reviews/riga_defect_review.csv`):** 72 stratified defects each are generated with clickable Maa-amet / LGIA orthophoto and OSM links and kept explicitly `unreviewed` (`not_testable` in validation) until local reviewers sign off.
- **Authoritative register scope:** Riga's open street register covers named streets and built cycleways without courtyard/park footpaths, lowering reverse OSM-to-authoritative overlap compared with Tartu's full ETAK topographic database.
- **Repaired-graph sensitivity:** Topology-repaired accessibility deltas are an upper bound assuming candidate crossing and gap bridges are physically passable.

## Licences

- OpenStreetMap extracts: © OpenStreetMap contributors, ODbL 1.0 (via Geofabrik).
- Maa- ja Ruumiamet ETAK: CC BY 4.0; Statistics Estonia 1 km population grid: CC0 1.0; Tartu City GIS: public open ArcGIS REST services.
- Riga City Municipality (`apkaimes`, `ielas`, `adreses`, `veloinfrastruktura`, IKSD) & CSB Latvia 1 km population: CC BY 4.0; Rīgas Satiksme GTFS & CSB grid geometry: CC0 1.0 (via `data.gov.lv`).
