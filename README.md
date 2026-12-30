# OpenMapStack samples

Source-backed geospatial applications built with [OpenMapStack](https://github.com/jaakla/openmapstack-skills).

## Website usage and performance

The gallery and four GitHub Pages apps use one EU PostHog project. The shared
configuration is [shared/analytics.js](shared/analytics.js). Its project token is
a public browser credential, not an administrative API key.

SDK assets and events use the proxy at `https://a.trigonaut.ai`; the loader fetches
`/static/array.js` there and sets the same origin as `api_host`. `ui_host` remains
`https://eu.posthog.com`. The proxy must forward both SDK assets and event requests
to the EU PostHog service and allow the GitHub Pages origin via CORS.

- Collection runs only at `jaakla.github.io/openmapstack-samples/`, excluding
  localhost, automated/headless browsers, offline mode and Do Not Track/GPC.
- Each event has a `site` field: `gallery`, `pv-location`, `toompea-3d`,
  `battlefield-visibility` or `detailplaneering`. `tallinn-transit` sends to the
  same project from [its own repository](https://github.com/jaakla/tallinn-transit).
- Page views, page leaves and numeric Web Vitals are collected. The apps add
  `map_ready`, `calculation_completed`,
  `feature_used` and gallery `demo_opened` events where applicable. Filter
  `initial=false` to separate user-initiated calculations from startup.
- Session recordings, input autocapture, heatmaps, surveys, console recordings
  and person profiles are disabled. Only approved event properties are sent;
  URL queries/fragments, addresses, coordinates and arbitrary DOM data are removed.
- Analytics is optional and loaded asynchronously. A blocked SDK cannot prevent
  an app from loading.

In PostHog open **Web Analytics** (including its **Web Vitals** tab), filter by
path or `site`, and create an insight for a custom event with a `site` breakdown.
The public project token cannot create dashboards or read their data; that needs
an authenticated PostHog account. Validate collection by opening a published app
in a normal browser; automated tests deliberately do not count as visitors.

Vite includes the wrapper before inventories/offline manifests are generated.
Each Vite app builds from its own copy in `<app>/analytics/`, so a project folder
can be copied elsewhere and rebuilt. Edit only `shared/`, then run
`node shared/sync-analytics.mjs` to refresh the copies; the test below fails when a
copy differs, is missing or has an extra file beside it. Each app also pins the
runtime and build plugin hash in its inventoried Vite configuration; update all
three pins when either source changes.
The planning atlas retains its accepted canonical snapshot in `published/`;
`prepare-pages.mjs` records the added script's source/served HTML hashes in
`delivery-transform.json` without altering analytical inputs or geometries.
The two externally hosted Worker demos linked from the gallery, the Tartu school walking
coverage dashboard, the Tallinn tram options dashboard, the Estonia nuclear site screening dashboard, the Urban walking & cycling network audit dashboard, the Estonia satellite embeddings browser and the Elva vegetation change dashboard (committed pipeline outputs) are not instrumented;
their outbound gallery clicks are counted.

Run `node --test shared/analytics.test.mjs` to check the collection guards and
payload filtering. Those checks also run in the Pages workflow. After assembly,
`node shared/verify-analytics-builds.mjs _site` checks the final canonical/standalone
pages, including inline script execution mode and site/release attribution.

## Tallinn new tram line options

Which of the tram lines Tallinn has been discussing would serve the most people, and how do they stand in the city's plans? Twenty-eight alignments, from the funded Pelguranna branch and the abandoned Liivalaia line to the corridors of the 2019 feasibility study, are drawn along the real street network or the city's published corridor drawings and measured by residents, workplace floor area, public services and development within a walk of modelled stops. Walking distance and the weighting of the criteria are live controls; each line shows the documents behind its strategy fit and the benefit-cost ratio the 2019 study gave its corridor. The lines are hypothetical readings of public descriptions, not designed alignments.

[![Tallinn and its surroundings with twenty-eight proposed tram lines and their walking catchments beside a ranking of the options](gallery/tallinn-tram-options-preview.png)](https://jaakla.github.io/openmapstack-samples/tallinn-tram-options/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/tallinn-tram-options/)
- [Results, method, limits, sources and reproducible pipeline](tallinn-tram-options/README.md)

## Tartu school walking coverage

Which parts of Tartu are beyond a 15-minute walk from a school, and how many people live there? About 16.8 % of residents (roughly 16,700 of 99,400), mostly in Raadi-Kruusamäe, Ihaste, Ränilinna and the rural settlements. Homes are coloured by measured walking time along the pedestrian network; the walk limit and the set of schools counted are live controls. Residents per building are estimated from Statistics Estonia's 1 km population grid.

[![Tartu homes coloured by walking time to the nearest school, with unserved areas outlined](gallery/tartu-school-walk-preview.png)](https://jaakla.github.io/openmapstack-samples/tartu-school-walk/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/tartu-school-walk/)
- [Method, limits, sources and reproducible pipeline](tartu-school-walk/README.md)

## Estonia nuclear site screening

Which land is left for a nuclear power plant when Estonia's official siting criteria are applied? The dashboard catalogues the 47-row screening table of the state special plan and the 2023 nationwide analysis, measures the 34 criteria that open data can support on a 260 m grid, and lets each one be switched on or off with its threshold. With the 14 mapped exclusion criteria, 462 km² (1.06 % of the land) remains in 95 coastal areas; the three official sites still under assessment near Kunda keep 88–93 % of their area. It is a desk screen, not a site assessment: four official exclusion criteria and the non-public security criteria are not mapped.

[![Map of Estonia with the coastal areas that remain after the mapped exclusion criteria and the official candidate sites near Kunda](gallery/nuclear-siting-preview.png)](https://jaakla.github.io/openmapstack-samples/nuclear-siting/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/nuclear-siting/)
- [Criteria prestudy, method, limits, sources and reproducible pipeline](nuclear-siting/README.md)

## Urban walking & cycling network quality & accessibility audit (Tartu · Tallinn · Riga)

How accurately do OpenStreetMap street, walkway, and cycling networks represent active-mobility infrastructure compared with open authoritative municipal and national registers (including Tallinn's public TAR base map and prepared walkway centerline network), how do country-specific traffic laws and everyday riding practices bridge fragmented dedicated bikeways, and how cleanly does one shared engine port across cities? Audited across **Tartu** (`EPSG:3301`, Walk `84.7/100`, Cycling `84.1/100`; 89.2% desk-audit precision on n=72 stratified sample), **Tallinn** (`EPSG:3301`, Walk `86.6/100`, Cycling `86.0/100`; conflated against 77,605 TAR paved walkway centerlines + 31,756 TAR street/path axes + 4,480 official cycleway segments; 10-min school bike reach `66.9%` dedicated → `92.8%` legal low-stress → `97.8%` everyday), and **Riga** (`EPSG:3059`, Walk `74.6/100`, Cycling `57.3/100`; 146 cycling islands & 319.6 km unprotected ≥50 km/h arterial gaps; 10-min school bike reach `22.6%` → `77.8%` → `86.8%`), with Tallinn and Riga each adapted via thin city configs/adapters (<5% of codebase, zero core forks) and an accompanying OpenMapBench evaluation task pack.

[![Urban walking and cycling network quality and accessibility audit dashboard for Tartu, Tallinn and Riga](gallery/urban-network-audit-preview.png)](https://jaakla.github.io/openmapstack-samples/urban-network-audit/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/urban-network-audit/)
- [Method, findings, OpenMapBench tasks and reproducible pipeline](urban-network-audit/README.md)

## Estonia satellite embeddings

Explore two satellite embedding models across Estonia in a pure static browser dashboard: Google & Google DeepMind's **AlphaEarth Foundations** 64-D annual embeddings (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`, years 2018, 2021 and 2025) and **TESSERA v1.1** 128-D embeddings (Feng et al. 2025, CC0) on the same grid. A model selector drives every operation: click anywhere to compute instant similarity heatmaps across 5 metrics, run few-shot multi-reference biotope matching with leave-one-out outlier detection, inspect multi-year diffs and 3-year trajectories, run vector arithmetic, unsupervised K-Means++, distant analog search, or global typicality — decoded against 64 curated Estonian land-cover prototypes (one bank per model) plus live OSM/CORINE tags. Compare mode shows both models' heatmaps for one click side by side; the two embedding spaces are never mixed and are compared only by rank. Zooming in streams native **10 m** pixels directly in the browser via HTTP `Range` from Source Cooperative (AlphaEarth COGs, TESSERA Zarr shards) with zero backend server.

[![Interactive heatmap of Estonia showing 64-D AlphaEarth satellite embedding similarity to Soomaa Kuresoo raised bog](gallery/estonia-embeddings-browser-preview.png)](https://jaakla.github.io/openmapstack-samples/estonia-embeddings-browser/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/estonia-embeddings-browser/)
- [Architecture, optimal-n study, sources and reproducible pipeline](estonia-embeddings-browser/README.md)

## Elva vegetation change, summer 2022 to summer 2025

Where did vegetation cover in Elva municipality change between the summers of 2022 and 2025, and how many hectares were lost or gained? From Sentinel-2 imagery at 10 m, found through a public STAC catalogue: 520 ha lost and 757 ha gained on 39,700 ha of compared land (464–596 ha and 591–984 ha when the threshold moves half a step). Arable land, 38 % of the municipality, is masked so that crop rotation is not counted; cloud and shadow are masked and pixels with too few clear observations are no data. The loss is where the land was still less green in 2025, not the area felled: 79 % of the loss mapped on forest and shrub land lies where the Global Forest Change product also has loss, but of the 1,135 ha of loss that product reports on that land for 2023–2025 only 205 ha (18 %) is mapped as loss here, because clearings turn green again within a summer or two. The two totals, 261 ha against 1,135 ha, differ by 77 %, more than the accepted 30 %. That cross-check criterion is not met, so the run status is warning.

[![Map of Elva municipality with patches of lost vegetation cover in red and gained cover in blue beside the hectares lost and gained](gallery/sentinel2-vegetation-change-preview.png)](https://jaakla.github.io/openmapstack-samples/sentinel2-vegetation-change/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/sentinel2-vegetation-change/)
- [Result, method, cross-check, limits, sources and reproducible pipeline](sentinel2-vegetation-change/README.md)

## Tallinn building footprints against the official map

How up to date are the building footprints of OpenStreetMap and Overture in Tallinn, how much of them comes from the official map, and where do they disagree with it today? First the origin: about 93 % of OpenStreetMap's Tallinn buildings carry the id of the 2008 bulk import or an official-data tag, 23 % have a shape copied from today's official map, and Overture takes 94 % of its buildings from OpenStreetMap. So the result shows how closely the datasets follow the official map, not how accurate they are on their own. OpenStreetMap matches 96.7 % of 45,734 official buildings (97.7 % or 93.4 % with a looser or stricter rule), but only 78 % of those whose official shape changed in the last year, and 2,930 of its 47,490 comparable footprints (20 m² or more, of a kind the official map records) have no linked official building. Overture adds 3,679 small footprints from other origins: on their own they match 430 official buildings that OpenStreetMap does not match, and 1,645 of the 2,221 comparable ones have no linked official building. A blind review of 300 cases on the 2025 orthophoto, done by one AI reader and not yet checked by a person, is below its thresholds and is reported as a warning: at 27 of the 87 sampled OpenStreetMap footprints without a linked official building, a building does stand.

[![Map of Tallinn with 500 m cells shaded by the share of official buildings that OpenStreetMap does not match, and dots for missing and surplus footprints](gallery/tallinn-building-footprints-preview.png)](https://jaakla.github.io/openmapstack-samples/tallinn-building-footprints/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/tallinn-building-footprints/)
- [Method, cross-checks, limits, sources and reproducible pipeline](tallinn-building-footprints/README.md)

## Solar Atlas

Choose an area on Estonian land, load official terrain and imagery, then draw a hypothetical PV site. The pinned Tartu scenario remains the reproducible baseline. Compare clear-sky, weather-adjusted and locally shaded production; add day/night consumption or an Enefit historical CSV for on-site use and grid economics. Model battery capacity, AC power limits, efficiency and historical price arbitrage, then export a scenario PDF with maps, charts, assumptions and sources. Storage-enabled reports include a fourth comparison page.

[![Solar Atlas planning workspace with a hypothetical PV footprint, annual energy and revenue estimates](gallery/pv-location-preview.png)](https://jaakla.github.io/openmapstack-samples/pv-location/)

- [Open Solar Atlas](https://jaakla.github.io/openmapstack-samples/pv-location/)
- [Project documentation, reproducible pipeline and limitations](pv-location/README.md)
- [Example scenario PDF](pv-location/public/data/canonical-report.pdf)

This bounded planning prototype implements the core of [issue #4](https://github.com/jaakla/openmapstack-samples/issues/4). Regional aerial PV detection and owner field calibration remain pending.

## Toompea Digital Atlas

Explore surveyed architecture, airborne LiDAR, terrain, cross sections, measurements, and sun studies of Toompea hill in Tallinn.

[![Preview of the Toompea Digital Atlas, showing surveyed architecture and explorer controls](toompea-3d/docs/toompea-preview.png)](https://jaakla.github.io/openmapstack-samples/toompea-3d/)

- [Open the live atlas](https://jaakla.github.io/openmapstack-samples/toompea-3d/)
- [Project documentation and source evidence](toompea-3d/README.md)

## UAV visibility

Explore simulated hostile UAVs over downtown Helsinki using 2021 city LiDAR, including vegetation, and official LoD2 buildings. Live RED/YELLOW/GREEN line-of-sight zones for a 2 m observer, a five-minute forecast, and MGRS contact reports describe the simulated situation.

[![Preview of UAV visibility, showing simulated UAV contacts and line-of-sight zones over downtown Helsinki](battlefield-visibility/docs/uav-visibility-preview.png)](https://jaakla.github.io/openmapstack-samples/battlefield-visibility/)

- [Open the live demo](https://jaakla.github.io/openmapstack-samples/battlefield-visibility/)
- [Project documentation and source evidence](battlefield-visibility/README.md)

### Tartu bridge analysis

Compare proposed Emajõgi crossings and their impact on walking and cycling accessibility.

[![Tartu bridge analysis with proposed crossings and accessibility gains](gallery/tartu-sillad-preview.png)](https://tartu-sillad.jaak-laineste.workers.dev/en/)

### Urban Heat Island

Explore a kriged temperature surface, census block groups, model settings and heat-risk screening in Madison, Wisconsin.

[![Urban Heat Island kriging dashboard with temperature surface and model controls](gallery/urban-heat-dashboard-preview.png)](https://urban-heat-dashboard.jaak-laineste.workers.dev/)

## Tallinn liigub

Tallinn bus, tram and Elron train map with live vehicles and a door-to-door journey planner that also works offline. It depends on live external feeds, so it has its own repository, CI and monitoring since 20 December 2026.

- [Source, tests and pipeline](https://github.com/jaakla/tallinn-transit)
- [Open the public app](https://jaakla.github.io/tallinn-transit/)
- The old address `openmapstack-samples/tallinn-transit/` redirects there. [`moved/`](moved/) holds the redirect and the service worker that retires the old one.

## Detailplaneering · Idaringtee 21

Explore the Idaringtee 21 detailed plan in Tartu in 3D, with 32 proposed main-building masses, official terrain, aerial imagery and 1,115 existing building footprints within 1 km. Compare the proposal with the existing situation and inspect the original georeferenced drawing. The interface is in Estonian, with light/dark OSM basemaps and switchable utility and functional-context layers.

[![Idaringtee 21 detailed plan](gallery/detailplaneering-preview.png)](https://jaakla.github.io/openmapstack-samples/detailplaneering/)

- [Run the atlas, sources and reproducible pipeline](detailplaneering/README.md)

## Lembitu 1b and Väike kaar 41 · sunlight and noise

How could the housing allowed by Tartu detailed plan DP-25-003 shade its neighbours? No design exists yet, so the 3D view starts from ten hypothetical buildings within the city's order (3–8 storeys) that can be moved, turned and resized. It shows shadows by date and time, direct-sun hours for 123 neighbours before and after, and, for each neighbour, the worst position of a single building that a search found. The adjacent Tartu Mill elevator and the silos and halls planned in DP-18-017 are part of the scene. A separate theme shows the mill's noise maps from that plan next to an independent 3D calculation; one of the four compared maps misses the agreement criterion and is reported as a warning. The interface is in Estonian. It is a screening view, not a sunlight or noise assessment.

[![3D view of the Lembitu 1b and Väike kaar 41 area with ten hypothetical buildings, planned silos and neighbour sunlight results](gallery/lembitu-insolatsioon-preview.png)](https://jaakla.github.io/openmapstack-samples/lembitu-insolatsioon/)

- [Open the dashboard](https://jaakla.github.io/openmapstack-samples/lembitu-insolatsioon/)
- [Method, limits, sources and reproducible pipeline](lembitu-insolatsioon/README.md)

## Publishing

The shared `Deploy GitHub Pages` workflow tests and builds the existing demos and verifies the prepared Idaringtee 21 publication on pull requests and pushes to `main`. Pushes to `main` publish the prepared browser assets under `detailplaneering/`, `pv-location/`, `toompea-3d/`, `battlefield-visibility/` and `tartu-school-walk/`; the [site root](https://jaakla.github.io/openmapstack-samples/) is a gallery linking these local demos and the external Cloudflare demos. Solar Atlas also runs browser interaction tests and rebuilds its canonical analysis and provenance from committed source snapshots.

Normal Pages builds use committed browser assets and skip raw Git LFS downloads. Toompea's original large LAZ survey files use Git LFS; full GIS recompilation requires `git lfs pull` and the numerical/desktop dependencies documented in that project. UAV visibility's raw acquisitions are excluded from normal git; its project documentation describes acquisition and full recompilation.

## OpenMapStack compatibility & reanalysis

[`samples.yaml`](samples.yaml) records each sample's creation skill version, upgrade status, compatibility tier (`canary` / `sentinel` / `external`), and reanalysis invariants. [`scripts/oms_compat.py`](scripts/oms_compat.py) and [`.github/workflows/oms-compat.yml`](.github/workflows/oms-compat.yml) run zero-token OpenMapStack CLI checks (`doctor`, `validate`, `verify --fast`, and optional `verify --rerun`) across all samples, updating [`compat/latest.json`](compat/latest.json) and the metadata badges in [`index.html`](index.html). For agent-driven surgical upgrades (`upgrade`) or greenfield evaluations (`comparable` with locked sources, or `full` with open source discovery), use [`scripts/reanalyze.py`](scripts/reanalyze.py) or [`.github/workflows/oms-reanalyze.yml`](.github/workflows/oms-reanalyze.yml). See [`docs/compat-and-reanalyze.md`](docs/compat-and-reanalyze.md) for usage.

## "Build this for my area" banner

The Tartu school walk, Solar Atlas, Tallinn tram options and Estonia satellite embeddings
pages load the
[OpenMapStack build banner](https://github.com/jaakla/openmapstack-skills/blob/main/docs/build-for-my-area.md):
a card at the top of the page that opens a form and writes a prompt for the visitor's own agent
and area. The Toompea atlas and the urban network audit have a prompt too, but the card would
cover their header controls, so they are not listed yet.
[shared/build-banner.mjs](shared/build-banner.mjs) adds the script line to the assembled
pages during the Pages build, so the committed dashboards and run records do not change. To
add a demo, first add its prompt to `site/build/prompts.json` in `openmapstack-skills`, then
list its folder in that file. The banner reports only "opened" and "copied" with the demo id
to the same PostHog project; it sends nothing the visitor types.

## Web analytics

Cloudflare Web Analytics is installed on the GitHub Pages gallery, Toompea atlas and UAV demo. All three use the `jaakla.github.io` site in the Cloudflare Web Analytics dashboard; filter by URL path to distinguish them. The beacon token in the HTML is a public tracking identifier, not an API credential. The separately hosted Cloudflare demos need their own snippets.
