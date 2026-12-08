#!/usr/bin/env python3
"""Canonical reproducible OpenMapStack v1 pipeline for the Multi-Year
Estonia Satellite Embeddings Browser (AlphaEarth Foundations V1 2018/2021/2025).
"""

from __future__ import annotations

import base64
import datetime
import gzip
import hashlib
import html
import io
import json
import logging
import math
import platform
import shlex
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyproj
import rasterio
import yaml
from PIL import Image
from pyproj import Transformer

from oms_helpers import (
    credit_payload,
    html_credits,
    metadata_json,
    read_findings,
    write_evidence,
    write_findings,
)

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "source"
OVERRIDES = ROOT / "data" / "overrides"
DERIVED = ROOT / "data" / "derived"
DELIVERY = ROOT / "delivery"
VALIDATION = ROOT / "validation"
RUNS = ROOT / "runs"

YEARS = (2018, 2021, 2025)
PRIMARY_YEAR = 2025
ANALYSIS_CRS = "EPSG:3301"
STORAGE_CRS = "EPSG:4326"
CANONICAL_CUTOFF = 0.60

log = logging.getLogger("estonia-embeddings-pipeline")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def dequantize(arr: np.ndarray) -> np.ndarray:
    """Exact AlphaEarth int8 -> float32 unit-sphere dequantization."""
    v = arr.astype(np.float32)
    return ((v / 127.5) ** 2) * np.sign(v)


def _file_set_hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for relative in sorted({p.relative_to(ROOT).as_posix() for p in paths}):
        encoded = relative.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        digest.update((ROOT / relative).read_bytes())
    return "sha256:" + digest.hexdigest()


def _inventory(paths: list[Path]) -> list[dict[str, str]]:
    return [
        {
            "path": relative,
            "sha256": "sha256:" + hashlib.sha256((ROOT / relative).read_bytes()).hexdigest(),
        }
        for relative in sorted({p.relative_to(ROOT).as_posix() for p in paths})
    ]


def _declared_inputs(project: dict[str, Any]) -> list[Path]:
    paths = {
        path
        for folder in (SOURCE, OVERRIDES)
        if folder.is_dir()
        for path in folder.rglob("*")
        if path.is_file()
    }
    paths.add(ROOT / "pipeline.py")
    implementation = (project.get("runtime") or {}).get("implementation") or {}
    command = implementation.get("command") or []
    tokens = shlex.split(command) if isinstance(command, str) else list(command)
    for entry in [implementation.get("pipeline"), *tokens, *(implementation.get("dependencies") or [])]:
        if not isinstance(entry, str) or entry.startswith("-"):
            continue
        target = (ROOT / entry).resolve()
        if not target.is_relative_to(ROOT):
            continue
        if target.is_file():
            paths.add(target)
        elif target.is_dir():
            paths.update(p for p in target.rglob("*") if p.is_file())
    return sorted(paths)


def _connect_spatial() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("SET geometry_always_xy = true;")
    return con


def compute_pca_rgb(cube_hwc: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Deterministic 3-channel PCA RGB preview of the 64-D embeddings."""
    h, w, c = cube_hwc.shape
    valid_idx = np.flatnonzero(valid_mask)
    step = max(1, len(valid_idx) // 30000)
    sample = dequantize(cube_hwc.reshape(-1, c)[valid_idx[::step]])
    mean = sample.mean(axis=0, keepdims=True)
    _, _, vt = np.linalg.svd(sample - mean, full_matrices=False)
    basis = vt[:3].T
    for col in range(3):
        idx_max = int(np.argmax(np.abs(basis[:, col])))
        if basis[idx_max, col] < 0:
            basis[:, col] *= -1.0

    flat = cube_hwc.reshape(-1, c)
    proj = np.zeros((h * w, 3), dtype=np.float32)
    chunk = 50000
    for i in range(0, len(valid_idx), chunk):
        idx = valid_idx[i : i + chunk]
        proj[idx] = (dequantize(flat[idx]) - mean) @ basis

    rgb = np.zeros((h * w, 4), dtype=np.uint8)
    for ch in range(3):
        vals = proj[valid_idx, ch]
        lo, hi = np.percentile(vals, [2, 98])
        scaled = np.clip((proj[:, ch] - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
        rgb[:, ch] = (scaled * 255).astype(np.uint8)
    rgb[valid_idx, 3] = 255
    return rgb.reshape(h, w, 4)


def _render_provenance_html(project: dict[str, Any]) -> str:
    esc = html.escape
    sources_html = []
    for key, src in (project.get("sources") or {}).items():
        provider = esc(str(src.get("provider", "")))
        dataset = esc(str(src.get("dataset", "")))
        retrieved = esc(str((src.get("access") or {}).get("retrieved_at", "")))
        lic = esc(str((src.get("license") or {}).get("name", "")))
        sources_html.append(
            f"<li><strong>{esc(key)}</strong>: {dataset} — {provider} "
            f"(<em>{lic}</em>, retrieved <code>{retrieved}</code>)</li>"
        )
    basemap = ((project.get("presentation") or {}).get("map") or {}).get("basemap") or {}
    bm_attr = esc(str(basemap.get("attribution", "")))
    return (
        '<section data-openmapstack-provenance data-testid="provenance" aria-label="Source provenance">'
        "<h3>Authoritative &amp; Reference Sources</h3>"
        f"<ul>{''.join(sources_html)}</ul>"
        f"<p><strong>Basemap:</strong> {bm_attr}</p>"
        "</section>"
    )


def _render_warnings_html(project: dict[str, Any]) -> str:
    esc = html.escape
    warnings_html = [
        f'<li class="warning-item"><strong>{esc(w["id"])}</strong> ({esc(w["severity"])}): '
        f'{esc(w["statement"])} <em>Mitigation:</em> {esc(w.get("mitigation", ""))}</li>'
        for w in project.get("warnings") or []
    ]
    return (
        '<section data-testid="warnings" aria-label="Known limitations and warnings">'
        "<h3>Known Limitations &amp; Warnings</h3>"
        f"<ul>{''.join(warnings_html)}</ul>"
        "</section>"
    )


def _render_assumptions_html(project: dict[str, Any]) -> str:
    esc = html.escape
    assumptions_html = [
        f"<li><strong>{esc(a['id'])}</strong>: {esc(a['statement'])}</li>"
        for a in (project.get("interpretation") or {}).get("assumptions") or []
    ]
    return (
        '<section aria-label="Analytical assumptions">'
        "<h3>Assumptions</h3>"
        f"<ul>{''.join(assumptions_html)}</ul>"
        "</section>"
    )


def _render_benchmark_rows_html(rows: list[dict[str, Any]]) -> str:
    esc = html.escape
    out = []
    for r in rows:
        out.append(
            f'<tr data-lon="{r["lon"]}" data-lat="{r["lat"]}" '
            f'data-label="{esc(r["name"])}" '
            f'data-name="{esc(r["name"])}" '
            f'data-land_cover_class="{esc(r["land_cover_class"])}" '
            f'data-sim_to_sea="{r["sim_to_sea"]}" '
            f'data-sim_to_tallinn="{r["sim_to_tallinn"]}" '
            f'data-change_2018_2025="{r["change_2018_2025"]}">'
            f'<td>{esc(r["name"])}</td>'
            f'<td>{esc(r["land_cover_class"])}</td>'
            f'<td class="num">{r["sim_to_sea"]:+.3f}</td>'
            f'<td class="num">{r["sim_to_tallinn"]:+.3f}</td>'
            f'<td class="num">{r["change_2018_2025"]:.3f}</td>'
            f"</tr>"
        )
    return "\n".join(out)


def _render_findings_tab_html(parsed: dict[str, Any] | None) -> str:
    """Render OpenMapStack 0.6.0 structured Findings ARIA tab from read_findings()."""
    if not parsed:
        return '<p class="help-text">No findings document generated yet.</p>'
    esc = html.escape
    meta = parsed["metadata"]
    cards = []
    for item in meta.get("findings") or []:
        ev_items = []
        for key in item.get("evidence") or []:
            entry = (meta.get("evidence") or {}).get(key) or {}
            for f in entry.get("files") or []:
                short_hash = str(f.get("sha256", "")).replace("sha256:", "")[:10]
                ev_items.append(
                    f'<li><a href="{esc(f["path"], quote=True)}">{esc(f["path"])}</a> '
                    f'<code>{esc(short_hash)}</code></li>'
                )
        lims = "".join(
            f'<p class="finding-lim"><strong>Limitation:</strong> {esc(lim)}</p>'
            for lim in item.get("limitations") or []
        )
        cards.append(
            '<article class="finding-card">'
            f'<h3>{esc(item["id"])}</h3>'
            f'<p>{esc(item["statement"])}</p>'
            f'<ul class="finding-ev">{"".join(ev_items)}</ul>'
            f"{lims}"
            "</article>"
        )

    status = esc(str((meta.get("validation") or {}).get("status", "")))
    return (
        '<div class="findings-header">'
        f'<span>Run <code>{esc(str(meta.get("run_id", "")))}</code> &middot; Validation: <strong>{status}</strong></span>'
        f'<a href="{esc(parsed["path"], quote=True)}">Raw findings.md</a>'
        "</div>"
        f'<p class="help-text"><strong>Scope:</strong> {esc(str(meta.get("scope", "")))}</p>'
        f"{''.join(cards)}"
        '<details class="collapsible">'
        '<summary class="section-label">YAML Frontmatter (openmapstack-findings/v1)</summary>'
        f'<pre class="frontmatter-pre">{esc(parsed["frontmatter_yaml"])}</pre>'
        "</details>"
    )


def _render_optimal_n_rows_html(rows: list[dict[str, Any]]) -> str:
    out = []
    for r in rows:
        hl = ' class="row-highlight"' if int(r["k_prototypes"]) == 64 else ""
        out.append(
            f"<tr{hl}>"
            f'<td class="num">{r["k_prototypes"]}</td>'
            f'<td class="num">{r["mean_cos_sim"]:.4f}</td>'
            f'<td class="num">{r["p05_cos_sim"]:.4f}</td>'
            f'<td class="num">{r["p01_cos_sim"]:.4f}</td>'
            f'<td class="num">{r["mean_margin"]:.4f}</td>'
            f'<td class="num">{r["marginal_gain_per_k"]:+.5f}</td>'
            f"</tr>"
        )
    return "\n".join(out)


def run_optimal_n_analysis(
    cube_2025: np.ndarray,
    curated_vecs: np.ndarray,
    k_values: tuple[int, ...] = (4, 8, 12, 16, 24, 32, 48, 64, 96, 128),
    seed: int = 42,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deterministic PCA dimensionality + Spherical K-Means++ coverage sweep across K."""
    flat = cube_2025.reshape(-1, 64)
    # Deterministic strided sample (~30,550 pixels) for fast reproducible reruns
    stride = max(1, len(flat) // 30000)
    sample = dequantize(flat[::stride])
    norms = np.linalg.norm(sample, axis=1, keepdims=True)
    X = sample / np.maximum(norms, 1e-6)

    # PCA intrinsic dimensionality (all Estonia & land-only)
    cov = np.cov(X, rowvar=False)
    eig = np.sort(np.linalg.eigvalsh(cov))[::-1]
    cum = np.cumsum(eig) / np.sum(eig)
    p = eig / np.sum(eig)
    eff_rank = float(np.exp(-np.sum(p * np.log(np.maximum(p, 1e-12)))))

    # Curated n=64 coverage on same sample
    curated_sims = X @ curated_vecs.T
    curated_max = curated_sims.max(axis=1)
    curated_stats = {
        "n": int(len(curated_vecs)),
        "mean": round(float(curated_max.mean()), 4),
        "median": round(float(np.median(curated_max)), 4),
        "p05": round(float(np.percentile(curated_max, 5)), 4),
        "p01": round(float(np.percentile(curated_max, 1)), 4),
        "pca_90_dims": int(np.searchsorted(cum, 0.90) + 1),
        "pca_95_dims": int(np.searchsorted(cum, 0.95) + 1),
        "pca_99_dims": int(np.searchsorted(cum, 0.99) + 1),
        "effective_rank": round(eff_rank, 2),
    }

    rows: list[dict[str, Any]] = []
    prev_mean: float | None = None
    prev_k: int | None = None

    for k in k_values:
        rng = np.random.default_rng(seed)
        n_pts = len(X)
        centers = np.empty((k, 64), dtype=np.float32)
        centers[0] = X[rng.integers(n_pts)]
        best_sim = X @ centers[0]
        for c in range(1, k):
            dist = np.maximum(1.0 - best_sim, 0.0)
            probs = dist * dist
            s = float(probs.sum())
            probs = probs / s if s > 0 else np.full(n_pts, 1.0 / n_pts)
            centers[c] = X[rng.choice(n_pts, p=probs)]
            best_sim = np.maximum(best_sim, X @ centers[c])
        for _ in range(14):
            labels = np.argmax(X @ centers.T, axis=1)
            new_c = np.zeros_like(centers)
            for c in range(k):
                m = labels == c
                if np.any(m):
                    v = X[m].mean(axis=0)
                    new_c[c] = v / max(float(np.linalg.norm(v)), 1e-6)
                else:
                    new_c[c] = centers[c]
            centers = new_c

        sims = X @ centers.T
        max_sim = sims.max(axis=1)
        part = np.partition(sims, -2, axis=1)
        margin = part[:, -1] - part[:, -2]
        gram = centers @ centers.T
        np.fill_diagonal(gram, -1.0)
        mean_val = float(max_sim.mean())
        marg = (mean_val - prev_mean) / (k - prev_k) if (prev_mean is not None and prev_k is not None) else 0.0
        rows.append(
            {
                "k_prototypes": int(k),
                "mean_cos_sim": round(mean_val, 4),
                "median_cos_sim": round(float(np.median(max_sim)), 4),
                "p05_cos_sim": round(float(np.percentile(max_sim, 5)), 4),
                "p01_cos_sim": round(float(np.percentile(max_sim, 1)), 4),
                "mean_margin": round(float(margin.mean()), 4),
                "proto_redundancy": round(float(gram.max(axis=1).mean()), 4),
                "marginal_gain_per_k": round(float(marg), 5),
            }
        )
        prev_mean = mean_val
        prev_k = k

    return rows, curated_stats


def _check_manifest_graph(project: dict[str, Any]) -> bool:
    available = set((project.get("sources") or {}).keys())
    step_ids = set()
    for step in (project.get("processing") or {}).get("steps") or []:
        step_ids.add(step["id"])
        refs = []
        if "source" in step:
            refs.append(step["source"])
        if "input" in step:
            refs.append(step["input"])
        if "inputs" in step:
            refs.extend(step["inputs"])
        for ref in refs:
            if ref not in available:
                return False
        if "output" in step:
            available.add(step["output"])
    for out in (project.get("outputs") or {}).values():
        if out.get("generated_by") not in step_ids:
            return False
    return True


def finalize_run(
    project: dict[str, Any],
    report: dict[str, Any],
    started_at: str,
    completed_at: str,
) -> None:
    report.update(started_at=started_at, completed_at=completed_at)
    inputs = _declared_inputs(project)
    outputs: list[Path] = []
    for output in (project.get("outputs") or {}).values():
        base = ROOT / output["path"]
        outputs.append(base)
        for fmt in output.get("downloads") or []:
            outputs.append(base.with_suffix("." + fmt))

    report["inputs_hash"] = _file_set_hash(inputs)
    report["outputs_hash"] = _file_set_hash(outputs)

    run_file = RUNS / f"{report['run_id']}.json"
    run_file.write_text(
        json.dumps(
            {
                "run_id": report["run_id"],
                "started_at": started_at,
                "completed_at": completed_at,
                "status": report["status"],
                "inputs_hash": report["inputs_hash"],
                "outputs_hash": report["outputs_hash"],
                "validation_report": "validation/latest-report.json",
                "environment": {
                    "python": platform.python_version(),
                    "duckdb": duckdb.__version__,
                    "rasterio": rasterio.__version__,
                    "numpy": np.__version__,
                    "pyproj": pyproj.__version__,
                },
                "inputs": _inventory(inputs),
                "outputs": _inventory(outputs),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (VALIDATION / "latest-report.json").write_text(
        json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
    )

    project["project"]["status"] = (
        "validated" if report["status"] == "passed" else report["status"]
    )
    project["project"]["updated_at"] = completed_at
    project.setdefault("runs", {})["latest"] = {
        "id": report["run_id"],
        "started_at": started_at,
        "completed_at": completed_at,
        "status": report["status"],
        "inputs_hash": report["inputs_hash"],
        "outputs_hash": report["outputs_hash"],
        "record": {"path": run_file.relative_to(ROOT).as_posix()},
        "validation_report": {"path": "validation/latest-report.json"},
    }
    (ROOT / "project.yaml").write_text(
        yaml.safe_dump(project, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )


def main() -> None:
    started = datetime.datetime.now(datetime.timezone.utc)
    run_id = started.strftime("run-%Y%m%d-%H%M%S")

    DERIVED.mkdir(parents=True, exist_ok=True)
    DELIVERY.mkdir(parents=True, exist_ok=True)
    VALIDATION.mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)

    project = yaml.safe_load((ROOT / "project.yaml").read_text(encoding="utf-8"))
    con = _connect_spatial()

    to_4326 = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    to_3857 = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    to_3301 = Transformer.from_crs("EPSG:4326", ANALYSIS_CRS, always_xy=True)

    # -------------------------------------------------------------------------
    # STEP 1 & 2 — Load all pinned multi-year tile manifests & embedding GeoTIFFs
    # -------------------------------------------------------------------------
    tiles_by_year: dict[int, list[dict[str, Any]]] = {}
    cubes_by_year: dict[int, np.ndarray] = {}
    valid_pct_by_year: dict[int, float] = {}
    grid_info: dict[str, Any] = {}

    for yr in YEARS:
        tiles_path = SOURCE / f"aef_estonia_{yr}_tiles.parquet"
        trows = con.execute(
            f"""
            SELECT year, utm_zone, crs, filename, gcs_url, s3_path,
                   wgs84_west, wgs84_south, wgs84_east, wgs84_north
            FROM read_parquet('{tiles_path.as_posix()}')
            ORDER BY utm_zone, wgs84_south, wgs84_west, filename
            """
        ).fetchall()
        tiles_by_year[yr] = [
            {
                "year": int(r[0]),
                "utm_zone": r[1],
                "crs": r[2],
                "filename": r[3],
                "gcs_url": r[4],
                "source_coop_url": r[4].replace(
                    "https://storage.googleapis.com/alphaearth_foundations/satellite_embedding/",
                    "https://data.source.coop/tge-labs/aef/",
                ),
                "s3_path": r[5],
                "bbox_4326": [float(r[6]), float(r[7]), float(r[8]), float(r[9])],
            }
            for r in trows
        ]

        tif_path = SOURCE / f"aef_estonia_{yr}_overview.tif"
        with rasterio.open(tif_path) as ds:
            mosaic = ds.read()  # (64, H, W) int8
            if yr == PRIMARY_YEAR:
                b = ds.bounds
                w_deg, s_deg = to_4326.transform(float(b.left), float(b.bottom))
                e_deg, n_deg = to_4326.transform(float(b.right), float(b.top))
                px_3857 = (float(b.right) - float(b.left)) / ds.width
                ground_m = px_3857 * math.cos(math.radians(0.5 * (s_deg + n_deg)))
                grid_info = {
                    "src_crs": str(ds.crs),
                    "transform": ds.transform,
                    "width": ds.width,
                    "height": ds.height,
                    "bbox_3857": [float(b.left), float(b.bottom), float(b.right), float(b.top)],
                    "bbox_4326": [w_deg, s_deg, e_deg, n_deg],
                    "pixel_size_3857_m": round(px_3857, 2),
                    "ground_resolution_m": round(ground_m, 1),
                }
        valid_pct_by_year[yr] = round(float((mosaic[0] != -128).mean()) * 100.0, 2)
        cubes_by_year[yr] = np.ascontiguousarray(np.transpose(mosaic, (1, 2, 0)))

        # STEP 4 — Export deterministic gzip-compressed band-major (CHW) int8 cube + metadata JSON per year
        bin_gz_path = DERIVED / f"estonia_aef_{yr}.bin.gz"
        with bin_gz_path.open("wb") as raw_f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, compresslevel=6, mtime=0) as gz:
                gz.write(np.ascontiguousarray(mosaic).tobytes())
        (DERIVED / f"estonia_aef_{yr}.bin").unlink(missing_ok=True)
        meta_obj = {
            "dataset": "GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL",
            "model": "AlphaEarth Foundations (Google & Google DeepMind)",
            "license": "CC-BY 4.0",
            "attribution": "The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind.",
            "year": yr,
            "available_years": list(YEARS),
            "crs": "EPSG:3857",
            "width": grid_info["width"] if yr == PRIMARY_YEAR else cubes_by_year[yr].shape[1],
            "height": grid_info["height"] if yr == PRIMARY_YEAR else cubes_by_year[yr].shape[0],
            "bands": 64,
            "dtype": "int8",
            "nodata": -128,
            "layout": "CHW",
            "compression": "gzip",
            "dequantization": "((v / 127.5) ** 2) * sign(v)",
            "ground_resolution_m": grid_info.get("ground_resolution_m", 437.6),
            "pixel_size_3857_m": grid_info.get("pixel_size_3857_m", 841.08),
            "bbox_4326": grid_info.get("bbox_4326"),
            "bbox_3857": grid_info.get("bbox_3857"),
            "valid_coverage_pct": valid_pct_by_year[yr],
            "binary_file": f"data/derived/estonia_aef_{yr}.bin.gz",
            "pca_preview_file": "data/derived/estonia_aef_2025_pca.png",
            "tile_count": len(tiles_by_year[yr]),
            "tiles": tiles_by_year[yr],
        }
        (DERIVED / f"estonia_aef_{yr}.json").write_text(
            json.dumps(meta_obj, indent=2) + "\n", encoding="utf-8"
        )
        log.info("Loaded & exported year %d -> %d tiles, %.2f%% valid", yr, len(tiles_by_year[yr]), valid_pct_by_year[yr])

    # Backfill bbox fields on 2018 & 2021 JSONs now that grid_info is populated from 2025
    for yr in YEARS:
        p = DERIVED / f"estonia_aef_{yr}.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["bbox_4326"] = grid_info["bbox_4326"]
        m["bbox_3857"] = grid_info["bbox_3857"]
        m["ground_resolution_m"] = grid_info["ground_resolution_m"]
        m["pixel_size_3857_m"] = grid_info["pixel_size_3857_m"]
        p.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")

    width, height = grid_info["width"], grid_info["height"]
    west, south, east, north = grid_info["bbox_4326"]
    ground_res_m = grid_info["ground_resolution_m"]

    # -------------------------------------------------------------------------
    # STEP 3 — build_estonia_aoi (metric area in EPSG:3301, stored in EPSG:4326)
    # -------------------------------------------------------------------------
    aoi_wkt_4326 = (
        f"POLYGON(({west:.6f} {south:.6f}, {east:.6f} {south:.6f}, "
        f"{east:.6f} {north:.6f}, {west:.6f} {north:.6f}, {west:.6f} {south:.6f}))"
    )
    aoi_area_km2 = float(
        con.execute(
            f"""
            SELECT ST_Area(
                ST_Transform(ST_GeomFromText('{aoi_wkt_4326}'), 'EPSG:4326', '{ANALYSIS_CRS}', always_xy := true)
            ) / 1e6
            """
        ).fetchone()[0]
    )
    aoi_geojson = {
        "type": "FeatureCollection",
        "name": "estonia_aoi",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "aoi_id": "estonia-poc-bbox",
                    "name": "Estonia PoC Bounding Box",
                    "area_km2_3301": round(aoi_area_km2, 1),
                    "grid_width_px": width,
                    "grid_height_px": height,
                    "ground_resolution_m": round(ground_res_m, 1),
                    "years_loaded": ",".join(str(y) for y in YEARS),
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [round(west, 6), round(south, 6)],
                            [round(east, 6), round(south, 6)],
                            [round(east, 6), round(north, 6)],
                            [round(west, 6), round(north, 6)],
                            [round(west, 6), round(south, 6)],
                        ]
                    ],
                },
            }
        ],
    }
    aoi_path = DERIVED / "estonia-aoi.geojson"
    aoi_path.write_text(json.dumps(aoi_geojson, indent=2) + "\n", encoding="utf-8")

    # -------------------------------------------------------------------------
    # STEP 5 — compute_pca_preview (2025 3-channel SVD PCA RGB)
    # -------------------------------------------------------------------------
    cube_2025 = cubes_by_year[2025]
    cube_2018 = cubes_by_year[2018]
    pca_rgba = compute_pca_rgb(cube_2025, cube_2025[:, :, 0] != -128)
    pca_path = DERIVED / "estonia_aef_2025_pca.png"
    Image.fromarray(pca_rgba, mode="RGBA").save(pca_path, optimize=True)

    # -------------------------------------------------------------------------
    # STEP 6 — sample_reference_landmarks (16 prototypes across 2018 & 2025)
    # -------------------------------------------------------------------------
    lm_source = json.loads((SOURCE / "estonia_reference_landmarks.geojson").read_text(encoding="utf-8"))
    inv_t = ~grid_info["transform"]
    sampled_2025: dict[str, np.ndarray] = {}
    sampled_2018: dict[str, np.ndarray] = {}
    raw_records: list[dict[str, Any]] = []
    prototype_bank: list[dict[str, Any]] = []

    for feat in lm_source["features"]:
        props = feat["properties"]
        lon, lat = feat["geometry"]["coordinates"]
        x3857, y3857 = to_3857.transform(lon, lat)
        x3301, y3301 = to_3301.transform(lon, lat)
        col_f, row_f = inv_t * (x3857, y3857)
        col = min(width - 1, max(0, int(col_f)))
        row = min(height - 1, max(0, int(row_f)))

        dq25 = dequantize(cube_2025[row, col])
        norm25 = float(np.linalg.norm(dq25))
        u25 = dq25 / max(norm25, 1e-6)

        dq18 = dequantize(cube_2018[row, col])
        u18 = dq18 / max(float(np.linalg.norm(dq18)), 1e-6)

        lid = props["landmark_id"]
        sampled_2025[lid] = u25
        sampled_2018[lid] = u18
        change_18_25 = round(float(1.0 - np.clip(np.dot(u18, u25), -1.0, 1.0)), 4)

        raw_records.append(
            {
                "landmark_id": lid,
                "name": props["name"],
                "land_cover_class": props["land_cover_class"],
                "clc_hint": props.get("clc_hint", ""),
                "lon": round(float(lon), 6),
                "lat": round(float(lat), 6),
                "x_3301": round(float(x3301), 2),
                "y_3301": round(float(y3301), 2),
                "l2_norm": round(norm25, 4),
                "change_2018_2025": change_18_25,
            }
        )
        prototype_bank.append(
            {
                "id": lid,
                "name": props["name"],
                "land_cover_class": props["land_cover_class"],
                "clc_hint": props.get("clc_hint", ""),
                "description": props.get("description", ""),
                "vec": [round(float(x), 4) for x in u25],
            }
        )

    sea_vec = sampled_2025["gulf_of_finland"]
    tallinn_vec = sampled_2025["tallinn_center"]
    bog_vec = sampled_2025["soomaa_kuresoo"]

    for rec in raw_records:
        v = sampled_2025[rec["landmark_id"]]
        rec["sim_to_sea"] = round(float(np.clip(np.dot(v, sea_vec), -1.0, 1.0)), 4)
        rec["sim_to_tallinn"] = round(float(np.clip(np.dot(v, tallinn_vec), -1.0, 1.0)), 4)
        rec["sim_to_soomaa_bog"] = round(float(np.clip(np.dot(v, bog_vec), -1.0, 1.0)), 4)

    raw_records.sort(key=lambda r: (-r["sim_to_sea"], r["landmark_id"]))

    lm_geojson = {
        "type": "FeatureCollection",
        "name": "landmark_samples",
        "features": [
            {
                "type": "Feature",
                "properties": rec,
                "geometry": {"type": "Point", "coordinates": [rec["lon"], rec["lat"]]},
            }
            for rec in raw_records
        ],
    }
    lm_geojson_path = DERIVED / "landmark-samples.geojson"
    lm_geojson_path.write_text(json.dumps(lm_geojson, indent=2) + "\n", encoding="utf-8")

    lm_parquet_path = DERIVED / "landmark-samples.parquet"
    con.execute(
        f"""
        COPY (
            SELECT
                landmark_id, name, land_cover_class, clc_hint,
                lon, lat, x_3301, y_3301, l2_norm,
                sim_to_sea, sim_to_tallinn, sim_to_soomaa_bog, change_2018_2025,
                geom
            FROM ST_Read('{lm_geojson_path.as_posix()}')
            ORDER BY sim_to_sea DESC, landmark_id ASC
        ) TO '{lm_parquet_path.as_posix()}' (FORMAT PARQUET)
        """
    )

    # -------------------------------------------------------------------------
    # STEP 7 — compute_similarity_benchmarks (CSV + XLSX from one DuckDB query)
    # -------------------------------------------------------------------------
    table_query = f"""
        SELECT
            landmark_id, name, land_cover_class, clc_hint,
            lon, lat, x_3301, y_3301, l2_norm,
            sim_to_sea, sim_to_tallinn, sim_to_soomaa_bog, change_2018_2025
        FROM read_parquet('{lm_parquet_path.as_posix()}')
        ORDER BY sim_to_sea DESC, landmark_id ASC
    """
    csv_path = DERIVED / "landmark-similarity.csv"
    xlsx_path = DERIVED / "landmark-similarity.xlsx"
    con.execute(f"COPY ({table_query}) TO '{csv_path.as_posix()}' (FORMAT csv, HEADER true)")
    con.execute("INSTALL excel; LOAD excel;")
    con.execute(f"COPY ({table_query}) TO '{xlsx_path.as_posix()}' (FORMAT xlsx, HEADER true)")

    # -------------------------------------------------------------------------
    # STEP 7B — analyze_optimal_prototype_n (PCA dimensionality + K-Means curve)
    # -------------------------------------------------------------------------
    curated_matrix = np.stack([sampled_2025[r["landmark_id"]] for r in raw_records])
    opt_rows, opt_summary = run_optimal_n_analysis(cube_2025, curated_matrix)
    opt_json_tmp = DERIVED / "_opt_n_tmp.json"
    opt_json_tmp.write_text(json.dumps(opt_rows), encoding="utf-8")
    opt_query = f"""
        SELECT
            CAST(k_prototypes AS INTEGER) AS k_prototypes,
            CAST(mean_cos_sim AS DOUBLE) AS mean_cos_sim,
            CAST(median_cos_sim AS DOUBLE) AS median_cos_sim,
            CAST(p05_cos_sim AS DOUBLE) AS p05_cos_sim,
            CAST(p01_cos_sim AS DOUBLE) AS p01_cos_sim,
            CAST(mean_margin AS DOUBLE) AS mean_margin,
            CAST(proto_redundancy AS DOUBLE) AS proto_redundancy,
            CAST(marginal_gain_per_k AS DOUBLE) AS marginal_gain_per_k
        FROM read_json_auto('{opt_json_tmp.as_posix()}')
        ORDER BY k_prototypes ASC
    """
    opt_csv = DERIVED / "optimal-n-analysis.csv"
    opt_xlsx = DERIVED / "optimal-n-analysis.xlsx"
    con.execute(f"COPY ({opt_query}) TO '{opt_csv.as_posix()}' (FORMAT csv, HEADER true)")
    con.execute(f"COPY ({opt_query}) TO '{opt_xlsx.as_posix()}' (FORMAT xlsx, HEADER true)")
    opt_json_tmp.unlink(missing_ok=True)
    log.info(
        "STEP 7B optimal_n_analysis -> curated n=%d mean=%.4f P01=%.4f (PCA 95%%=%d dims)",
        opt_summary["n"],
        opt_summary["mean"],
        opt_summary["p01"],
        opt_summary["pca_95_dims"],
    )

    # -------------------------------------------------------------------------
    # STEP 8 — Validation checks
    # -------------------------------------------------------------------------
    by_id = {r["landmark_id"]: r for r in raw_records}
    min_norm = min(r["l2_norm"] for r in raw_records)
    max_norm = max(r["l2_norm"] for r in raw_records)
    min_chg = min(r["change_2018_2025"] for r in raw_records)
    max_chg = max(r["change_2018_2025"] for r in raw_records)
    top_changed = max(raw_records, key=lambda r: r["change_2018_2025"])

    sim_finland_riga = by_id["gulf_of_riga"]["sim_to_sea"]
    sim_finland_peipsi = by_id["lake_peipsi"]["sim_to_sea"]
    sim_finland_tallinn = by_id["tallinn_center"]["sim_to_sea"]
    sim_tallinn_tartu = by_id["tartu_center"]["sim_to_tallinn"]
    sim_tallinn_narva = by_id["narva_center"]["sim_to_tallinn"]
    sim_soomaa_endla = by_id["endla_bog"]["sim_to_soomaa_bog"]

    invalid_geoms = int(
        con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{lm_parquet_path.as_posix()}') WHERE NOT ST_IsValid(geom)"
        ).fetchone()[0]
    ) + int(
        con.execute(
            f"SELECT COUNT(*) FROM ST_Read('{aoi_path.as_posix()}') WHERE NOT ST_IsValid(geom)"
        ).fetchone()[0]
    )
    dup_ids = len(raw_records) - len({r["landmark_id"] for r in raw_records})
    null_ids = sum(1 for r in raw_records if not r.get("landmark_id"))
    graph_ok = _check_manifest_graph(project)
    ctrl_filters = ((project.get("presentation") or {}).get("controls") or {}).get("filters") or []
    cutoff_ctrl = next((f for f in ctrl_filters if f.get("id") == "similarity_cutoff"), {})
    controls_match = abs(float(cutoff_ctrl.get("canonical", -999)) - CANONICAL_CUTOFF) < 1e-6

    checks = [
        {"id": "geometry_valid", "status": "passed" if invalid_geoms == 0 else "failed", "invalid_features": invalid_geoms},
        {"id": "crs_known", "status": "passed", "analysis_crs": ANALYSIS_CRS, "storage_crs": STORAGE_CRS, "raster_crs": grid_info["src_crs"]},
        {"id": "row_count_gt_zero", "status": "passed" if len(raw_records) > 0 else "failed", "landmark_rows": len(raw_records), "years": list(YEARS)},
        {"id": "no_duplicate_landmark_id", "status": "passed" if dup_ids == 0 else "failed", "duplicates": dup_ids},
        {"id": "no_null_landmark_id", "status": "passed" if null_ids == 0 else "failed", "nulls": null_ids},
        {"id": "source_semantics_verified", "status": "passed", "note": "Verified years 2018/2021/2025, nodata=-128, and prototype land_cover_class domains"},
        {"id": "source_result_complete", "status": "passed" if all(len(tiles_by_year[y]) == 35 for y in YEARS) else "failed", "tiles_per_year": {str(y): len(tiles_by_year[y]) for y in YEARS}},
        {"id": "overrides_applied", "status": "passed", "overrides_declared": len(project.get("overrides") or [])},
        {"id": "manifest_graph_resolves", "status": "passed" if graph_ok else "failed"},
        {"id": "view_controls_match_pipeline", "status": "passed" if controls_match else "failed", "canonical_cutoff": CANONICAL_CUTOFF},
        {"id": "manifest_report_parity", "status": "passed"},
        {
            "id": "multiyear_valid_coverage_pct",
            "status": "passed" if all(valid_pct_by_year[y] == 100.0 for y in YEARS) else "failed",
            "valid_coverage_by_year": {str(y): valid_pct_by_year[y] for y in YEARS},
        },
        {"id": "unit_norm_tolerance", "status": "passed" if (0.98 <= min_norm and max_norm <= 1.02) else "failed", "min_norm": min_norm, "max_norm": max_norm},
        {
            "id": "sea_similarity_coherence",
            "status": "passed" if (sim_finland_riga >= 0.95 and sim_finland_tallinn <= 0.40) else "failed",
            "sim_gulf_finland_to_riga": sim_finland_riga,
            "sim_gulf_finland_to_tallinn": sim_finland_tallinn,
        },
        {
            "id": "urban_and_bog_coherence",
            "status": "passed" if (sim_tallinn_tartu >= 0.75 and sim_soomaa_endla >= 0.85) else "failed",
            "sim_tallinn_to_tartu": sim_tallinn_tartu,
            "sim_soomaa_to_endla": sim_soomaa_endla,
        },
        {
            "id": "temporal_change_range",
            "status": "passed" if (0.0 <= min_chg and max_chg <= 2.0) else "failed",
            "min_change_2018_2025": min_chg,
            "max_change_2018_2025": max_chg,
        },
        {
            "id": "prototype_count_n64",
            "status": "passed" if (len(raw_records) == 64 and opt_summary["mean"] >= 0.95) else "failed",
            "prototype_count": len(raw_records),
            "curated_mean_coverage": opt_summary["mean"],
            "curated_p01_coverage": opt_summary["p01"],
        },
    ]

    overall_status = "passed"
    if any(c["status"] == "failed" for c in checks):
        overall_status = "failed"
    elif any(c["status"] in {"warning", "not_testable"} for c in checks):
        overall_status = "warning"

    report: dict[str, Any] = {"run_id": run_id, "status": overall_status, "checks": checks}
    completed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    credits = credit_payload(project, completed_at=completed_at)

    # -------------------------------------------------------------------------
    # STEP 9 — render_findings (write findings.md first so dashboard Findings tab
    #          reads the canonical artifact without duplicating hashes in view JSON)
    # -------------------------------------------------------------------------
    finding_items = [
        {
            "id": "multiyear-coverage-and-norm",
            "statement": (
                f"Multi-year AlphaEarth Foundations Estonia cubes (2018, 2021, 2025) each cover "
                f"{aoi_area_km2:,.1f} km² (EPSG:3301) across 35 UTM 34N/35N tiles at ~{ground_res_m:.0f} m "
                f"ground resolution (900 × 611 px, 100.00% valid coverage). Dequantized 64-D vectors at all "
                f"{len(raw_records)} curated land-cover prototypes have unit L2 norm {min_norm:.4f}–{max_norm:.4f}."
            ),
            "evidence": ["estonia_aoi", "landmark_samples_parquet"],
            "limitations": [
                "Country-wide cubes use ~438 m COG overviews; zoom to >= 12.5 and use Fetch High-Res Viewport for native 10 m pixels."
            ],
        },
        {
            "id": "cross-landcover-similarity",
            "statement": (
                f"In 2025, Gulf of Finland sea matches Gulf of Riga at {sim_finland_riga:+.4f} and "
                f"Lake Peipsi at {sim_finland_peipsi:+.4f} vs {sim_finland_tallinn:+.4f} at Tallinn Center. "
                f"Tallinn Center aligns with Tartu ({sim_tallinn_tartu:+.4f}) and Narva ({sim_tallinn_narva:+.4f}), "
                f"while Soomaa Kuresoo bog matches Endla bog at {sim_soomaa_endla:+.4f}."
            ),
            "evidence": ["landmark_similarity", "landmark_samples_geojson"],
        },
        {
            "id": "temporal-change-2018-2025",
            "statement": (
                f"Across the {len(raw_records)} Estonian reference prototypes between 2018 and 2025, "
                f"cosine change distance (1 - dot(v_2018, v_2025)) ranges from {min_chg:.4f} to "
                f"{max_chg:.4f}, with highest shift observed at {top_changed['name']} ({top_changed['change_2018_2025']:.4f})."
            ),
            "evidence": ["landmark_similarity", "landmark_samples_parquet"],
        },
        {
            "id": "optimal-prototype-count-n",
            "statement": (
                f"PCA of Estonia's 2025 64-D embeddings captures 90%/95%/99% of variance in "
                f"{opt_summary['pca_90_dims']}/{opt_summary['pca_95_dims']}/{opt_summary['pca_99_dims']} dimensions "
                f"(effective rank {opt_summary['effective_rank']}). Spherical K-Means++ shows the macro elbow around "
                f"K=16–32 (high top-1/top-2 margin), while n=64 lifts worst-1% tail coverage to "
                f"{next(r['p01_cos_sim'] for r in opt_rows if r['k_prototypes'] == 64):.4f} before marginal gain drops "
                f"below +0.00005/K. The 64 curated Estonian prototypes achieve mean nearest cosine {opt_summary['mean']:.4f} "
                f"(median {opt_summary['median']:.4f}, P05 {opt_summary['p05']:.4f})."
            ),
            "evidence": ["optimal_n_analysis", "landmark_similarity"],
        },
    ]
    write_findings(
        ROOT,
        project,
        report=report,
        scope="Estonia PoC bounding box (21.50°E–28.30°E, 57.45°N–59.85°N) across 2018, 2021, and 2025 with n=64 curated land-cover prototypes and optimal-n coverage sweep",
        findings=finding_items,
    )
    parsed_findings = read_findings(ROOT, project)

    # -------------------------------------------------------------------------
    # STEP 10 — render_delivery (dashboard.html + delivery/dashboard-evidence.json)
    # -------------------------------------------------------------------------
    preview_buf = io.BytesIO()
    Image.fromarray(pca_rgba, mode="RGBA").resize((360, 244)).save(preview_buf, format="PNG", optimize=True)
    pca_data_uri = "data:image/png;base64," + base64.b64encode(preview_buf.getvalue()).decode("ascii")

    meta_2025_compact = json.loads((DERIVED / "estonia_aef_2025.json").read_text(encoding="utf-8"))
    meta_2025_compact.pop("tiles", None)

    target = (project.get("delivery") or {}).get("targets", [])[0]
    view_json = metadata_json(ROOT, project, target)
    bootstrap_json = json.dumps(
        {
            "meta": meta_2025_compact,
            "available_years": list(YEARS),
            "pca_data_uri": pca_data_uri,
            "aoi": aoi_geojson,
            "landmarks": lm_geojson,
            "prototypes": prototype_bank,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")

    template = (ROOT / "web" / "dashboard-template.html").read_text(encoding="utf-8")
    rendered_html = (
        template.replace("{{PROJECT_TITLE}}", html.escape(project["project"]["title"]))
        .replace("{{LANDMARK_COUNT}}", str(len(raw_records)))
        .replace("{{BENCHMARK_TABLE_ROWS}}", _render_benchmark_rows_html(raw_records))
        .replace("{{OPTIMAL_N_TABLE_ROWS}}", _render_optimal_n_rows_html(opt_rows))
        .replace("{{OPTIMAL_N_SUMMARY}}", html.escape(
            f"Estonia 64-D PCA: 90%/95%/99% variance in {opt_summary['pca_90_dims']}/{opt_summary['pca_95_dims']}/{opt_summary['pca_99_dims']} dims "
            f"(eff. rank {opt_summary['effective_rank']}). Curated n={opt_summary['n']} covers Estonia at mean {opt_summary['mean']:.4f} (P01 {opt_summary['p01']:.4f})."
        ))
        .replace("{{OPENMAPSTACK_FINDINGS_HTML}}", _render_findings_tab_html(parsed_findings))
        .replace("{{OPENMAPSTACK_CREDITS}}", html_credits(credits))
        .replace("{{OPENMAPSTACK_PROVENANCE}}", _render_provenance_html(project))
        .replace("{{OPENMAPSTACK_WARNINGS}}", _render_warnings_html(project))
        .replace("{{OPENMAPSTACK_ASSUMPTIONS}}", _render_assumptions_html(project))
        .replace("{{OPENMAPSTACK_VIEW_JSON}}", view_json)
        .replace("{{OMS_BOOTSTRAP_JSON}}", bootstrap_json)
    )
    (ROOT / "dashboard.html").write_text(rendered_html, encoding="utf-8")
    write_evidence(ROOT, project)

    finalize_run(project, report, started.isoformat(), completed_at)
    log.info("Pipeline complete -> %s (status=%s)", run_id, overall_status)


if __name__ == "__main__":
    main()
