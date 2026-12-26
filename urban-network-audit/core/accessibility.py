"""Dual-graph pedestrian accessibility impact engine (as-mapped OSM vs topology-repaired sensitivity).

Computes multi-source Dijkstra shortest-path walking distances (at 4.8 km/h = 80 m/min)
from every inhabited residential building to active GTFS transit stops and schools on:
  1. as_mapped: the raw OSM walkable graph (preserving real disconnects & un-noded gaps)
  2. repaired:  the same graph augmented with candidate repair bridges from topology defects (Classes 1-3)
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .network import WalkGraph


def _build_repaired_adj(graph: WalkGraph, bridges: list[tuple[int, int, float, str]]) -> csr_matrix:
    if not bridges:
        return graph.adj.copy()
    coo = graph.adj.tocoo()
    bu = np.array([b[0] for b in bridges], dtype=np.int32)
    bv = np.array([b[1] for b in bridges], dtype=np.int32)
    bl = np.array([b[2] for b in bridges], dtype=np.float64)

    rows = np.concatenate([coo.row, bu, bv])
    cols = np.concatenate([coo.col, bv, bu])
    data = np.concatenate([coo.data, bl, bl])
    df = pd.DataFrame({"r": rows, "c": cols, "w": data}).groupby(["r", "c"], as_index=False)["w"].min()
    n = graph.adj.shape[0]
    return csr_matrix((df["w"].to_numpy(), (df["r"].to_numpy(), df["c"].to_numpy())), shape=(n, n))


def _multi_source_walk_distance(
    adj: csr_matrix,
    node_tree: cKDTree,
    dest_gdf: gpd.GeoDataFrame,
    bldg_xy: np.ndarray,
    max_snap_m: float = 150.0,
) -> np.ndarray:
    """Measure walking distance (m) from each building point to the nearest destination point."""
    if len(dest_gdf) == 0 or len(bldg_xy) == 0:
        return np.full(len(bldg_xy), np.inf, dtype=np.float64)

    d_pts = dest_gdf.geometry.representative_point()
    d_xy = np.column_stack([d_pts.x.to_numpy(), d_pts.y.to_numpy()])
    dest_snap_d, dest_nodes = node_tree.query(d_xy, k=1)

    # Multi-source shortest path from every destination's nearest graph node
    # (account for off-path snap distance at destination via virtual super-source or per-node min)
    valid_d = dest_snap_d <= max_snap_m
    if not np.any(valid_d):
        return np.full(len(bldg_xy), np.inf, dtype=np.float64)

    # Add a super-source node N connected to each valid destination node with edge weight = dest_snap_d
    n = adj.shape[0]
    src_nodes = dest_nodes[valid_d].astype(np.int32)
    src_weights = np.maximum(dest_snap_d[valid_d].astype(np.float64), 0.1)
    # Deduplicate destination node keeping minimum snap distance
    s_df = pd.DataFrame({"node": src_nodes, "w": src_weights}).groupby("node", as_index=False)["w"].min()

    coo = adj.tocoo()
    super_idx = n
    rows = np.concatenate([coo.row, np.full(len(s_df), super_idx, dtype=np.int32), s_df["node"].to_numpy()])
    cols = np.concatenate([coo.col, s_df["node"].to_numpy(), np.full(len(s_df), super_idx, dtype=np.int32)])
    data = np.concatenate([coo.data, s_df["w"].to_numpy(), s_df["w"].to_numpy()])
    aug = csr_matrix((data, (rows, cols)), shape=(n + 1, n + 1))

    node_dist = dijkstra(aug, directed=False, indices=super_idx)[:n]

    b_snap_d, b_nodes = node_tree.query(bldg_xy, k=1)
    total_d = b_snap_d + node_dist[b_nodes]
    total_d = np.where(b_snap_d <= 250.0, total_d, np.inf)
    return total_d


def evaluate_accessibility_impact(
    graph: WalkGraph,
    bridges: list[tuple[int, int, float, str]],
    buildings: gpd.GeoDataFrame,
    transit_stops: gpd.GeoDataFrame,
    schools: gpd.GeoDataFrame,
    params: dict,
) -> tuple[gpd.GeoDataFrame, dict]:
    """Evaluate walking accessibility on as-mapped OSM vs topology-repaired sensitivity graphs."""
    walk_speed_m_per_min = float(params.get("walk_speed_kmh", 4.8)) * 1000.0 / 60.0
    transit_thresholds = [int(x) for x in params.get("transit_walk_minutes", [5, 10])]
    school_thresholds = [int(x) for x in params.get("school_walk_minutes", [10, 15, 20])]
    canon_transit_min = int(params.get("canonical_transit_minutes", 5))
    canon_school_min = int(params.get("canonical_school_minutes", 15))

    b = buildings.copy()
    b_pts = b.geometry.representative_point()
    b_xy = np.column_stack([b_pts.x.to_numpy(), b_pts.y.to_numpy()])

    node_tree = cKDTree(graph.node_xy)
    repaired_adj = _build_repaired_adj(graph, bridges)

    # Measure distances on both graphs
    t_raw_m = _multi_source_walk_distance(graph.adj, node_tree, transit_stops, b_xy)
    t_rep_m = _multi_source_walk_distance(repaired_adj, node_tree, transit_stops, b_xy)
    s_raw_m = _multi_source_walk_distance(graph.adj, node_tree, schools, b_xy)
    s_rep_m = _multi_source_walk_distance(repaired_adj, node_tree, schools, b_xy)

    # Guarantee monotonicity (repaired graph adds edges only, so distance <= raw)
    t_rep_m = np.minimum(t_raw_m, t_rep_m)
    s_rep_m = np.minimum(s_raw_m, s_rep_m)

    b["transit_raw_min"] = np.round(np.where(np.isfinite(t_raw_m), t_raw_m / walk_speed_m_per_min, 999.0), 2)
    b["transit_rep_min"] = np.round(np.where(np.isfinite(t_rep_m), t_rep_m / walk_speed_m_per_min, 999.0), 2)
    b["transit_saved_min"] = np.round(np.maximum(0.0, b["transit_raw_min"] - b["transit_rep_min"]), 2)

    b["school_raw_min"] = np.round(np.where(np.isfinite(s_raw_m), s_raw_m / walk_speed_m_per_min, 999.0), 2)
    b["school_rep_min"] = np.round(np.where(np.isfinite(s_rep_m), s_rep_m / walk_speed_m_per_min, 999.0), 2)
    b["school_saved_min"] = np.round(np.maximum(0.0, b["school_raw_min"] - b["school_rep_min"]), 2)

    pop = b["est_residents"].to_numpy(dtype=np.float64)
    total_pop = float(pop.sum())

    def _served_pct(minutes_arr: np.ndarray, limit_min: int) -> float:
        if total_pop <= 0:
            return 0.0
        return round(100.0 * float(pop[minutes_arr <= limit_min].sum()) / total_pop, 2)

    def _weighted_median(minutes_arr: np.ndarray) -> float:
        valid = np.isfinite(minutes_arr) & (minutes_arr < 900) & (pop > 0)
        if not np.any(valid):
            return 0.0
        vals = minutes_arr[valid]
        w = pop[valid]
        order = np.argsort(vals)
        vals, w = vals[order], w[order]
        cum = np.cumsum(w)
        idx = int(np.searchsorted(cum, 0.5 * cum[-1]))
        return round(float(vals[min(idx, len(vals) - 1)]), 2)

    t_raw = b["transit_raw_min"].to_numpy()
    t_rep = b["transit_rep_min"].to_numpy()
    s_raw = b["school_raw_min"].to_numpy()
    s_rep = b["school_rep_min"].to_numpy()

    transit_improved_pop = round(float(pop[(b["transit_saved_min"] >= 0.5)].sum()), 0)
    school_improved_pop = round(float(pop[(b["school_saved_min"] >= 0.5)].sum()), 0)
    transit_newly_served_pop = round(float(pop[(t_raw > canon_transit_min) & (t_rep <= canon_transit_min)].sum()), 0)
    school_newly_served_pop = round(float(pop[(s_raw > canon_school_min) & (s_rep <= canon_school_min)].sum()), 0)

    summary = {
        "walk_speed_kmh": float(params.get("walk_speed_kmh", 4.8)),
        "bridges_applied": int(len(bridges)),
        "transit_stops_count": int(len(transit_stops)),
        "schools_count": int(len(schools)),
        "transit_raw_served_pct": {str(m): _served_pct(t_raw, m) for m in transit_thresholds},
        "transit_rep_served_pct": {str(m): _served_pct(t_rep, m) for m in transit_thresholds},
        "school_raw_served_pct": {str(m): _served_pct(s_raw, m) for m in school_thresholds},
        "school_rep_served_pct": {str(m): _served_pct(s_rep, m) for m in school_thresholds},
        "canonical_transit_min": canon_transit_min,
        "canonical_school_min": canon_school_min,
        "transit_median_raw_min": _weighted_median(t_raw),
        "transit_median_rep_min": _weighted_median(t_rep),
        "school_median_raw_min": _weighted_median(s_raw),
        "school_median_rep_min": _weighted_median(s_rep),
        "transit_improved_residents": transit_improved_pop,
        "school_improved_residents": school_improved_pop,
        "transit_newly_served_residents": transit_newly_served_pop,
        "school_newly_served_residents": school_newly_served_pop,
    }
    return b, summary
