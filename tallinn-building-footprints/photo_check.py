"""Blind photo review: the tool behind cross-check 1.

This script is NOT part of the canonical run. The pipeline draws the sample
(data/derived/photo-check-cases.csv) and counts the verdicts
(data/source/photo-check-verdicts.csv); this tool sits between the two.

  python photo_check.py sheets --out <folder>
      Fetches one crop of the 2025 orthophoto per case, draws ONLY the outline
      under review on it, shuffles the cases and writes contact sheets
      numbered 1..N. The class of a case is not on the sheet. The key that
      links the numbers to the cases goes to <folder>/key.json; the reviewer
      does not open it.

  python photo_check.py record --out <folder> --verdicts <file>
      Reads lines "<number> <verdict> [note]" written by the reviewer, checks
      that every case has one verdict from the fixed list, and writes
      data/source/photo-check-verdicts.csv keyed by case id.

  python photo_check.py crop --case etak:123456 --out <file.jpg>
      One crop with its outline, for a person who wants to check a verdict.

Verdicts (report.VERDICTS): building, building_other_shape, other_structure,
nothing, unclear.

Host: kaart.maaamet.ee (historical orthophoto WMS, layer of2025asulad).
"""

from __future__ import annotations

import argparse
import io
import json
import random
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
import shapely
from PIL import Image, ImageDraw, ImageFont

import report

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
CASES = ROOT / "data" / "derived" / "photo-check-cases.csv"
UA = {"User-Agent": "openmapstack-sample-photo-review/1.0"}
CROP_PX = 384
COLUMNS, ROWS = 4, 3
SHUFFLE_SEED = 20261230


def half_size(area_m2: float) -> float:
    """Half the side of the crop, in metres: the footprint takes about a third of the picture."""
    return float(round(max(20.0, area_m2 ** 0.5 * 1.6)))


def geometries(cases: pd.DataFrame) -> dict:
    """Source geometry (EPSG:3301) of every case, straight from the pinned snapshots."""
    etak = gpd.read_parquet(SOURCE / "etak-buildings-tallinn.parquet", columns=["etak_id", "geometry"])
    osm = gpd.read_parquet(SOURCE / "osm-buildings-tallinn.parquet", columns=["osm_type", "osm_id", "geometry"]).to_crs(3301)
    lookup = {f"etak:{i}": g for i, g in zip(etak["etak_id"], etak.geometry.values)}
    lookup.update({f"osm:{t[0]}{i}": g for t, i, g in zip(osm["osm_type"], osm["osm_id"], osm.geometry.values)})
    return {case: lookup[case] for case in cases["case_id"]}


def crop(geometry, x: float, y: float, half: float, size: int = CROP_PX) -> Image.Image:
    """The orthophoto around (x, y) with the outline drawn on it, north up."""
    for attempt in range(4):
        response = requests.get(report.photo_url(x, y, half, size * 2), headers=UA, timeout=120)
        if response.status_code == 200 and response.headers.get("content-type", "").startswith("image/"):
            break
        time.sleep(3 * (attempt + 1))
    else:
        raise SystemExit(f"orthophoto request failed at {x},{y}")
    image = Image.open(io.BytesIO(response.content)).convert("RGB")
    # The photo covers the box of the request, which is in whole metres; the outline is placed by that box.
    min_x, min_y, max_x, max_y = report.photo_box(x, y, half)
    scale_x, scale_y = image.width / (max_x - min_x), image.height / (max_y - min_y)
    draw = ImageDraw.Draw(image)
    parts = shapely.get_parts(geometry)
    for polygon in parts:
        for ring in [polygon.exterior, *polygon.interiors]:
            points = [((px - min_x) * scale_x, (max_y - py) * scale_y) for px, py in ring.coords]
            draw.line(points, fill=(0, 0, 0), width=7)
            draw.line(points, fill=(255, 235, 0), width=3)
    return image.resize((size, size), Image.LANCZOS)


def sheets(out: Path) -> None:
    cases = pd.read_csv(CASES)
    shapes = geometries(cases)
    order = list(range(len(cases)))
    random.Random(SHUFFLE_SEED).shuffle(order)
    out.mkdir(parents=True, exist_ok=True)
    key, images = {}, []
    for number, index in enumerate(order, start=1):
        row = cases.iloc[index]
        half = half_size(row["area_m2"])
        images.append(crop(shapes[row["case_id"]], row["x_3301"], row["y_3301"], half))
        key[str(number)] = {"case_id": row["case_id"], "sample_class": row["sample_class"], "half_m": half}
        time.sleep(0.15)
    font = ImageFont.load_default(size=16)
    per_sheet, label_h = COLUMNS * ROWS, 20
    for start in range(0, len(images), per_sheet):
        sheet = Image.new("RGB", (COLUMNS * CROP_PX, ROWS * (CROP_PX + label_h)), "white")
        draw = ImageDraw.Draw(sheet)
        for k, image in enumerate(images[start:start + per_sheet]):
            number = start + k + 1
            left, top = (k % COLUMNS) * CROP_PX, (k // COLUMNS) * (CROP_PX + label_h)
            sheet.paste(image, (left, top + label_h))
            draw.text((left + 4, top + 1), f"{number}   ({2 * key[str(number)]['half_m']:.0f} m wide)", fill="black", font=font)
            draw.rectangle([left, top, left + CROP_PX - 1, top + CROP_PX + label_h - 1], outline=(120, 120, 120))
        sheet.save(out / f"sheet-{start // per_sheet + 1:02d}.jpg", quality=88)
    (out / "key.json").write_text(json.dumps({"seed": SHUFFLE_SEED, "layer": report.PHOTO_LAYER, "cases": key}, indent=1), encoding="utf-8")
    print(f"{len(images)} cases on {-(-len(images) // per_sheet)} sheets in {out}")


def record(out: Path, verdict_file: Path) -> None:
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))["cases"]
    rows, seen = [], set()
    for line in verdict_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        number, verdict, *note = line.split(maxsplit=2)
        if number not in key or number in seen or verdict not in report.VERDICTS:
            raise SystemExit(f"bad line: {line!r}")
        seen.add(number)
        rows.append({"case_id": key[number]["case_id"], "verdict": verdict, "note": note[0] if note else ""})
    missing = sorted(set(key) - seen, key=int)
    if missing:
        raise SystemExit(f"no verdict for sheet numbers {missing}")
    table = pd.DataFrame(rows).sort_values("case_id").reset_index(drop=True)
    table.to_csv(SOURCE / "photo-check-verdicts.csv", index=False, lineterminator="\n")
    print(f"{len(table)} verdicts written")


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind photo review of the sampled cases.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("sheets", "record"):
        sub = commands.add_parser(name)
        sub.add_argument("--out", required=True, type=Path)
        if name == "record":
            sub.add_argument("--verdicts", required=True, type=Path)
    one = commands.add_parser("crop")
    one.add_argument("--case", required=True)
    one.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "sheets":
        sheets(args.out)
    elif args.command == "record":
        record(args.out, args.verdicts)
    else:
        cases = pd.read_csv(CASES)
        row = cases[cases["case_id"] == args.case].iloc[0]
        crop(geometries(cases[cases["case_id"] == args.case])[args.case], row["x_3301"], row["y_3301"],
             half_size(row["area_m2"]), 768).save(args.out, quality=90)


if __name__ == "__main__":
    main()
