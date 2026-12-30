# Trial cell fixture

One square kilometre in Kristiine, Tallinn (EPSG:3301 easting 540000–541000, northing 6586000–6587000), with a
50 m margin. It is the data of the trial that was checked by hand while this sample was scoped. The tests in
`test_trial_cell.py`, and the pipeline's check `trial_cell_regression`, run the matching code on it and expect the
numbers of that trial: 841 core official buildings, 817 matched by OpenStreetMap, 824 by Overture.

| File | Rows | Source | State of | Licence and attribution |
|---|---:|---|---|---|
| `trial-cell-etak.parquet` | 935 | Estonian Topographic Database, layer `e_401_hoone_ka`, WFS of Maa- ja Ruumiamet | 25 December 2026 | Republic of Estonia Land and Spatial Development Board open data licence. Estonian Topographic Database: Republic of Estonia Land and Spatial Development Board, 25.12.2026 |
| `trial-cell-osm.parquet` | 1,062 | OpenStreetMap, Overpass API, objects with a `building` tag | 25 December 2026 | ODbL 1.0. © OpenStreetMap contributors |
| `trial-cell-overture.parquet` | 1,179 | Overture Maps buildings, release 2026-12-16.0 | 16 December 2026 | ODbL 1.0. © OpenStreetMap contributors, Overture Maps Foundation; includes Microsoft ML Buildings and Esri Community Maps |

Columns kept: the identifier, the type or `building` value, the date of the last geometry change (official map
only), the first source of the footprint (Overture only) and the geometry. Coordinates are as published:
EPSG:3301 for the official map, EPSG:4326 for the other two.

SHA-256:

```
fb57f9c09fd4e52b5f79b1ee938f85e50a3aee50b894da6648e2160a8bcb1d82  trial-cell-etak.parquet
c668cb937d3007a5341849aaa72a87b66e813796cd0e837837e3d8a046d0eaca  trial-cell-osm.parquet
8126eb70f32882980caa5aa65e9013164b801305fe3b8dae7d03319acfd0c971  trial-cell-overture.parquet
```
