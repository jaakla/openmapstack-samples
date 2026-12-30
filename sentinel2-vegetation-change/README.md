# Elva vegetation change, summer 2022 to summer 2025

**Question.** Where did vegetation cover in Elva municipality change between the summers of 2022 and 2025, and how many hectares were lost or gained?

<!-- generated:answer:start -->
**Answer.** On the 39,700 ha of land that could be compared, vegetation cover was **lost on 520 ha** and **gained on 757 ha**.
These figures depend on the threshold: one half-step stricter or looser gives 464 to 596 ha of loss and 591 to 984 ha of gain.
"Lost" means that the land was still clearly less green in summer 2025 than in summer 2022. It is not the area of forest felled: clearings of 2022 to 2024 that were green again by 2025 are not counted, and 140 ha of the loss is on peat fields and 69 ha on wetland (see [Cross-check](#cross-check)).
<!-- generated:answer:end -->

[Open the dashboard](https://jaakla.github.io/openmapstack-samples/sentinel2-vegetation-change/) · [Findings](findings.md) · [Validation report](validation/latest-report.json)

The run status is **warning**, because one of the three cross-check criteria is not met.

## Result

The figures in this section, in the answer above and in the cross-check table are written by `pipeline.py` from the run; they are not typed by hand.

<!-- generated:result:start -->
| | Hectares | Share of compared land |
| --- | ---: | ---: |
| Municipality (with its part of Lake Võrtsjärv) | 73,203 | |
| Arable land, masked | 27,837 | |
| Water, masked | 1,307 | |
| 10 m guard band beside arable land and water, masked | 3,573 | |
| Analysed land | 40,486 | |
| No data: fewer than 3 clear observations in a summer | 786 | |
| **Compared land** | **39,700** | 100 % |
| **Vegetation cover lost** | **520** | 1.3 % |
| **Vegetation cover gained** | **757** | 1.9 % |
| Net | +236 | |

Where the change is, by land cover of the Estonian Topographic Database:

| Land cover | Compared ha | Loss ha | Gain ha |
| --- | ---: | ---: | ---: |
| Forest | 27,073 | 259 | 404 |
| Shrub | 337 | 3 | 0 |
| Wetland | 4,715 | 69 | 33 |
| Open land (grassland and other open areas) | 4,438 | 35 | 94 |
| Peat field | 1,512 | 140 | 144 |
| Yard | 1,346 | 15 | 62 |
| Other and unmapped land | 279 | 1 | 20 |

261 ha of the loss (50 %) is on forest and shrub land, 140 ha (27 %) on peat extraction fields and 69 ha (13 %) on wetland.
Of the 404 ha gained on forest and shrub land, 247 ha lies where the Global Forest Change product dates a loss to 2022–2025 and 136 ha where it dates one to 2001–2021: clearings that were bare in summer 2022 and green again, with ground vegetation and young trees, in 2025.

### Threshold sensitivity

| k | Loss when NDVI falls by | Gain when NDVI rises by | Loss ha | Gain ha |
| ---: | ---: | ---: | ---: | ---: |
| 3.5 | 0.113 | 0.057 | 596 | 984 |
| **4.0** (accepted) | **0.125** | **0.069** | **520** | **757** |
| 4.5 | 0.137 | 0.082 | 464 | 591 |

The loss changes by −11 % and +14 % around the accepted value, the gain by −22 % and +30 %. The gain figure is the more fragile of the two.
<!-- generated:result:end -->

Most of the peat fields are in Väike-Rakke and Teilma villages; their bare and overgrown parts shift from year to year.
The table by settlement unit (85 rows) is [data/derived/change-by-settlement.csv](data/derived/change-by-settlement.csv).

## Area and years

- **Area: Elva municipality (Elva vald), Tartu county, 732 km².** It has forest with active felling, much farmland (38 % of the area), wetland, peat fields and a lake shore, so every trap of the method occurs. It lies inside one Sentinel-2 tile (35VME), so all scenes share one pixel grid. Two independent sources exist to check loss against.
- **Years: 2022 and 2025.** Both summers come after the Sentinel-2 processing baseline 04.00 of 25 January 2022, so no pair of scenes crosses the change of the reflectance offset. The forest loss product used for the cross-check covers loss up to 2025.
- **Season window: 1 June to 31 August** in both years.

## Method

1. **Grid.** A 10 m grid in EPSG:3301 (L-EST97) over the municipality, 2,640 × 4,620 cells. Every cell is 100 m². All areas are cell counts × 100 m²; nothing is measured in degrees.
2. **Farmland mask.** Arable land and water of the Estonian Topographic Database, and one cell beside them, are left out. A field is bare, green or yellow depending on the crop and the week, so its change is crop rotation, not a change of vegetation cover. The masked share is 38.0 % (arable), 1.8 % (water) and 4.9 % (guard band) of the municipality.
3. **Scenes.** Sentinel-2 Level-2A scenes are found through the Earth Search STAC catalogue, which needs no account or key. A scene is used when at least 60 % of the municipality is clear. Of these, the two clearest scenes of each calendar month on different dates are taken: six scenes for 2022, five for 2025 (August 2025 had one such scene).
4. **Reflectance.** Scale and offset are read from each scene's metadata, never from a constant in the code. Every scene here declares offset −0.1, and the catalogue marks it as already applied to the pixels (`earthsearch:boa_offset_applied`), so the pipeline applies scale 0.0001 and offset 0. Applying the declared offset again would be wrong; the tests cover both cases.
5. **Cloud mask.** An observation is clear when the scene classification layer says vegetation, not vegetated or water (classes 4, 5, 6), neither band is no data, and its NDVI is defined (see the low-reflectance rule below the list). Cloud, shadow, cirrus, saturated, dark, unclassified and snow pixels are masked.
6. **Index and composite.** NDVI = (B08 − B04) / (B08 + B04) at 10 m. The value of a summer is the highest NDVI among the clear observations of the pixel. A pixel needs at least 3 clear observations in each summer; otherwise it is **no data**, not "no change".
7. **Threshold.** The difference is NDVI 2025 − NDVI 2022. Its median over all compared cells is −0.028 and its robust standard deviation (1.4826 × median absolute deviation) is 0.024. Loss is a difference at or below median − 4 × that deviation (−0.125); gain is at or above median + 4 × it (+0.069). The value k = 4 was chosen on this reasoning, not from the result or the cross-check: at 4 deviations chance alone would mark about 1 ha of 40,000 ha, at 3 about 50 ha.
8. **Minimum mapped patch.** 0.25 ha: 25 cells that share sides. Smaller groups count as stable. Without this rule the loss would be 688 ha and the gain 1,153 ha.
9. **Tables.** Hectares by settlement unit, by land cover class, by threshold and by smallest patch.

**Low-reflectance rule.**
<!-- generated:clearobs:start -->
An observation counts as clear only when its NDVI is defined: a clear-class observation whose red + near infrared reflectance is below 0.01 is left out, because a ratio of two near-zero values is noise. In this run the rule leaves out 2,703 observations in 2022 and 1,098 observations in 2025 in the whole municipality, of which 2,703 observations in 2022 and 1,098 observations in 2025 are on masked water. On analysed land it leaves out 0 observations in 2022 and 0 observations in 2025, and 0 cells in 2022 and 0 cells in 2025 are no data only because of it. The rule is kept because without it a few water cells of the NDVI difference overview would hold noise instead of no data.
<!-- generated:clearobs:end -->

## Cross-check

<!-- generated:crosscheck:start -->
Two independent sources check the mapped loss on forest and shrub land (261 ha). The accepted differences were fixed before the comparison was run. No independent source was found for gain.

| Check | Accepted | Found | Result |
| --- | --- | --- | --- |
| Share of the mapped loss that lies on loss pixels of 2022–2025 of the Global Forest Change product (v1.13) | at least 70 % | 79 % | met |
| Total mapped loss against the total loss the product reports for 2023–2025 on the same cells (1,135 ha) | within ±30 % | −77 % | **not met** |
| Share of the mapped loss inside a forest notice for regeneration felling, clearing or sanitary felling, decided 2021-06-01 to 2025-08-31 | at least 75 % | 84 % | met |

The second row compares two totals: 261 ha is 23 % of 1,135 ha. It is not an overlap. The overlap is smaller: of the product's 1,135 ha of loss for 2023–2025, 205 ha (18.1 %) is mapped as loss here. By the product's loss year that share is 43 % for 2025, 14 % for 2024, under 1 % for 2023 and under 1 % for 2022.
<!-- generated:crosscheck:end -->

So the map is right about **where** it shows loss, and it shows far less loss than the forest loss product. The reasons, in order of weight:

- **Definitions.** The product counts tree cover removed. This map counts land that is still less green. A clearing grows grass, raspberry and young trees within one or two summers, and its summer NDVI returns close to that of forest. That is why the share mapped here falls so fast with the age of the loss.
- **Dates.** The product dates loss by calendar year. The two summers here bound a period from mid-2022 to mid-2025. Felling after August 2025 is in the product's year 2025 and cannot be in this map.
- **Pixel size.** The product's Landsat pixels are about 28 m × 15 m at this latitude; this map has 10 m cells.

The honest reading: **the total is the area still clearly less green in 2025 than in 2022. It is not the area felled, and it is not a bound on it.** Part of the loss is on peat fields and wetland, where nothing was felled. Only the loss on forest and shrub land can be read against felling, and it is far below the felled area: it is close to a count of the clearings of the last year only. To count felling over three years, compare each pair of following summers, or use an index with the shortwave infrared band (NBR or NDMI), which stays low for longer after a clearing.

## Limits

- **Regrown clearings are not counted** (above). This is the largest limit. The loss figure is not the area felled and not a lower bound of it.
- **Threshold.** The hectares move with the threshold, as the sensitivity table shows.
- **Mixed pixels at 10 m.** A pixel on a forest edge, road or shore mixes two covers, and scenes are aligned to within a few metres. Thin strips along edges can show as change. The 0.25 ha minimum patch and the guard band beside fields reduce this; they do not remove it.
- **Residual cloud.** The scene classification misses some thin cloud and shadow. The maximum composite and the minimum of three clear observations reduce the effect. In Elva town 37 % of the analysed land is no data, because the July and August scenes of 2025 were cloudy there.
- **Season window.** Both summers use 1 June to 31 August, but the clear scenes of 2025 fall mostly in June and early July, those of 2022 in all three months. Vegetation that greens late, such as reed beds and bogs, can differ for that reason alone. The median difference of all land is subtracted, which removes a shift that all land shares, not one that differs by land cover.
- **Grassland.** Meadows and pastures that the topographic database does not class as arable are analysed. A meadow mown or ploughed in one summer can show as loss.
- **Processing baselines.** The 2022 scenes have baseline 04.00, the 2025 scenes 05.11. Both carry the offset of January 2022; other differences between the baselines remain. Earth Search has no reprocessed (Collection 1) scenes for 2022 over this area.
- **Land cover date.** The mask is the topographic database of December 2026, not of 2022.
- **No error-adjusted areas.** The hectares are counts of mapped cells. No reference sample was collected, so there are no confidence intervals.

## Sources and licences

| Source | Used for | Licence |
| --- | --- | --- |
| [Sentinel-2 Level-2A](https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a), 11 scenes of tile 35VME, through Earth Search (Element 84) | Red and near infrared bands, scene classification | [Copernicus Sentinel data terms](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice): free, full and open. *Contains modified Copernicus Sentinel data 2022, 2025.* |
| Maa- ja Ruumiamet, [administrative and settlement units](https://geoportaal.maaamet.ee/est/ruumiandmed/haldus-ja-asustusjaotus-p119.html) (EHAK) | Municipality boundary, 85 settlement units | [Maa- ja Ruumiamet open data licence](https://geoportaal.maaamet.ee/avaandmete-litsents) (attribution) |
| Maa- ja Ruumiamet, [Estonian Topographic Database](https://geoportaal.maaamet.ee/est/ruumiandmed/eesti-topograafia-andmekogu-p79.html) (ETAK), nine land cover layers | Arable and water mask, forest and shrub land | Same licence |
| Hansen et al., [Global Forest Change 2000–2025 v1.13](https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/download.html), loss year | Cross-check only | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Hansen, M. C. et al. 2013. *Science* 342: 850–853. |
| Keskkonnaagentuur (Estonian Environment Agency), [forest register](https://keskkonnaportaal.ee/et/avaandmed/metsaregistri-andmestikud), current and archived forest notices | Cross-check only | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as stated in the register's open data catalogue. *Forest notices: Keskkonnaagentuur, forest register, 2026.* |

The scene ids, dates and clear shares are in [data/derived/scenes.csv](data/derived/scenes.csv). Every source has its retrieval time, request and SHA-256 in [project.yaml](project.yaml) and [data/source/acquisition.json](data/source/acquisition.json). The basemap of the page is OpenStreetMap data as Protomaps tiles from goplex.ee; it is a background only.

## Reproduce

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python pipeline.py                      # about 2 minutes with a warm cache
.venv/bin/python -m pytest tests -q               # index, masking, threshold, area arithmetic
.venv/bin/openmapstack validate project.yaml
.venv/bin/openmapstack verify project.yaml --rerun
```

**How a rerun gets the imagery.** The imagery is not in the repository: the windows of 11 scenes are about 600 MB. `data/source/sentinel2-scenes-2022.json` and `-2025.json` pin every scene instead: the STAC item id, the address of each band file, the pixel window, and the SHA-256 of the pixels of that window. `pipeline.py` reads only those windows from the cloud-optimised files with HTTP range requests and stops if a window does not match its hash. So a rerun needs network access to `sentinel-cogs.s3.us-west-2.amazonaws.com`, about 600 MB of disk and a few minutes. The windows are kept in `.cache/s2-windows/`, or in the folder named by `S2_WINDOW_CACHE`; a cached window is checked against the same hash. If the catalogue ever replaces a file, the run fails with a clear message and does not produce a different result.

All other sources are small files in `data/source/`. The land cover polygons are about 45 MB of GeoJSON as served, more than the whole sample should weigh, so the repository keeps them as a 10 m class grid; `acquisition.json` records each request, the number of features and the hash of every response. `python acquire.py` fetches and pins everything again. It then selects scenes by the same rule, and newer source snapshots can change the result.

`openmapstack validate --strict` exits with an error for this run. Its only finding is the warning status of the run, which comes from the cross-check criterion that is not met.

## Files

| Path | Content |
| --- | --- |
| `pipeline.py` | The analysis, step by step |
| `change.py` | Reflectance, masking, NDVI, composite, threshold, minimum patch and area arithmetic as pure functions |
| `imagery.py` | Reading pinned Sentinel-2 windows with a checked hash |
| `records.py` | Validation stage, findings, dashboard, run record |
| `acquire.py` | Fetching and pinning the sources |
| `tests/` | 27 tests on small fixtures |
| `data/derived/change-patches.geojson` | 975 loss and gain patches with area, NDVI in both years, land cover, settlement and cross-check shares (EPSG:4326) |
| `data/derived/change-status-10m.tif` | Class of every cell: stable, loss, gain, masked, no data (EPSG:3301) |
| `data/derived/ndvi-difference-20m.tif` | NDVI difference of all land, farmland included, as an overview (EPSG:3301) |
| `data/derived/*.csv` | Hectares by settlement unit, land cover, threshold and smallest patch; scenes; cross-check by loss year |
| `dashboard.html` | The page, self-contained except for the basemap |
