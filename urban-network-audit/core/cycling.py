"""Three-tier cycling network quality, defect detection (6 classes), and accessibility audit engine.

Models three explicit, transparent cycling regimes using exact OSM node topology in each city's
native metric CRS (EPSG:3301 for Tartu, EPSG:3059 for Riga):
  1. dedicated_only:      Dedicated cycleways and explicitly bicycle-designated/shared paths.
  2. legal_low_stress:    Dedicated cycling + calm urban streets (living_street, residential,
                          service, unclassified, or <=30 km/h tertiary) + country-specific legal
                          sidewalk fallback adjacent to uncalmed high-stress arterials/cobblestones.
  3. everyday_practical:  Legal low-stress + general urban streets (primary/secondary/tertiary where
                          legally permitted) and everyday Baltic sidewalk fallback at pedestrian-yield
                          speed, reflecting how commuters actually bridge missing bike links.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import Point

from .network import _clean_str
from .schema import CYCLING_DEFECT_CLASSES, CityInputs

PAVED_CYCLE_SURFACES = {
    "asphalt", "paved", "concrete", "concrete:plates", "paving_stones", "compacted", "fine_gravel",
}
ROUGH_SURFACES = {"cobblestone", "sett", "unhewn_cobblestone", "unpaved", "gravel", "dirt", "ground", "sand", "grass", "mud"}
CALM_STREET_HW = {"living_street", "residential", "unclassified", "service"}
ARTERIAL_HW = {"primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link"}
BIKE_DENIED = {"no", "dismount", "private", "use_sidepath"}
ONSTREET_TRACK_VALS = {"track", "opposite_track"}
ONSTREET_LANE_VALS = {"lane", "opposite_lane", "share_busway", "shared_busway"}
ONSTREET_SEPARATE_VALS = {"separate", "sidepath"}
INLINE_SIDEWALK_VALS = {"yes", "both", "left", "right"}


@dataclass
class CyclingAuditResult:
    scorecard: dict
    district_summary: pd.DataFrame
    defects_metric: gpd.GeoDataFrame
    defects_wgs84: gpd.GeoDataFrame
    stress_gaps_wgs84: gpd.GeoDataFrame
    buildings_cycling: gpd.GeoDataFrame


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"


def _parse_maxspeed(val) -> float | None:
    s = _clean_str(val)
    if not s:
        return None
    m = re.search(r"(\d+)", s)
    return float(m.group(1)) if m else None


def _densified_xy(geoms: np.ndarray, step_m: float = 12.0) -> np.ndarray:
    valid = geoms[~shapely.is_empty(geoms) & ~shapely.is_missing(geoms)]
    if len(valid) == 0:
        return np.empty((0, 2), dtype=np.float64)
    coords = shapely.get_coordinates(shapely.segmentize(valid, step_m))
    return coords[:, :2].astype(np.float64)


def _classify_cycling_ways(
    osm_ways: gpd.GeoDataFrame,
    urban_union,
    policy: dict,
) -> gpd.GeoDataFrame:
    df = osm_ways.copy()
    hw = df["highway"].map(_clean_str)
    bike = df["bicycle"].map(_clean_str) if "bicycle" in df.columns else pd.Series("", index=df.index)
    access = df["access"].map(_clean_str) if "access" in df.columns else pd.Series("", index=df.index)
    seg = df["segregated"].map(_clean_str) if "segregated" in df.columns else pd.Series("", index=df.index)
    surf = df["surface"].map(_clean_str) if "surface" in df.columns else pd.Series("", index=df.index)
    ms = df["maxspeed"].map(_parse_maxspeed) if "maxspeed" in df.columns else pd.Series(None, index=df.index)
    cw = df["cycleway"].map(_clean_str) if "cycleway" in df.columns else pd.Series("", index=df.index)
    cw_l = df["cycleway_left"].map(_clean_str) if "cycleway_left" in df.columns else pd.Series("", index=df.index)
    cw_r = df["cycleway_right"].map(_clean_str) if "cycleway_right" in df.columns else pd.Series("", index=df.index)
    cw_b = df["cycleway_both"].map(_clean_str) if "cycleway_both" in df.columns else pd.Series("", index=df.index)
    bike_rd = df["bicycle_road"].map(_clean_str) if "bicycle_road" in df.columns else pd.Series("", index=df.index)
    cyc_st = df["cyclestreet"].map(_clean_str) if "cyclestreet" in df.columns else pd.Series("", index=df.index)
    sw = df["sidewalk"].map(_clean_str) if "sidewalk" in df.columns else pd.Series("", index=df.index)
    sw_l = df["sidewalk_left"].map(_clean_str) if "sidewalk_left" in df.columns else pd.Series("", index=df.index)
    sw_r = df["sidewalk_right"].map(_clean_str) if "sidewalk_right" in df.columns else pd.Series("", index=df.index)
    sw_b = df["sidewalk_both"].map(_clean_str) if "sidewalk_both" in df.columns else pd.Series("", index=df.index)

    bike_denied = bike.isin(BIKE_DENIED) | (access.isin({"no", "private"}) & ~bike.isin({"yes", "designated", "official", "permissive"}))
    never_bike = hw.isin({"steps", "corridor", "trunk", "trunk_link", "motorway", "motorway_link"}) | bike_denied

    has_onstreet_track = cw.isin(ONSTREET_TRACK_VALS) | cw_l.isin(ONSTREET_TRACK_VALS) | cw_r.isin(ONSTREET_TRACK_VALS) | cw_b.isin(ONSTREET_TRACK_VALS)
    has_onstreet_lane = cw.isin(ONSTREET_LANE_VALS) | cw_l.isin(ONSTREET_LANE_VALS) | cw_r.isin(ONSTREET_LANE_VALS) | cw_b.isin(ONSTREET_LANE_VALS)
    has_separate_cw = cw.isin(ONSTREET_SEPARATE_VALS) | cw_l.isin(ONSTREET_SEPARATE_VALS) | cw_r.isin(ONSTREET_SEPARATE_VALS) | cw_b.isin(ONSTREET_SEPARATE_VALS)
    is_bicycle_road = (bike_rd == "yes") | (cyc_st == "yes")
    has_inline_sidewalk = sw.isin(INLINE_SIDEWALK_VALS) | (sw_l == "yes") | (sw_r == "yes") | (sw_b == "yes")

    is_dedicated_cycleway = (hw == "cycleway") & ~never_bike
    is_shared_cycle_path = hw.isin({"footway", "path", "pedestrian"}) & bike.isin({"designated", "official", "yes"}) & ~never_bike
    is_onstreet_dedicated = (has_onstreet_track | has_onstreet_lane | is_bicycle_road) & ~never_bike
    is_tier1_dedicated = is_dedicated_cycleway | is_shared_cycle_path | is_onstreet_dedicated

    low_ms = float(policy.get("low_stress_maxspeed_kmh", 30))
    is_calm_street = (
        (hw.isin(CALM_STREET_HW) & (ms.isna() | (ms <= low_ms)))
        | (hw.isin(ARTERIAL_HW) & ms.notna() & (ms <= low_ms))
    ) & ~is_tier1_dedicated & ~never_bike

    # High-speed >=50 km/h urban arterials (untagged urban roads default to 50 km/h in EE/LV)
    is_high_speed_arterial = hw.isin(ARTERIAL_HW) & (ms.isna() | (ms >= 50.0)) & ~never_bike
    is_arterial_street = hw.isin(ARTERIAL_HW) & ~is_calm_street & ~is_tier1_dedicated & ~never_bike
    is_general_footway = hw.isin({"footway", "path", "pedestrian"}) & ~is_tier1_dedicated & ~never_bike

    art_or_rough = df[is_arterial_street | (hw.isin(CALM_STREET_HW) & surf.isin({"cobblestone", "sett", "unhewn_cobblestone"}))]
    fallback_buf = float(policy.get("arterial_sidewalk_fallback_buffer_m", 25.0))
    near_hostile_road = np.zeros(len(df), dtype=bool)
    if len(art_or_rough) > 0 and is_general_footway.any():
        art_xy = _densified_xy(art_or_rough.geometry.to_numpy(), step_m=15.0)
        if len(art_xy) > 0:
            art_tree = cKDTree(art_xy)
            fw_idx = np.nonzero(is_general_footway.to_numpy())[0]
            fw_pts = df.iloc[fw_idx].geometry.representative_point()
            fw_xy = np.column_stack([fw_pts.x.to_numpy(), fw_pts.y.to_numpy()])
            d_art, _ = art_tree.query(fw_xy, k=1)
            near_hostile_road[fw_idx] = d_art <= fallback_buf

    allow_sw_ls = bool(policy.get("sidewalk_allowed_in_low_stress_near_arterial", True))
    is_legal_sidewalk_fallback = ((is_general_footway & near_hostile_road) | (is_arterial_street & has_inline_sidewalk)) & allow_sw_ls

    tier1 = is_tier1_dedicated
    tier2 = tier1 | is_calm_street | is_legal_sidewalk_fallback
    tier3 = tier2 | is_arterial_street | is_general_footway

    s_ded = float(policy.get("dedicated_speed_kmh", 18.0))
    s_shr = float(policy.get("shared_path_speed_kmh", 14.0))
    s_clm = float(policy.get("calm_street_speed_kmh", 15.0))
    s_art = float(policy.get("arterial_mixed_speed_kmh", 12.0))
    s_sw = float(policy.get("sidewalk_fallback_speed_kmh", 9.5))

    speed_kmh = np.where(
        is_dedicated_cycleway | has_onstreet_track | is_bicycle_road | (is_shared_cycle_path & (seg == "yes")), s_ded,
        np.where(
            has_onstreet_lane, s_clm,
            np.where(
                is_shared_cycle_path, s_shr,
                np.where(
                    is_calm_street, s_clm,
                    np.where(is_arterial_street & ~has_inline_sidewalk, s_art, s_sw),
                ),
            ),
        ),
    )
    speed_kmh = np.where(surf.isin(ROUGH_SURFACES), speed_kmh * 0.75, speed_kmh)

    df["hw_clean"] = hw
    df["bike_clean"] = bike
    df["surf_clean"] = surf
    df["cycle_tier1_dedicated"] = tier1
    df["cycle_tier2_low_stress"] = tier2
    df["cycle_tier3_everyday"] = tier3
    df["cycle_is_calm_street"] = is_calm_street
    df["cycle_is_arterial"] = is_high_speed_arterial
    df["cycle_has_onstreet_facility"] = is_onstreet_dedicated | has_separate_cw
    df["cycle_has_inline_sidewalk"] = has_inline_sidewalk
    df["cycle_is_sidewalk_fallback"] = is_legal_sidewalk_fallback
    df["cycle_is_general_footway"] = is_general_footway
    df["cycle_is_paved"] = surf.isin(PAVED_CYCLE_SURFACES)
    df["cycle_is_rough"] = surf.isin(ROUGH_SURFACES)
    df["cycle_speed_kmh"] = speed_kmh
    df["length_m"] = df.geometry.length
    from .conflation import _fast_clip_geoms
    keep_u, clip_u = _fast_clip_geoms(df.geometry.to_numpy(), urban_union)
    df["in_urban"] = keep_u
    df["urban_len_m"] = np.where(keep_u, shapely.length(clip_u), 0.0)
    return df


def _build_time_graph(ways_subset: gpd.GeoDataFrame) -> tuple[np.ndarray, csr_matrix, np.ndarray, int, dict[int, int]]:
    node_xy_map: dict[int, tuple[float, float]] = {}
    raw_u: list[int] = []
    raw_v: list[int] = []
    raw_min: list[float] = []

    for row in ways_subset.itertuples(index=False):
        geom = row.geometry
        if geom is None or geom.is_empty or geom.geom_type != "LineString":
            continue
        coords = list(geom.coords)
        nids = json.loads(row.node_ids) if isinstance(row.node_ids, str) else list(row.node_ids)
        if len(coords) != len(nids) or len(nids) < 2:
            continue
        m_per_min = max(float(row.cycle_speed_kmh) * 1000.0 / 60.0, 50.0)
        for nid, (x, y) in zip(nids, coords):
            nid_i = int(nid)
            if nid_i not in node_xy_map:
                node_xy_map[nid_i] = (float(x), float(y))
        for i in range(len(nids) - 1):
            a, b = int(nids[i]), int(nids[i + 1])
            if a == b:
                continue
            seg_len = float(np.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1]))
            raw_u.append(a)
            raw_v.append(b)
            raw_min.append(max(seg_len, 0.1) / m_per_min)

    if not node_xy_map:
        return np.empty((0, 2)), csr_matrix((0, 0)), np.empty(0, dtype=np.int32), -1, {}

    sorted_nids = sorted(node_xy_map.keys())
    idx_map = {nid: i for i, nid in enumerate(sorted_nids)}
    n = len(sorted_nids)
    xy = np.array([node_xy_map[nid] for nid in sorted_nids], dtype=np.float64)
    eu = np.array([idx_map[a] for a in raw_u], dtype=np.int32)
    ev = np.array([idx_map[b] for b in raw_v], dtype=np.int32)
    ew = np.array(raw_min, dtype=np.float64)

    rows = np.concatenate([eu, ev])
    cols = np.concatenate([ev, eu])
    data = np.concatenate([ew, ew])
    adj_df = pd.DataFrame({"r": rows, "c": cols, "w": data}).groupby(["r", "c"], as_index=False)["w"].min()
    adj = csr_matrix((adj_df["w"].to_numpy(), (adj_df["r"].to_numpy(), adj_df["c"].to_numpy())), shape=(n, n))
    _, labels = connected_components(adj, directed=False)
    main_comp = int(np.argmax(np.bincount(labels)))
    return xy, adj, labels.astype(np.int32), main_comp, idx_map


def _multi_source_cycle_minutes(
    node_xy: np.ndarray,
    adj: csr_matrix,
    dest_gdf: gpd.GeoDataFrame,
    bldg_xy: np.ndarray,
    max_snap_m: float = 250.0,
    walk_snap_m_per_min: float = 80.0,
) -> np.ndarray:
    if len(node_xy) == 0 or len(dest_gdf) == 0 or len(bldg_xy) == 0:
        return np.full(len(bldg_xy), 999.0, dtype=np.float64)

    tree = cKDTree(node_xy)
    d_pts = dest_gdf.geometry.representative_point()
    d_xy = np.column_stack([d_pts.x.to_numpy(), d_pts.y.to_numpy()])
    d_snap, d_nodes = tree.query(d_xy, k=1)
    valid_d = d_snap <= max_snap_m
    if not np.any(valid_d):
        return np.full(len(bldg_xy), 999.0, dtype=np.float64)

    n = adj.shape[0]
    src_nodes = d_nodes[valid_d].astype(np.int32)
    src_min = np.maximum(d_snap[valid_d] / walk_snap_m_per_min, 0.01)
    s_df = pd.DataFrame({"node": src_nodes, "w": src_min}).groupby("node", as_index=False)["w"].min()

    coo = adj.tocoo()
    super_idx = n
    rows = np.concatenate([coo.row, np.full(len(s_df), super_idx, dtype=np.int32), s_df["node"].to_numpy()])
    cols = np.concatenate([coo.col, s_df["node"].to_numpy(), np.full(len(s_df), super_idx, dtype=np.int32)])
    data = np.concatenate([coo.data, s_df["w"].to_numpy(), s_df["w"].to_numpy()])
    aug = csr_matrix((data, (rows, cols)), shape=(n + 1, n + 1))

    node_min = dijkstra(aug, directed=False, indices=super_idx)[:n]
    b_snap, b_nodes = tree.query(bldg_xy, k=1)
    tot_min = (b_snap / walk_snap_m_per_min) + node_min[b_nodes]
    tot_min = np.where((b_snap <= max_snap_m) & np.isfinite(tot_min), tot_min, 999.0)
    return np.round(tot_min, 2)


def audit_city_cycling(
    inputs: CityInputs,
    buildings_scored: gpd.GeoDataFrame,
    params: dict,
) -> CyclingAuditResult:
    cfg = inputs.config
    cid = cfg.city_id
    crs = cfg.analysis_crs
    policy = cfg.cycling_policy
    urban_union = inputs.districts.geometry.union_all()
    urban_prep = shapely.prepared.prep(urban_union)
    ways = _classify_cycling_ways(inputs.osm_ways, urban_union, policy)

    # 1. Build the 3 nested cycling graphs
    t1_ways = ways[ways["cycle_tier1_dedicated"]].copy()
    t2_ways = ways[ways["cycle_tier2_low_stress"]].copy()
    t3_ways = ways[ways["cycle_tier3_everyday"]].copy()

    t1_xy, t1_adj, t1_comp, t1_main, t1_idx_map = _build_time_graph(t1_ways)
    t2_xy, t2_adj, t2_comp, t2_main, _ = _build_time_graph(t2_ways)
    t3_xy, t3_adj, t3_comp, t3_main, _ = _build_time_graph(t3_ways)

    t1_urban = t1_ways[t1_ways["in_urban"]].copy()
    t1_km = float(t1_urban["urban_len_m"].sum()) / 1000.0
    t2_km = float(t2_ways.loc[t2_ways["in_urban"], "urban_len_m"].sum()) / 1000.0
    t3_km = float(t3_ways.loc[t3_ways["in_urban"], "urban_len_m"].sum()) / 1000.0
    calm_km = float(ways.loc[ways["in_urban"] & ways["cycle_is_calm_street"], "urban_len_m"].sum()) / 1000.0
    sw_fb_km = float(ways.loc[ways["in_urban"] & ways["cycle_is_sidewalk_fallback"], "urban_len_m"].sum()) / 1000.0

    defects: list[dict] = []

    # ------------------------------------------------------------------
    # CYCLING DEFECT CLASS 1: Disconnected dedicated bikeway islands (>= 50 m)
    # ------------------------------------------------------------------
    t1_main_km = 0.0
    dedicated_islands = 0
    if len(t1_xy) > 0:
        t1_urban["comp"] = [int(t1_comp[t1_idx_map[int(s)]]) if int(s) in t1_idx_map else -1 for s in t1_urban["start_node_id"]]
        t1_main_km = float(t1_urban.loc[t1_urban["comp"] == t1_main, "urban_len_m"].sum()) / 1000.0
        main_t1_xy = t1_xy[t1_comp == t1_main]
        main_t1_tree = cKDTree(main_t1_xy) if len(main_t1_xy) > 0 else None

        for comp_id, grp in t1_urban[t1_urban["comp"] != t1_main].groupby("comp", sort=True):
            tot_m = float(grp["urban_len_m"].sum())
            if tot_m < 50.0:
                continue
            dedicated_islands += 1
            rep_pt = grp.geometry.union_all().representative_point()
            if not urban_prep.contains(rep_pt):
                continue
            gap_m = float(main_t1_tree.query([rep_pt.x, rep_pt.y], k=1)[0]) if main_t1_tree is not None else 0.0
            first_oid = int(sorted(grp["osm_id"].unique())[0])
            did = _stable_id(f"{cid}-cisl", f"{comp_id}:{first_oid}")
            defects.append({
                "defect_id": did,
                "city_id": cid,
                "mode": "cycling",
                "defect_class": "cycle_disconnected_island",
                "osm_id": first_oid,
                "metric_value": round(tot_m, 1),
                "gap_m": round(gap_m, 1),
                "segment_count": int(len(grp)),
                "severity_score": round(min(100.0, 30.0 + tot_m / 20.0), 1),
                "summary": f"Disconnected dedicated bikeway island ({tot_m:.0f} m, {len(grp)} ways), {gap_m:.0f} m from main bike network",
                "geometry": rep_pt,
            })
    dedicated_main_pct = round(100.0 * t1_main_km / t1_km, 1) if t1_km > 0 else 0.0

    # Dedicated paved surface share
    t1_paved_km = float(t1_urban.loc[t1_urban["cycle_is_paved"], "urban_len_m"].sum()) / 1000.0
    dedicated_paved_pct = round(100.0 * t1_paved_km / t1_km, 1) if t1_km > 0 else 0.0

    # ------------------------------------------------------------------
    # CYCLING DEFECT CLASS 2: Unprotected >=50 km/h arterial gaps (>= 60 m)
    # ------------------------------------------------------------------
    art_urban = ways[ways["in_urban"] & ways["cycle_is_arterial"]].copy()
    t1_dens_xy = _densified_xy(t1_ways.geometry.to_numpy(), step_m=12.0)
    t1_tree = cKDTree(t1_dens_xy) if len(t1_dens_xy) > 0 else None

    gap_rows = []
    arterial_total_km = 0.0
    arterial_protected_km = 0.0
    arterial_gap_km = 0.0
    for row in art_urban.itertuples(index=False):
        ulen = float(row.urban_len_m)
        if ulen < 20.0:
            continue
        arterial_total_km += ulen / 1000.0
        protected = bool(row.cycle_has_onstreet_facility)
        if not protected and t1_tree is not None:
            pts = _densified_xy(np.array([row.geometry], dtype=object), step_m=15.0)
            if len(pts) > 0:
                d_cw, _ = t1_tree.query(pts, k=1)
                protected = float((d_cw <= 22.0).mean()) >= 0.5
        if protected:
            arterial_protected_km += ulen / 1000.0
        else:
            arterial_gap_km += ulen / 1000.0
            if ulen >= 60.0:
                clip_g = row.geometry.intersection(urban_union)
                if not clip_g.is_empty:
                    nm = str(getattr(row, "name", "") or "Unnamed arterial")
                    gap_rows.append({
                        "city_id": cid,
                        "osm_id": int(row.osm_id),
                        "highway": row.hw_clean,
                        "name": nm,
                        "length_m": round(ulen, 1),
                        "geometry": clip_g,
                    })
                    rep_pt = clip_g.representative_point()
                    if urban_prep.contains(rep_pt):
                        did = _stable_id(f"{cid}-cart", f"{row.osm_id}")
                        sw_note = " (inline sidewalk=* only; no bike lane/track)" if row.cycle_has_inline_sidewalk else " (no bike lane/track within 22 m)"
                        defects.append({
                            "defect_id": did,
                            "city_id": cid,
                            "mode": "cycling",
                            "defect_class": "cycle_arterial_stress_gap",
                            "osm_id": int(row.osm_id),
                            "metric_value": round(ulen, 1),
                            "gap_m": 0.0,
                            "segment_count": 1,
                            "severity_score": round(min(100.0, 45.0 + ulen / 10.0), 1),
                            "summary": f"Unprotected >=50 km/h {row.hw_clean} arterial ({nm}, {ulen:.0f} m){sw_note}",
                            "geometry": rep_pt,
                        })

    arterial_protected_pct = round(100.0 * arterial_protected_km / arterial_total_km, 1) if arterial_total_km > 0 else 0.0
    if gap_rows:
        gaps_gdf = gpd.GeoDataFrame(gap_rows, geometry="geometry", crs=crs)
        gaps_gdf = gaps_gdf[gaps_gdf.geom_type.isin(["LineString", "MultiLineString"])].sort_values(["length_m", "osm_id"], ascending=[False, True]).reset_index(drop=True)
        gaps_wgs84 = gaps_gdf.to_crs("EPSG:4326")
    else:
        gaps_gdf = gpd.GeoDataFrame(columns=["city_id", "osm_id", "highway", "name", "length_m", "geometry"], geometry="geometry", crs=crs)
        gaps_wgs84 = gaps_gdf.to_crs("EPSG:4326")

    # ------------------------------------------------------------------
    # CYCLING DEFECT CLASS 3: Steps / bicycle=dismount barriers on cycling corridors
    # ------------------------------------------------------------------
    barriers = ways[ways["in_urban"] & ((ways["hw_clean"] == "steps") | (ways["bike_clean"] == "dismount"))].copy()
    if len(barriers) > 0 and t1_tree is not None:
        b_pts = barriers.geometry.representative_point()
        b_xy_bar = np.column_stack([b_pts.x.to_numpy(), b_pts.y.to_numpy()])
        d_bar, _ = t1_tree.query(b_xy_bar, k=1)
        for row, pt, dist in zip(barriers.itertuples(index=False), b_pts, d_bar):
            if dist <= 15.0 and urban_prep.contains(pt):
                kind = "steps" if row.hw_clean == "steps" else "bicycle=dismount"
                did = _stable_id(f"{cid}-cbar", f"{row.osm_id}")
                defects.append({
                    "defect_id": did,
                    "city_id": cid,
                    "mode": "cycling",
                    "defect_class": "cycle_steps_barrier",
                    "osm_id": int(row.osm_id),
                    "metric_value": round(float(row.length_m), 1),
                    "gap_m": round(float(dist), 1),
                    "segment_count": 1,
                    "severity_score": 72.0 if kind == "steps" else 62.0,
                    "summary": f"Cycling barrier ({kind}, {row.length_m:.0f} m) within {dist:.1f} m of dedicated cycling path",
                    "geometry": pt,
                })

    # ------------------------------------------------------------------
    # CYCLING DEFECT CLASS 4: Official authoritative cycleway missing in OSM
    # ------------------------------------------------------------------
    auth_sources = set(policy.get("auth_cycleway_sources") or [])
    auth_subtypes = set(policy.get("auth_cycleway_subtypes") or [])
    auth_cyc = inputs.auth_network[
        inputs.auth_network["auth_source"].isin(auth_sources)
        | inputs.auth_network["auth_subtype"].isin(auth_subtypes)
    ].copy()
    from .conflation import _fast_clip_geoms
    keep_ac, clip_ac = _fast_clip_geoms(auth_cyc.geometry.to_numpy(), urban_union)
    auth_cyc = auth_cyc.loc[keep_ac].copy()
    auth_cyc["geometry"] = clip_ac[keep_ac]
    auth_cyc = auth_cyc[~auth_cyc.geometry.is_empty].copy()
    auth_cyc["length_m"] = auth_cyc.geometry.length
    auth_cyc_km = float(auth_cyc["length_m"].sum()) / 1000.0
    if len(auth_cyc) > 0 and t1_tree is not None:
        ac_pts = _densified_xy(auth_cyc.geometry.to_numpy(), step_m=15.0)
        d_ac, _ = t1_tree.query(ac_pts, k=1)
        auth_cyc_matched_pct = round(100.0 * float((d_ac <= 22.0).mean()), 1)
        for row in auth_cyc.itertuples(index=False):
            slen = float(row.length_m)
            if slen < 40.0:
                continue
            pts = _densified_xy(np.array([row.geometry], dtype=object), step_m=15.0)
            if len(pts) == 0:
                continue
            dists, _ = t1_tree.query(pts, k=1)
            unmatched = float((dists > 22.0).mean())
            if unmatched >= 0.60:
                rep_pt = row.geometry.representative_point()
                if urban_prep.contains(rep_pt):
                    did = _stable_id(f"{cid}-caut", f"{row.auth_source}:{row.auth_id}")
                    defects.append({
                        "defect_id": did,
                        "city_id": cid,
                        "mode": "cycling",
                        "defect_class": "cycle_auth_mismatch",
                        "osm_id": 0,
                        "metric_value": round(slen, 1),
                        "gap_m": round(float(np.median(dists)), 1),
                        "segment_count": 1,
                        "severity_score": round(min(95.0, 40.0 + slen / 10.0), 1),
                        "summary": f"Official {row.auth_source} ({row.auth_subtype}, {slen:.0f} m) is {unmatched*100:.0f}% missing from OSM dedicated bikeways",
                        "geometry": rep_pt,
                    })
    else:
        auth_cyc_matched_pct = 0.0

    # ------------------------------------------------------------------
    # CYCLING DEFECT CLASS 5: Rough / cobblestone / untagged dedicated cycling surface
    # ------------------------------------------------------------------
    for row in t1_urban.itertuples(index=False):
        ulen = float(row.urban_len_m)
        if ulen < 50.0:
            continue
        surf = row.surf_clean
        if row.cycle_is_rough or not surf:
            rep_pt = row.geometry.representative_point()
            if urban_prep.contains(rep_pt):
                reason = f"rough surface ({surf})" if surf else "missing surface tag"
                did = _stable_id(f"{cid}-csurf", f"{row.osm_id}")
                defects.append({
                    "defect_id": did,
                    "city_id": cid,
                    "mode": "cycling",
                    "defect_class": "cycle_rough_or_untagged_surface",
                    "osm_id": int(row.osm_id),
                    "metric_value": round(ulen, 1),
                    "gap_m": 0.0,
                    "segment_count": 1,
                    "severity_score": round(min(90.0, (50.0 if surf else 30.0) + ulen / 15.0), 1),
                    "summary": f"Dedicated {row.hw_clean} ({ulen:.0f} m) has {reason}",
                    "geometry": rep_pt,
                })

    # ------------------------------------------------------------------
    # 4. 3-Tier Cycling Accessibility + DEFECT CLASS 6 (Dedicated reach gap clusters)
    # ------------------------------------------------------------------
    b = buildings_scored.copy()
    b_pts = b.geometry.representative_point()
    b_xy = np.column_stack([b_pts.x.to_numpy(), b_pts.y.to_numpy()])
    pop = b["est_residents"].to_numpy(dtype=np.float64)
    tot_pop = float(pop.sum())

    if t1_tree is not None and len(b_xy) > 0:
        d_b_ded, _ = t1_tree.query(b_xy, k=1)
        b["dist_dedicated_cycle_m"] = np.round(d_b_ded, 1)
    else:
        b["dist_dedicated_cycle_m"] = 9999.0
    pop_near_ded_250m_pct = round(100.0 * float(pop[b["dist_dedicated_cycle_m"] <= 250.0].sum()) / tot_pop, 1) if tot_pop > 0 else 0.0

    # Aggregate underserved buildings (> 250 m from dedicated bikeway) into 500 m inhabited residential clusters (>= 50 residents)
    far_b = b[b["dist_dedicated_cycle_m"] > 250.0].copy()
    if len(far_b) > 0:
        fb_pts = far_b.geometry.representative_point()
        far_b["gx"] = (fb_pts.x.to_numpy() // 500.0).astype(int)
        far_b["gy"] = (fb_pts.y.to_numpy() // 500.0).astype(int)
        far_b["px"] = fb_pts.x.to_numpy()
        far_b["py"] = fb_pts.y.to_numpy()
        for (gx, gy), grp in far_b.groupby(["gx", "gy"], sort=True):
            r_sum = float(grp["est_residents"].sum())
            if r_sum < 50.0:
                continue
            w = np.maximum(grp["est_residents"].to_numpy(), 1.0)
            cx = float(np.average(grp["px"].to_numpy(), weights=w))
            cy = float(np.average(grp["py"].to_numpy(), weights=w))
            med_d = float(grp["dist_dedicated_cycle_m"].median())
            pt = Point(cx, cy)
            if not urban_prep.contains(pt):
                continue
            did = _stable_id(f"{cid}-crch", f"{gx}:{gy}")
            defects.append({
                "defect_id": did,
                "city_id": cid,
                "mode": "cycling",
                "defect_class": "cycle_dedicated_reach_gap",
                "osm_id": 0,
                "metric_value": round(med_d, 1),
                "gap_m": round(med_d, 1),
                "segment_count": int(len(grp)),
                "affected_residents": round(r_sum, 0),
                "severity_score": round(min(100.0, 35.0 + r_sum / 35.0 + med_d / 30.0), 1),
                "summary": f"Residential cluster (~{r_sum:.0f} residents, {len(grp)} buildings) is {med_d:.0f} m from nearest dedicated bikeway",
                "geometry": pt,
            })

    cyc_min_limit = int(params.get("canonical_cycle_minutes", 10))
    tr_t1 = _multi_source_cycle_minutes(t1_xy, t1_adj, inputs.transit_stops, b_xy)
    tr_t2 = np.minimum(tr_t1, _multi_source_cycle_minutes(t2_xy, t2_adj, inputs.transit_stops, b_xy))
    tr_t3 = np.minimum(tr_t2, _multi_source_cycle_minutes(t3_xy, t3_adj, inputs.transit_stops, b_xy))

    sc_t1 = _multi_source_cycle_minutes(t1_xy, t1_adj, inputs.schools, b_xy)
    sc_t2 = np.minimum(sc_t1, _multi_source_cycle_minutes(t2_xy, t2_adj, inputs.schools, b_xy))
    sc_t3 = np.minimum(sc_t2, _multi_source_cycle_minutes(t3_xy, t3_adj, inputs.schools, b_xy))

    b["bike_transit_t1_min"] = tr_t1
    b["bike_transit_t2_min"] = tr_t2
    b["bike_transit_t3_min"] = tr_t3
    b["bike_school_t1_min"] = sc_t1
    b["bike_school_t2_min"] = sc_t2
    b["bike_school_t3_min"] = sc_t3

    def _pct(arr: np.ndarray, lim: float) -> float:
        return round(100.0 * float(pop[arr <= lim].sum()) / tot_pop, 1) if tot_pop > 0 else 0.0

    tr_t1_pct, tr_t2_pct, tr_t3_pct = _pct(tr_t1, cyc_min_limit), _pct(tr_t2, cyc_min_limit), _pct(tr_t3, cyc_min_limit)
    sc_t1_pct, sc_t2_pct, sc_t3_pct = _pct(sc_t1, cyc_min_limit), _pct(sc_t2, cyc_min_limit), _pct(sc_t3, cyc_min_limit)

    # Assemble cycling defects GeoDataFrame with resident exposure + districts
    if defects:
        cdef = gpd.GeoDataFrame(defects, geometry="geometry", crs=crs)
    else:
        cdef = gpd.GeoDataFrame(
            columns=["defect_id", "city_id", "mode", "defect_class", "osm_id", "metric_value", "gap_m",
                     "segment_count", "affected_residents", "severity_score", "summary", "geometry"],
            geometry="geometry", crs=crs,
        )
    if "affected_residents" not in cdef.columns:
        cdef["affected_residents"] = np.nan
    if len(cdef) > 0 and len(b) > 0:
        b_tree = cKDTree(b_xy)
        d_xy = np.column_stack([cdef.geometry.x.to_numpy(), cdef.geometry.y.to_numpy()])
        need_pop = cdef["affected_residents"].isna().to_numpy()
        if np.any(need_pop):
            nbr_lists = b_tree.query_ball_point(d_xy[need_pop], r=200.0)
            cdef.loc[need_pop, "affected_residents"] = [round(float(pop[idxs].sum()), 0) if idxs else 0.0 for idxs in nbr_lists]
    cdef["affected_residents"] = cdef["affected_residents"].fillna(0.0).astype(float)

    dj = gpd.sjoin(cdef[["defect_id", "geometry"]], inputs.districts[["district_id", "district_name", "geometry"]], how="left", predicate="within")
    dj = dj.drop_duplicates(subset=["defect_id"]).set_index("defect_id")
    cdef["district_id"] = cdef["defect_id"].map(dj["district_id"]).fillna("outside")
    cdef["district_name"] = cdef["defect_id"].map(dj["district_name"]).fillna("Outside districts")
    cdef = cdef.sort_values(["defect_class", "severity_score", "defect_id"], ascending=[True, False, True]).reset_index(drop=True)
    cdef_wgs = cdef.to_crs("EPSG:4326")

    # 4 symmetric cycling sub-scores (0-100) + overall Cycling Quality Index
    continuity_score = round(0.5 * dedicated_main_pct + 0.5 * pop_near_ded_250m_pct, 1)
    protection_score = round(arterial_protected_pct, 1)
    register_surface_score = round(0.5 * dedicated_paved_pct + 0.5 * auth_cyc_matched_pct, 1)
    law_access_score = round(0.5 * tr_t2_pct + 0.5 * sc_t2_pct, 1)
    cycling_index = round(
        0.25 * continuity_score + 0.25 * protection_score + 0.20 * register_surface_score + 0.30 * law_access_score, 1
    )

    scorecard = {
        "city_id": cid,
        "city_name": cfg.name,
        "analysis_crs": f"EPSG:{crs}",
        "law_reference": policy.get("law_reference", ""),
        "dedicated_cycle_km": round(t1_km, 1),
        "dedicated_main_comp_pct": dedicated_main_pct,
        "dedicated_islands": dedicated_islands,
        "dedicated_paved_pct": dedicated_paved_pct,
        "auth_cycleway_km": round(auth_cyc_km, 1),
        "auth_cycleway_in_osm_pct": auth_cyc_matched_pct,
        "calm_street_km": round(calm_km, 1),
        "sidewalk_fallback_km": round(sw_fb_km, 1),
        "legal_low_stress_km": round(t2_km, 1),
        "everyday_practical_km": round(t3_km, 1),
        "arterial_total_km": round(arterial_total_km, 1),
        "arterial_protected_pct": arterial_protected_pct,
        "arterial_gap_km": round(arterial_gap_km, 1),
        "pop_within_250m_dedicated_pct": pop_near_ded_250m_pct,
        "cycling_defects_total": int(len(cdef)),
        "transit_10min_dedicated_pct": tr_t1_pct,
        "transit_10min_low_stress_pct": tr_t2_pct,
        "transit_10min_everyday_pct": tr_t3_pct,
        "school_10min_dedicated_pct": sc_t1_pct,
        "school_10min_low_stress_pct": sc_t2_pct,
        "school_10min_everyday_pct": sc_t3_pct,
        "continuity_score": continuity_score,
        "protection_score": protection_score,
        "register_surface_score": register_surface_score,
        "law_access_score": law_access_score,
        "cycling_quality_index": cycling_index,
    }

    # District-level cycling summary
    dist_rows = []
    for drow in inputs.districts.itertuples(index=False):
        dname = drow.district_name
        dgeom = drow.geometry
        area_km2 = round(float(dgeom.area) / 1e6, 2)
        sub_b = b[b["district_name"] == dname]
        sub_cd = cdef[cdef["district_name"] == dname]
        dpop = float(sub_b["est_residents"].sum())
        d_ded_km = float(t1_urban.loc[t1_urban.geometry.intersects(dgeom)].geometry.intersection(dgeom).length.sum()) / 1000.0
        d_gap_km = float(gaps_gdf.loc[gaps_gdf.geometry.intersects(dgeom)].geometry.intersection(dgeom).length.sum()) / 1000.0 if len(gaps_gdf) else 0.0
        dist_rows.append({
            "city_id": cid,
            "city_name": cfg.name,
            "district_name": dname,
            "residents_est": int(round(dpop)),
            "cycling_defects_total": int(len(sub_cd)),
            "cycling_defects_per_km2": round(len(sub_cd) / max(area_km2, 0.05), 1),
            "dedicated_cycle_km": round(d_ded_km, 2),
            "arterial_gap_km": round(d_gap_km, 2),
            "pop_near_dedicated_250m_pct": round(100.0 * float(sub_b.loc[sub_b["dist_dedicated_cycle_m"] <= 250.0, "est_residents"].sum()) / dpop, 1) if dpop > 0 else 0.0,
            "school_10min_dedicated_pct": round(100.0 * float(sub_b.loc[sub_b["bike_school_t1_min"] <= cyc_min_limit, "est_residents"].sum()) / dpop, 1) if dpop > 0 else 0.0,
            "school_10min_low_stress_pct": round(100.0 * float(sub_b.loc[sub_b["bike_school_t2_min"] <= cyc_min_limit, "est_residents"].sum()) / dpop, 1) if dpop > 0 else 0.0,
            "school_10min_everyday_pct": round(100.0 * float(sub_b.loc[sub_b["bike_school_t3_min"] <= cyc_min_limit, "est_residents"].sum()) / dpop, 1) if dpop > 0 else 0.0,
            "transit_10min_low_stress_pct": round(100.0 * float(sub_b.loc[sub_b["bike_transit_t2_min"] <= cyc_min_limit, "est_residents"].sum()) / dpop, 1) if dpop > 0 else 0.0,
        })
    dist_df = pd.DataFrame(dist_rows).sort_values(["cycling_defects_total", "arterial_gap_km", "district_name"], ascending=[False, False, True]).reset_index(drop=True)

    return CyclingAuditResult(
        scorecard=scorecard,
        district_summary=dist_df,
        defects_metric=cdef,
        defects_wgs84=cdef_wgs,
        stress_gaps_wgs84=gaps_wgs84,
        buildings_cycling=b,
    )
