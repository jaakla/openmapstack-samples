"""Deterministic stratified defect sampling and human-checked precision evaluation (Wilson 95% CI)."""

from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .schema import DEFECT_CLASSES, CityConfig

REVIEW_COLUMNS = [
    "defect_id",
    "city_id",
    "defect_class",
    "district_name",
    "lon",
    "lat",
    "severity_score",
    "affected_residents",
    "summary",
    "osm_url",
    "ortho_url",
    "review_verdict",      # true_positive | false_positive | unclear | unreviewed
    "reviewer",
    "reviewed_at",
    "evidence_note",
]


def wilson_ci(successes: int, total: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    if total <= 0:
        return None, None
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - margin) * 100.0, 1), round(min(1.0, center + margin) * 100.0, 1)


def build_stratified_sample(
    defects_wgs84: gpd.GeoDataFrame,
    config: CityConfig,
    per_class: int = 12,
) -> pd.DataFrame:
    """Deterministically select up to `per_class` defects per class spanning severity quantiles."""
    rows = []
    for cls in DEFECT_CLASSES:
        sub = defects_wgs84[defects_wgs84["defect_class"] == cls].copy()
        if len(sub) == 0:
            continue
        # Deterministic sort by severity descending then defect_id ascending
        sub = sub.sort_values(["severity_score", "defect_id"], ascending=[False, True]).reset_index(drop=True)
        n = len(sub)
        if n <= per_class:
            picked = sub
        else:
            # Spread evenly across the full ranked distribution (top severity down to tail)
            indices = sorted({int(round(i * (n - 1) / (per_class - 1))) for i in range(per_class)})
            picked = sub.iloc[indices]

        for r in picked.itertuples(index=False):
            lon = round(float(r.geometry.x), 6)
            lat = round(float(r.geometry.y), 6)
            oid = int(getattr(r, "osm_id", 0) or 0)
            osm_url = f"https://www.openstreetmap.org/way/{oid}" if oid > 0 else f"https://www.openstreetmap.org/#map=18/{lat}/{lon}"
            ortho_url = config.ortho_url_template.format(lon=lon, lat=lat)
            rows.append({
                "defect_id": r.defect_id,
                "city_id": config.city_id,
                "defect_class": cls,
                "district_name": getattr(r, "district_name", "") or "",
                "lon": lon,
                "lat": lat,
                "severity_score": float(r.severity_score),
                "affected_residents": float(getattr(r, "affected_residents", 0.0) or 0.0),
                "summary": r.summary,
                "osm_url": osm_url,
                "ortho_url": ortho_url,
                "review_verdict": "unreviewed",
                "reviewer": "",
                "reviewed_at": "",
                "evidence_note": "",
            })

    return pd.DataFrame(rows, columns=REVIEW_COLUMNS)


def evaluate_precision_reviews(
    sample_df: pd.DataFrame,
    review_csv: Path | None,
    city_id: str,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Merge verified review labels (if present) and compute precision with 95% Wilson CIs.

    Returns (merged_sample_df, class_precision_df, overall_summary_dict).
    """
    merged = sample_df.copy()
    applied_matches = 0
    rejected_ids: list[str] = []

    if review_csv is not None and review_csv.exists():
        rev = pd.read_csv(review_csv, dtype=str).fillna("")
        valid_ids = set(merged["defect_id"].astype(str))
        rev_map = {}
        for r in rev.itertuples(index=False):
            did = str(r.defect_id).strip()
            if did not in valid_ids:
                rejected_ids.append(did)
                continue
            verdict = str(r.review_verdict).strip().lower()
            if verdict not in ("true_positive", "false_positive", "unclear", "unreviewed"):
                rejected_ids.append(did)
                continue
            rev_map[did] = (verdict, str(r.reviewer).strip(), str(r.reviewed_at).strip(), str(r.evidence_note).strip())

        for idx, r in merged.iterrows():
            did = str(r["defect_id"])
            if did in rev_map:
                v, who, when, note = rev_map[did]
                merged.at[idx, "review_verdict"] = v
                merged.at[idx, "reviewer"] = who
                merged.at[idx, "reviewed_at"] = when
                merged.at[idx, "evidence_note"] = note
                if v != "unreviewed":
                    applied_matches += 1

    cls_rows = []
    tot_tp = tot_fp = tot_unc = tot_unrev = 0
    for cls in DEFECT_CLASSES:
        sub = merged[merged["defect_class"] == cls]
        tp = int((sub["review_verdict"] == "true_positive").sum())
        fp = int((sub["review_verdict"] == "false_positive").sum())
        unc = int((sub["review_verdict"] == "unclear").sum())
        unrev = int((sub["review_verdict"] == "unreviewed").sum())
        decided = tp + fp
        prec = round(100.0 * tp / decided, 1) if decided > 0 else None
        lo, hi = wilson_ci(tp, decided)
        cls_rows.append({
            "city_id": city_id,
            "defect_class": cls,
            "sampled": int(len(sub)),
            "reviewed": tp + fp + unc,
            "true_positive": tp,
            "false_positive": fp,
            "unclear": unc,
            "unreviewed": unrev,
            "precision_pct": prec,
            "ci95_low_pct": lo,
            "ci95_high_pct": hi,
        })
        tot_tp += tp
        tot_fp += fp
        tot_unc += unc
        tot_unrev += unrev

    decided_all = tot_tp + tot_fp
    overall_prec = round(100.0 * tot_tp / decided_all, 1) if decided_all > 0 else None
    o_lo, o_hi = wilson_ci(tot_tp, decided_all)

    cls_rows.append({
        "city_id": city_id,
        "defect_class": "ALL",
        "sampled": int(len(merged)),
        "reviewed": tot_tp + tot_fp + tot_unc,
        "true_positive": tot_tp,
        "false_positive": tot_fp,
        "unclear": tot_unc,
        "unreviewed": tot_unrev,
        "precision_pct": overall_prec,
        "ci95_low_pct": o_lo,
        "ci95_high_pct": o_hi,
    })

    summary = {
        "city_id": city_id,
        "sampled": int(len(merged)),
        "reviewed": tot_tp + tot_fp + tot_unc,
        "decided": decided_all,
        "true_positive": tot_tp,
        "false_positive": tot_fp,
        "unclear": tot_unc,
        "unreviewed": tot_unrev,
        "precision_pct": overall_prec,
        "ci95_low_pct": o_lo,
        "ci95_high_pct": o_hi,
        "review_file": str(review_csv.name) if review_csv and review_csv.exists() else None,
        "applied_matches": applied_matches,
        "rejected_ids": rejected_ids,
    }
    return merged, pd.DataFrame(cls_rows), summary
