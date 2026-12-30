# Tallinn building footprints: OpenStreetMap and Overture against the official map

**Question.** How up to date are the building footprints of OpenStreetMap and Overture in Tallinn, how much of
them comes from the official map, and where do they disagree with it today?

"Official map" here is the Estonian Topographic Database (ETAK) of Maa- ja Ruumiamet, the national mapping
agency. It is the reference, not the truth; the photo review below shows where it is wrong.

## Read this first: the data is not independent

Most of these footprints descend from the official map itself. So every share further down shows how closely
the two datasets **follow** the official map. None of them shows how accurate OpenStreetMap or Overture would
be on their own.

| Evidence, 55,260 OpenStreetMap buildings in Tallinn | Share |
|---|---:|
| Way id from the bulk import of 6–8 September 2008 | 58.6 % |
| Carries an official map id (`maaamet:ETAK`) | 80.3 % |
| Any official-data tag (the id, or a source tag that names Maa-amet or the address register) | 87.9 % |
| The 2008 import id or any official-data tag | **92.7 %** |
| Shape copied from today's official map: at least 90 % of vertices within 0.3 m of an official vertex | 23.4 % |

An official id or an address tag shows a link to official data, not that the shape was copied. The last row is
the direct evidence on shape; every vertex counts once, and by chance alone a vertex lands that close in
0.54 % of cases (measured by moving the vertices 3 m east). Heights are imported
too: 98.7 % of the OpenStreetMap heights that can be compared are within 0.5 m of the official height.

Overture release 2026-12-16.0 takes **93.8 %** of its 58,943 Tallinn buildings from
OpenStreetMap, 4.5 % from Microsoft ML Buildings and 1.7 % from Esri Community Maps. Of the Esri
footprints, 90 % are copies of the official map. Only the Microsoft part is independent of it.

## Answer (run of 30 December 2026)

| | OpenStreetMap | Overture |
|---|---:|---:|
| State of the data | 30 Dec 2026 | release of 16 Dec 2026, OpenStreetMap content of 28 Nov 2026 |
| Core official buildings (20 m² or more, standing, not planned) | 45,734 | 45,734 |
| **Matched** | **44,216 (96.68 %)** | **44,644 (97.62 %)** |
| Matched, by footprint area | 98.74 % | 98.82 % |
| Outdated shape: footprints are linked, but together cover less than half | 610 | 624 |
| Missing: no footprint is linked | 908 | 466 |
| Comparable footprints of the dataset | 47,490 | 49,923 |
| **Surplus**: no official building is linked | **2,930 (6.17 %)** | **4,644 (9.30 %)** |
| of which on something the official map records in another layer | 956 | 1,633 |
| … a canopy / a greenhouse / another structure / an underground building | 765 / 29 / 116 / 46 | 1,301 / 113 / 152 / 67 |
| Shape differs: official buildings are linked, but together cover less than half | 438 | 451 |

"Linked" has a fixed meaning here: two footprints overlap by at least 30 % of the smaller one and by at least
2 m². A missing building or a surplus footprint can still touch or slightly overlap something in the other
dataset; that overlap is below the rule.

**How up to date.** OpenStreetMap follows old official buildings well and recent changes poorly. Of the 2,105
core official buildings whose geometry changed in the 12 months before the snapshot it matches
**78.4 %**, and of the 3,402 changed in 24 months 84.0 %. Overture matches 82.1 % and 87.4 %.

| Official geometry last changed in | Core official buildings | Matched in OpenStreetMap | Matched in Overture |
|---|---:|---:|---:|
| 2020 or earlier | 23,514 | 98.4 % | 98.7 % |
| 2021 | 4,064 | 98.2 % | 98.9 % |
| 2022 | 6,588 | 97.8 % | 98.9 % |
| 2023 | 3,001 | 96.1 % | 97.9 % |
| 2024 | 5,167 | 94.7 % | 96.7 % |
| 2025 | 1,295 | 93.1 % | 95.9 % |
| 2026 | 2,105 | 78.4 % | 82.1 % |

The year is the last change of the official geometry, not the year of construction: a resurveyed old building
counts as changed. In the other direction, part of the surplus is old data: at 40 of the 87 surplus
footprints in the photo review there was nothing, or no building.

**The share depends on the threshold.** A building counts as matched when its partners cover at least half of
it. With 30 % the OpenStreetMap share is 97.72 %, with the accepted 50 % it is 96.68 %, with 70 % it is 93.41 %
(Overture: 98.68 / 97.62 / 94.30 %). The link threshold matters less; see `data/derived/sensitivity.csv`.

**Where.** By district, OpenStreetMap, weakest first:

| District | Core official buildings | Matched | Matched by area | Outdated shape | Missing | Surplus | Overture matched |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nõmme | 14,225 | 95.15 % | 97.84 % | 346 | 344 | 929 | 96.25 % |
| Haabersti | 5,382 | 96.51 % | 97.72 % | 44 | 144 | 341 | 97.86 % |
| Pirita | 6,511 | 97.17 % | 98.68 % | 79 | 105 | 397 | 97.94 % |
| Lasnamäe | 3,039 | 97.30 % | 99.42 % | 21 | 61 | 239 | 98.42 % |
| Mustamäe | 1,508 | 97.41 % | 98.76 % | 8 | 31 | 124 | 98.21 % |
| Kristiine | 4,664 | 97.66 % | 99.14 % | 45 | 64 | 224 | 98.18 % |
| Põhja-Tallinn | 4,690 | 97.70 % | 98.98 % | 25 | 83 | 375 | 98.57 % |
| Kesklinn | 5,715 | 97.94 % | 98.94 % | 42 | 76 | 301 | 98.58 % |

The worst 500 m cells with at least 20 core official buildings (the links open openstreetmap.org):

| # | Cell | District | Core official buildings | Matched in OpenStreetMap | Missing | Outdated shape | Matched in Overture |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | [E538500N6588000](https://www.openstreetmap.org/#map=17/59.43033/24.68274) | Haabersti | 57 | 82.5 % | 7 | 3 | 86.0 % |
| 2 | [E540000N6592000](https://www.openstreetmap.org/#map=17/59.46609/24.70991) | Põhja-Tallinn | 25 | 84.0 % | 3 | 1 | 92.0 % |
| 3 | [E547000N6588500](https://www.openstreetmap.org/#map=17/59.43395/24.8326) | Lasnamäe | 50 | 86.0 % | 6 | 1 | 98.0 % |
| 4 | [E546500N6590500](https://www.openstreetmap.org/#map=17/59.45196/24.82422) | Pirita | 36 | 86.1 % | 5 | 0 | 94.4 % |
| 5 | [E550500N6593000](https://www.openstreetmap.org/#map=17/59.47394/24.89532) | Pirita | 32 | 87.5 % | 3 | 1 | 93.8 % |
| 6 | [E536000N6584000](https://www.openstreetmap.org/#map=17/59.39465/24.63802) | Mustamäe | 26 | 88.5 % | 3 | 0 | 92.3 % |
| 7 | [E540500N6582500](https://www.openstreetmap.org/#map=17/59.38077/24.71694) | Nõmme | 212 | 89.2 % | 12 | 11 | 91.0 % |
| 8 | [E547500N6587000](https://www.openstreetmap.org/#map=17/59.42043/24.84107) | Lasnamäe | 37 | 89.2 % | 3 | 1 | 91.9 % |

`data/derived/worst-cells.csv` lists 20 cells; `data/derived/cells.geojson` has all 622, of which
427 have enough buildings for a share.

**What Overture adds to OpenStreetMap.** 3,679 footprints from other origins:

| Origin | Footprints | Median size | Comparable | Matched | Surplus | Matches alone an official building that OpenStreetMap does not match | Helps to match one | Shape copied from the official map |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Esri Community Maps | 1,004 | 21 m² | 548 | 511 | 35 | 376 | 4 | 90 % |
| Microsoft ML Buildings | 2,675 | 24 m² | 1,673 | 58 | 1,610 | 54 | 1 | 0 % |

"Alone" means that the footprints of that origin cover at least half of the official building by themselves;
"helps" means they are linked to it but reach the threshold only together with other Overture footprints.
Taken together, the additions match 430 of the 1,518 core official buildings that OpenStreetMap does not match
on their own and help with 5 more.

So Overture matches about one point more of the official map than OpenStreetMap, although its OpenStreetMap
content is a month older. That gain comes mostly from the Esri footprints, which are official shapes again.
The Microsoft footprints are small and almost all without a linked official building; that is why Overture's
surplus is higher.

**Position, heights, attributes, validity** (OpenStreetMap unless stated):

- Position can only be judged on shapes that are not copies of today's official map. For the 11,753 one-to-one pairs with a copied
  shape the median centroid offset is 0.00 m, which says nothing. For the other 27,167 pairs
  the median is **0.39 m**, the 90th percentile 1.41 m and the median overlap ratio (IoU) 0.876.
- 68.9 % have a height, **largely imported** (see above); 20.7 % have a number of floors;
  31.1 % have a use more specific than "building". Overture: 75.2 %, 19.3 % and 30.3 %.
- Invalid geometries: 0 in OpenStreetMap, 0 in Overture, 0 in the official map. Near-duplicate
  pairs (over 90 % overlap): 20, 22 and 0. Pairs that overlap by more than 2 m²: 28, 30 and 0.

`data/derived/district-summary.csv` has every one of these measures for every district and both datasets.

## Cross-checks

The run status is **warning**, because cross-check 1 is below its thresholds.

**1. Photo review: is the official map right where the datasets agree or disagree with it?** The pipeline drew
100 cases at random from each of three classes. One AI reader (Claude) judged each case on the 2025 orthophoto
of Maa- ja Ruumiamet, seeing only the outline under review and not the class. **No person has checked the
verdicts.** The question was the same for every case: what stands at this outline? A case agrees with the
official map when a building stands at an official building's outline, or when no building stands at a
footprint that only OpenStreetMap has. For the two shape classes the fit of the outline decides; the exact
table is `CONFIRMS` in `report.py`, written before the review.

| Class | Cases | Building | Building, outline does not fit | Other structure | Nothing | Unclear | Photo agrees with the official map | Required | Of the clear verdicts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Matched | 100 | 94 | 0 | 1 | 0 | 5 | **94** (94 %, 95 % interval 88–97 %) | 95 % | 98.9 % |
| Missing or outdated shape | 100 | 55 | 1 | 2 | 5 | 37 | **55** (55 %, 95 % interval 45–64 %) | 80 % | 87.3 % |
| Surplus or differing shape | 100 | 31 | 5 | 11 | 32 | 21 | **48** (48 %, 95 % interval 38–58 %) | 80 % | 60.8 % |

By the rule set before the review, an unclear case does not count as agreement, and all three classes are
below their thresholds. 63 of the 300 outlines could not be judged. The reader's notes name trees or shadow for
47 of them (the photo is of 10 to 19 May 2025, with leaves out); the others are cases such as a pale rectangle
that may be a shed or a glasshouse. Counting only the clear verdicts, the first two classes would be above their
thresholds and the third still far below.

The thresholds apply to the three sample classes. The third class mixes two results of the pipeline, so what
the review says about each must be read from the cases with that result:

| Pipeline result | Cases | Building | Building, outline does not fit | Other structure | Nothing | Unclear | Photo agrees with the official map |
|---|---:|---:|---:|---:|---:|---:|---:|
| Matched | 100 | 94 | 0 | 1 | 0 | 5 | 94 (94 %) |
| Missing | 66 | 36 | 0 | 0 | 2 | 28 | 36 (54 %) |
| Outdated shape | 34 | 19 | 1 | 2 | 3 | 9 | 19 (56 %) |
| Surplus | 87 | 27 | 0 | 8 | 32 | 20 | 40 (46 %) |
| Shape differs | 13 | 4 | 5 | 3 | 0 | 1 | 8 (62 %) |

What this means:

- Where OpenStreetMap matches the official map, a building stands there.
- Where OpenStreetMap has no linked footprint for an official building, the building is usually real when it
  can be seen at all, but 28 of the 66 missing cases could not be judged.
- Of the 87 sampled surplus footprints, **27** show a building that fits the OpenStreetMap outline, so
  the official map lacks it; 40 show nothing or no building; 0 show a building that the outline does not
  fit and 20 are unclear. So "surplus" is not the same as "error in OpenStreetMap".
- The 13 cases whose shape differs already overlap a linked official building; they say which outline
  fits better, not whether a building exists.

What the sample leaves out: official buildings whose geometry changed on or after 10 May 2025, the first flight
day, and OpenStreetMap footprints whose only version is that recent. An OpenStreetMap footprint that was edited
later stayed in. 5 of the 100 sampled were last edited after the flight; the snapshot does not say whether their
outline existed on that day (`changed_after_photo` in the case list).

Every case, with its verdict, a link to the same photo and a link to the map, is in
`data/derived/photo-check-cases.csv` and in the dashboard, for spot checks.

**2. Dwelling buildings against the 2021 census.** Reference buildings that the Building Register lists as
existing, with a dwelling as main use, against the residential buildings with dwellings of census table
RL21202. Tolerance ±5 % for the city and each district: **passed**.

| Area | Census 2021 | Reference | Difference |
|---|---:|---:|---:|
| Tallinn | 23,287 | 22,913 | -1.6 % |
| Haabersti | 3,336 | 3,232 | -3.1 % |
| Kesklinn | 2,631 | 2,652 | +0.8 % |
| Kristiine | 2,438 | 2,410 | -1.1 % |
| Lasnamäe | 875 | 886 | +1.3 % |
| Mustamäe | 544 | 555 | +2.0 % |
| Nõmme | 7,012 | 6,826 | -2.7 % |
| Pirita | 4,341 | 4,233 | -2.5 % |
| Põhja-Tallinn | 2,110 | 2,119 | +0.4 % |

The census is register based and five years older. This checks that the register join of the reference is
sound. It does not check the footprints, and no independent count of all buildings was found.

**Also checked in every run:** the official id that OpenStreetMap carries is independent of the geometry. Of the
43,785 footprints in Tallinn whose id exists in the official map today, 43,615 (99.6 %) are linked by the
geometric rule to the building the id names; 70 are linked to nothing and 100 only to other buildings.
Also, the matching code reproduces a hand-checked square kilometre (841 core official buildings, 817 matched by
OpenStreetMap, 824 by Overture).

## Open it

- **Dashboard:** `dashboard.html` (open the file, or serve the folder: `python -m http.server`). The origin of
  the data comes first. Dataset, count or area, and the cover threshold are live controls; a threshold other
  than the accepted 50 % is labelled as a sensitivity view. From zoom 13 the map draws every footprint that is
  not matched.
- **Findings:** `findings.md`.
- **Tables:** `data/derived/*.csv`. **Per building:** `data/derived/reference-buildings.parquet` and
  `data/derived/osm-buildings.parquet`, keyed by the source id. **Every footprint that is not matched, with its
  geometry:** `data/derived/disagreements.geojson`.

## Method

All geometry work is in EPSG:3301 (L-EST97). The rule is in `matching.py`, the scope rules in `classes.py`,
both with tests.

1. **Reference.** Official buildings (ETAK layer `e_401_hoone_ka`) from the national web service, cut to
   Tallinn plus 100 m, joined by `etak_id` to the national file that carries Building Register status and use.
   A building belongs to Tallinn, a district and a 500 m cell by its centroid.
2. **Core reference.** 20 m² or more; not a ruin, foundation or building under construction; not listed as
   planned or under construction in the register: 45,734 buildings. "Standing" follows the official map's
   building type, not the register: the 2 buildings that the register lists as demolished or being demolished are
   in the core set, because the official map still shows them. Reported apart: 2,876 under 20 m²
   (the official map's guide sets 16 m² as the lower limit for a building, so this is its own limit;
   OpenStreetMap matches 2,262),
   1,910 planned or under construction (1,874 matched) and 809 ruins, foundations and building sites
   (513 matched).
3. **Candidates.** Every OpenStreetMap way or multipolygon with a `building` tag, and every Overture building.
   A footprint counts as surplus only if it is 20 m² or more, is not tagged as a greenhouse, roof, ruin,
   building site, carport, container, kiosk, tent or shelter, and is not underground.
4. **Link.** Two footprints are linked when they overlap by at least 30 % of the smaller one and by at least
   2 m². The smaller one is the measure so that annexes and terrace houses link; 30 % ignores slivers along
   shared walls.
5. **Group.** Linked footprints form groups: one to one, one to many, many to one, many to many. A terrace drawn
   as one polygon in one dataset and as ten in the other is one group, not ten errors.
6. **Class.** An official building is *matched* when its linked partners together cover at least 50 % of it
   (their union: a part covered by two partners counts once), has an *outdated shape* when linked but covered
   less, and is *missing* when nothing is linked. The mirror rule gives *matched*, *shape differs* and
   *surplus* for the candidates. Surplus that is linked to something in the official map's other two structure
   layers (`e_403`: canopies, greenhouses, other structures; `e_404`: underground buildings) is counted
   separately, by kind.
7. **Origin.** A shape counts as copied when at least 90 % of its vertices lie within 0.3 m of an official
   vertex; each vertex counts once. The 2008 import is recognised by its way ids (26.70–26.93 million), as described on the
   [OpenStreetMap wiki](https://wiki.openstreetmap.org/wiki/Maa-amet_building_geometry_update).
8. **Offset.** Centroid distance and overlap ratio for one-to-one groups, separately for copied and other shapes.
9. **Reporting.** By district and by 500 m cell, by count and by area. Cells with fewer than 20 core official
   buildings get no share and are grey on the map.

## Limits

- **Not independent.** See the first section. A matched share near 97 % is partly built in: the official map
  is where most of these footprints came from, and it is the list mappers work from.
- **The official map has a date and errors.** Its newest geometry in Tallinn is of 11 December 2026, and most
  shapes are years old. The photo review found official buildings that do not stand and standing buildings it
  lacks. Its mapping guide (2016 edition) sets 16 m² as the lower limit for a building, although the snapshot
  holds 1,464 smaller ones in Tallinn; it puts canopies and greenhouses (only above 100 m²) in
  other layers and leaves out temporary and movable structures.
- **Different dates.** The official map and OpenStreetMap are of the same day. Overture's release is 14 days
  older and the OpenStreetMap content inside it 32 days older, so Overture is not compared like for like.
- **Sheds, greenhouses, construction.** Buildings under 20 m² are outside the core set. A glasshouse or shed
  that is tagged plainly as `building=yes` and that the official map does not record counts as surplus,
  although nobody is wrong. Buildings under construction are left out on both sides as far as the tags and the
  register say so.
- **Register gaps.** 17,773 official buildings in Tallinn have no register status (mostly ancillary buildings), and
  1,265 of the snapshot are not in the national combined file at all. A building without a status is treated
  like any other: 14,273 of them are in the core set, the others are left out by size or type.
- **Overture's class is sometimes empty** where its OpenStreetMap source is tagged as a ruin, building site or
  similar. 192 objects of the same version are left out of the comparable set for OpenStreetMap but counted for
  Overture, 52 of them as surplus. So a small part of the difference between the two surplus counts is this.
- **The photo review** is the work of one AI reader, on a photo with leaves on the trees, and nobody has
  checked it. Official buildings changed since the first flight day were left out of the sample, so the review
  says nothing about the newest official buildings. For OpenStreetMap only footprints whose single version is
  that recent were left out; 5 sampled footprints were edited after the flight.
- **The outlines on the review sheets were slightly displaced.** The photo was requested for a box rounded to
  whole metres and the outline was drawn at its exact coordinates. That put the outline up to 0.71 m off the
  photo, and more than 0.3 m off in 228 of the 300 cases (36 of the 47 cases where the fit of the outline
  decides). Whether a building stands is hardly affected by that; the judgement of outline fit can be. The
  committed verdicts were made on those sheets and were not redone; `photo_check.py` now places the outline by
  the rounded box.
- **Per-building tables have no geometry.** To stay small, `reference-buildings.parquet` and
  `osm-buildings.parquet` carry the source id and the results; the shapes are in `data/source/`.
- **Licences.** Outputs that hold OpenStreetMap or Overture footprints, or results derived from them, are
  published under ODbL 1.0, with the official map's attribution and date kept; the census comparison is
  CC BY-SA 4.0. Every output's licence is listed below and in `project.yaml`. This is a reading of the
  licences, not legal advice.

## Rerun

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python pipeline.py                 # about 20 s, under 1 GB of memory
.venv/bin/python -m pytest tests             # matching rule, grouping, class rules, trial cell
.venv/bin/openmapstack validate project.yaml
.venv/bin/openmapstack verify project.yaml --rerun
```

`pipeline.py` reads only `data/source/` (and the trial-cell fixture for its regression check) and writes
everything else. Committed run: `run-20261230-142047`, status
**warning** (photo_review_confirms_official_map). With OpenMapStack 0.7.0, `validate` reports no failure and one
warning, which is that status; `validate --strict` therefore exits with an error by design. `verify --rerun`
rebuilds the project in a clean folder and compares every output.

`acquire.py` shows how the snapshots were pulled and records every request in `data/source/acquisition.json`.
Running it again fetches today's official map, so the result will differ; OpenStreetMap is asked for a fixed
date and Overture for a fixed release. Three downloads are larger than what is committed. The committed files
are the part that touches Tallinn plus 100 m, and the record keeps the hash of each full download:

| Full download | Size | SHA-256 |
|---|---:|---|
| `etak_ehr_hooned_gpkg.zip`, national file of 28 Dec 2026 | 143.5 MB | `cd77a6c1b5a42d160ac21bf82cab899c20bf01295f085d74709f717f1631c35a` |
| Overture buildings in the bounding box of Tallinn, release 2026-12-16.0 | 10.8 MB | `8a37b83e20ee682b5ff3c70159fd50c932b7a9a2c820fb78376b05918a5cfded` |
| Nine Overpass responses for 30 Dec 2026 00:00 UTC | not kept | listed in `acquisition.json` |

**To spot-check the photo review:** open `data/derived/photo-check-cases.csv`, pick cases, open `photo_url`
(the same 2025 orthophoto, without the outline) and `osm_map_url`. `python photo_check.py crop --case etak:<id>
--out case.jpg` draws one case as the reader saw it. `photo_check.py sheets` rebuilds the shuffled contact
sheets, and `photo_check.py record` turns a list of verdicts into `data/source/photo-check-verdicts.csv`
(SHA-256 `db63b0207f7b…`), which the pipeline then counts.

## Files

| Path | What |
|---|---|
| `project.yaml` | Question, assumptions, sources with hashes, steps, outputs, validation, presentation, run |
| `acquire.py` | Pulls the source snapshots (not part of the run) |
| `pipeline.py`, `matching.py`, `classes.py`, `report.py` | The run: load, match, count, check, write |
| `photo_check.py` | Tool for the blind photo review (not part of the run) |
| `dashboard.template.html`, `vendor/` | Page template and MapLibre GL JS 5.6.0 |
| `tests/` | Tests and the trial-cell fixture (`tests/fixtures/README.md`) |
| `data/source/` | Pinned inputs and `acquisition.json` |
| `data/derived/` | Outputs |
| `dashboard.html`, `findings.md`, `delivery/`, `validation/`, `runs/` | Page, findings, evidence, report, run record |

## Sources and attribution

| Source | State | File in `data/source/` | Rows | SHA-256 | Licence |
|---|---|---|---:|---|---|
| Administrative and settlement units (EHAK), the 8 city districts | 30 Dec 2026 | `tallinn-districts.parquet` | 8 | `414fea477449…` | Maa- ja Ruumiamet open data licence |
| Estonian Topographic Database (ETAK), buildings `e_401_hoone_ka`: the official map | 30 Dec 2026 (newest geometry 11 Dec 2026) | `etak-buildings-tallinn.parquet` | 52,448 | `9059c0d4ff80…` | Maa- ja Ruumiamet open data licence |
| ETAK other structures and underground buildings, `e_403`, `e_404` | 30 Dec 2026 | `etak-other-structures-tallinn.parquet` | 10,911 | `0f7852a2797b…` | Maa- ja Ruumiamet open data licence |
| ETAK buildings with Building Register attributes (status, main use), national file | file of 28 Dec 2026 | `ehr-attributes-tallinn.parquet` | 51,183 | `6f90dc780115…` | Maa- ja Ruumiamet open data licence |
| OpenStreetMap objects with a `building` tag, Overpass API | 30 Dec 2026 00:00 UTC | `osm-buildings-tallinn.parquet` | 56,586 | `a22a2096f7be…` | ODbL 1.0, © OpenStreetMap contributors |
| Overture Maps buildings, release 2026-12-16.0 | release of 16 Dec 2026; OpenStreetMap content of 28 Nov 2026 | `overture-buildings-tallinn.parquet` | 60,360 | `4e3d300cffd5…` | ODbL 1.0 (Esri Community Maps part CC BY 4.0) |
| Statistics Estonia, census 2021, table RL21202 | 31 Dec 2021 | `census-2021-rl21202-tallinn.json` | 45 | `5d9e7f934087…` | CC BY-SA 4.0 |
| Photo review verdicts (this project), on the orthophoto of Maa- ja Ruumiamet, WMS layer `of2025asulad` | photo of 10–19 May 2025 | `photo-check-verdicts.csv` | 300 | `db63b0207f7b…` | CC BY 4.0; orthophoto under the Maa- ja Ruumiamet open data licence |

The OpenStreetMap snapshot keeps only the tags the analysis reads: `building`, `height`, `building:levels`, `maaamet:ETAK`, `maaamet:orig_tunnus`, `source`, `source:addr`, `source:geometry`, `amenity`, `location`, `layer`.
Every other tag is dropped when the snapshot is made, so it holds no names, contact details, operators or
architects; the name and id of the last editor and the changeset id are not stored either. The Overture
snapshot holds ids, origin, height, floors, class and geometry, and no names.

The flight dates of the orthophoto come from the download index of the national orthophoto, for the 16 map
sheets that hold a reviewed case; the WMS layer itself states no date.

Attribution:

- Estonian Topographic Database, administrative and settlement units, ETAK buildings with Building Register
  attributes: Republic of Estonia Land and Spatial Development Board, 30.12.2026
  ([open data licence](https://geoportaal.maaruum.ee/opendata-licence)).
- Orthophoto 10.05.2025–19.05.2025, Republic of Estonia Land and Spatial Development Board.
- © OpenStreetMap contributors ([ODbL](https://www.openstreetmap.org/copyright)).
- Overture Maps Foundation, release 2026-12-16.0; includes Microsoft ML Buildings and Esri Community Maps
  ([attribution](https://docs.overturemaps.org/attribution/)).
- Source: Statistics Estonia, table RL21202.
- Basemap of the dashboard: © OpenStreetMap contributors, Protomaps tiles by goplex.ee.

Licence of each output:

| Output | Licence and attribution |
|---|---|
| `data/derived/reference-buildings.parquet` | Official attributes: Republic of Estonia Land and Spatial Development Board open data licence (Estonian Topographic Database, 30.12.2026). Result columns: ODbL 1.0, because they are derived from OpenStreetMap and Overture |
| `data/derived/osm-buildings.parquet` | ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors) matched against the Estonian Topographic Database (Republic of Estonia Land and Spatial Development Board, 30.12.2026) |
| `data/derived/overture-additions.parquet` | ODbL 1.0; Overture Maps Foundation release 2026-12-16.0 (Microsoft ML Buildings ODbL, Esri Community Maps CC BY 4.0), matched against the Estonian Topographic Database (Republic of Estonia Land and Spatial Development Board, 30.12.2026) |
| `data/derived/disagreements.geojson` | ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors) and Overture Maps data (Overture Maps Foundation, release 2026-12-16.0; includes Microsoft ML Buildings, ODbL, and Esri Community Maps, CC BY 4.0), matched against the Estonian Topographic Database (Republic of Estonia Land and Spatial Development Board, 30.12.2026); official footprints under the Land and Spatial Development Board open data licence |
| `data/derived/cells.geojson` | ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors) and Overture Maps data (Overture Maps Foundation, release 2026-12-16.0; includes Microsoft ML Buildings, ODbL, and Esri Community Maps, CC BY 4.0), matched against the Estonian Topographic Database (Republic of Estonia Land and Spatial Development Board, 30.12.2026) |
| `data/derived/districts.geojson` | ODbL 1.0; contains OpenStreetMap data (© OpenStreetMap contributors) matched against the Estonian Topographic Database (Republic of Estonia Land and Spatial Development Board, 30.12.2026); district boundaries: administrative and settlement units, same licensor |
| `data/derived/city-summary.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/district-summary.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/worst-cells.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/sensitivity.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/lag-by-year.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/origin.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/overture-additions.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/validity.csv` | ODbL 1.0. Figures derived from OpenStreetMap (© OpenStreetMap contributors) and Overture Maps (Overture Maps Foundation, release 2026-12-16.0), matched against the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026 |
| `data/derived/photo-check-summary.csv` | ODbL 1.0 for the case list and results, which are derived from OpenStreetMap (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of Estonia Land and Spatial Development Board |
| `data/derived/photo-check-by-result.csv` | ODbL 1.0 for the case list and results, which are derived from OpenStreetMap (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of Estonia Land and Spatial Development Board |
| `data/derived/photo-check-cases.csv` | ODbL 1.0 for the case list and results, which are derived from OpenStreetMap (© OpenStreetMap contributors) and the Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 30.12.2026. Verdicts: this project, CC BY 4.0. Judged on Orthophoto 10.05.2025–19.05.2025, Republic of Estonia Land and Spatial Development Board |
| `data/derived/census-check.csv` | CC BY-SA 4.0. Contains counts of Statistics Estonia, census 2021, table RL21202 (Source: Statistics Estonia). Reference counts from ETAK buildings with Building Register attributes: Republic of Estonia Land and Spatial Development Board, 28.12.2026 |
| `dashboard.html` | No separate licence for the text. The figures and data it holds are under the licences of the outputs they come from: ODbL 1.0, and CC BY-SA 4.0 for the census comparison; attribution as stated there. MapLibre GL JS: BSD 3-Clause (vendor/LICENSE.txt) |
| `delivery/dashboard-evidence.json` | No separate licence for the text. The figures and data it holds are under the licences of the outputs they come from: ODbL 1.0, and CC BY-SA 4.0 for the census comparison; attribution as stated there |
| `findings.md` | No separate licence for the text. The figures and data it holds are under the licences of the outputs they come from: ODbL 1.0, and CC BY-SA 4.0 for the census comparison; attribution as stated there |

Made with AI using the free [OpenMapStack](https://github.com/jaakla/openmapstack-skills) toolkit (CLI 0.7.0).
