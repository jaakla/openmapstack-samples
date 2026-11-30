"""OSM walkable graph construction and topology defect detectors (Classes 1, 2, 3).

All geometric and distance computations operate strictly in the city's local metric
projected CRS (analysis_crs). Exact OSM node IDs are used for graph connectivity so
un-noded geometric intersections are preserved as genuine routing disconnects.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

DEDICATED_WALKWAY_HW = {"footway", "path", "pedestrian", "steps", "cycleway", "corridor"}
WALKABLE_STREET_HW = {
    "living_street", "residential", "unclassified", "service",
    "tertiary", "tertiary_link", "secondary", "secondary_link",
    "primary", "primary_link", "track",
}
CARRIAGEWAY_HW = {
    "primary", "primary_link", "secondary", "secondary_link",
    "tertiary", "tertiary_link", "unclassified", "residential", "trunk", "trunk_link",
}
DENIED_VALUES = {"no", "private", "use_sidepath"}


@dataclass
class WalkGraph:
    node_ids: np.ndarray          # int64 OSM node IDs (length N)
    node_index: dict[int, int]    # osm_node_id -> 0..N-1
    node_xy: np.ndarray           # float64 (N, 2) in analysis_crs
    node_is_walkway: np.ndarray   # bool (N,) touches a dedicated walkway
    node_is_street: np.ndarray    # bool (N,) touches a walkable street
    node_layer: np.ndarray        # int8 (N,) predominant OSM layer (0 default)
    adj: csr_matrix               # symmetric sparse graph (weights = length_m)
    component_id: np.ndarray      # int32 (N,) connected component id
    main_component: int           # int id of largest connected component
    edge_u: np.ndarray            # int32 source node idx
    edge_v: np.ndarray            # int32 target node idx
    edge_len: np.ndarray          # float64 edge length m
    edge_osm_id: np.ndarray       # int64 way osm_id
    edge_is_walkway: np.ndarray   # bool
    walkable_ways: gpd.GeoDataFrame
    carriageways: gpd.GeoDataFrame
    urban_union: object           # shapely geometry (city districts union)


def _clean_str(val) -> str:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return ""
    return str(val).strip().lower()


def _parse_layer(val, bridge, tunnel) -> int:
    s = _clean_str(val)
    if s:
        try:
            return int(float(s.split(";")[0]))
        except ValueError:
            pass
    if _clean_str(bridge) in ("yes", "viaduct", "boardwalk", "cantilever"):
        return 1
    if _clean_str(tunnel) in ("yes", "building_passage", "culvert"):
        return -1
    return 0


def classify_osm_ways(osm_ways: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    df = osm_ways.copy()
    hw = df["highway"].map(_clean_str)
    foot = df["foot"].map(_clean_str) if "foot" in df.columns else pd.Series("", index=df.index)
    access = df["access"].map(_clean_str) if "access" in df.columns else pd.Series("", index=df.index)
    sidewalk = df["sidewalk"].map(_clean_str) if "sidewalk" in df.columns else pd.Series("", index=df.index)
    sw_l = df["sidewalk_left"].map(_clean_str) if "sidewalk_left" in df.columns else pd.Series("", index=df.index)
    sw_r = df["sidewalk_right"].map(_clean_str) if "sidewalk_right" in df.columns else pd.Series("", index=df.index)
    sw_b = df["sidewalk_both"].map(_clean_str) if "sidewalk_both" in df.columns else pd.Series("", index=df.index)
    footway = df["footway"].map(_clean_str) if "footway" in df.columns else pd.Series("", index=df.index)
    bridge = df["bridge"].map(_clean_str) if "bridge" in df.columns else pd.Series("", index=df.index)
    tunnel = df["tunnel"].map(_clean_str) if "tunnel" in df.columns else pd.Series("", index=df.index)
    layer = df["layer"] if "layer" in df.columns else pd.Series(None, index=df.index)

    foot_denied = foot.isin(DENIED_VALUES)
    access_denied = access.isin({"no", "private"}) & ~foot.isin({"yes", "designated", "permissive"})

    # Respect OSM pedestrian access semantics: exclude ways with foot=no/private/use_sidepath or
    # access=no/private. Keep streets tagged sidewalk=separate (without foot=use_sidepath) connected
    # so road intersections, slip-lanes, and driveways are not artificially severed into false islands.
    is_dedicated = hw.isin(DEDICATED_WALKWAY_HW) & ~foot_denied & ~access_denied
    is_walk_street = hw.isin(WALKABLE_STREET_HW) & ~foot_denied & ~access_denied
    is_walkable = is_dedicated | is_walk_street
    is_carriageway = hw.isin(CARRIAGEWAY_HW)
    is_crossing_way = (footway == "crossing") | (
        df["crossing"].map(_clean_str).ne("") if "crossing" in df.columns else False
    )

    df["hw_clean"] = hw
    df["is_dedicated_walkway"] = is_dedicated
    df["is_walkable_street"] = is_walk_street
    df["is_walkable"] = is_walkable
    df["is_carriageway"] = is_carriageway
    df["is_crossing_way"] = is_crossing_way
    df["level_int"] = [
        _parse_layer(lv, br, tn) for lv, br, tn in zip(layer, bridge, tunnel)
    ]
    df["length_m"] = df.geometry.length
    return df


def build_walk_graph(osm_ways: gpd.GeoDataFrame, districts: gpd.GeoDataFrame) -> WalkGraph:
    classified = classify_osm_ways(osm_ways)
    walkable = classified[classified["is_walkable"]].copy().reset_index(drop=True)
    carriageways = classified[classified["is_carriageway"]].copy().reset_index(drop=True)
    urban_union = districts.geometry.union_all()

    node_xy_map: dict[int, tuple[float, float]] = {}
    node_walkway: dict[int, bool] = {}
    node_street: dict[int, bool] = {}
    node_level: dict[int, int] = {}

    raw_u: list[int] = []
    raw_v: list[int] = []
    raw_len: list[float] = []
    raw_osm: list[int] = []
    raw_is_w: list[bool] = []

    for row in walkable.itertuples(index=False):
        geom = row.geometry
        if geom is None or geom.is_empty or geom.geom_type != "LineString":
            continue
        coords = list(geom.coords)
        nids = json.loads(row.node_ids) if isinstance(row.node_ids, str) else list(row.node_ids)
        if len(coords) != len(nids) or len(nids) < 2:
            continue
        is_w = bool(row.is_dedicated_walkway)
        is_s = bool(row.is_walkable_street)
        lv = int(row.level_int)
        oid = int(row.osm_id)
        for nid, (x, y) in zip(nids, coords):
            nid_i = int(nid)
            if nid_i not in node_xy_map:
                node_xy_map[nid_i] = (float(x), float(y))
                node_walkway[nid_i] = is_w
                node_street[nid_i] = is_s
                node_level[nid_i] = lv
            else:
                if is_w:
                    node_walkway[nid_i] = True
                if is_s:
                    node_street[nid_i] = True
                if lv == 0:
                    node_level[nid_i] = 0
        for i in range(len(nids) - 1):
            a, b = int(nids[i]), int(nids[i + 1])
            if a == b:
                continue
            dx = coords[i + 1][0] - coords[i][0]
            dy = coords[i + 1][1] - coords[i][1]
            seg_len = float(np.hypot(dx, dy))
            if seg_len < 0.05:
                seg_len = 0.05
            raw_u.append(a)
            raw_v.append(b)
            raw_len.append(seg_len)
            raw_osm.append(oid)
            raw_is_w.append(is_w)

    sorted_nids = np.array(sorted(node_xy_map.keys()), dtype=np.int64)
    node_index = {int(nid): idx for idx, nid in enumerate(sorted_nids)}
    n = len(sorted_nids)
    node_xy = np.array([node_xy_map[int(nid)] for nid in sorted_nids], dtype=np.float64)
    n_walk = np.array([node_walkway[int(nid)] for nid in sorted_nids], dtype=bool)
    n_street = np.array([node_street[int(nid)] for nid in sorted_nids], dtype=bool)
    n_lvl = np.array([node_level[int(nid)] for nid in sorted_nids], dtype=np.int8)

    eu = np.array([node_index[a] for a in raw_u], dtype=np.int32)
    ev = np.array([node_index[b] for b in raw_v], dtype=np.int32)
    el = np.array(raw_len, dtype=np.float64)
    eo = np.array(raw_osm, dtype=np.int64)
    ew = np.array(raw_is_w, dtype=bool)

    rows = np.concatenate([eu, ev])
    cols = np.concatenate([ev, eu])
    data = np.concatenate([el, el])
    # Take minimum edge weight if parallel edges exist between same pair of nodes
    adj_df = pd.DataFrame({"r": rows, "c": cols, "w": data}).groupby(["r", "c"], as_index=False)["w"].min()
    adj = csr_matrix((adj_df["w"].to_numpy(), (adj_df["r"].to_numpy(), adj_df["c"].to_numpy())), shape=(n, n))

    n_comp, labels = connected_components(adj, directed=False)
    comp_sizes = np.bincount(labels)
    main_comp = int(np.argmax(comp_sizes))

    # Tag each walkable way with its component and whether it's in main component
    way_comp = []
    for row in walkable.itertuples(index=False):
        sid = int(row.start_node_id)
        if sid in node_index:
            way_comp.append(int(labels[node_index[sid]]))
        else:
            way_comp.append(-1)
    walkable["component_id"] = way_comp
    walkable["in_main_component"] = walkable["component_id"] == main_comp

    return WalkGraph(
        node_ids=sorted_nids,
        node_index=node_index,
        node_xy=node_xy,
        node_is_walkway=n_walk,
        node_is_street=n_street,
        node_layer=n_lvl,
        adj=adj,
        component_id=labels.astype(np.int32),
        main_component=main_comp,
        edge_u=eu,
        edge_v=ev,
        edge_len=el,
        edge_osm_id=eo,
        edge_is_walkway=ew,
        walkable_ways=walkable,
        carriageways=carriageways,
        urban_union=urban_union,
    )


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"


def detect_topology_defects(
    city_id: str,
    graph: WalkGraph,
    osm_crossings: gpd.GeoDataFrame,
    params: dict,
) -> tuple[list[dict], list[tuple[int, int, float, str]]]:
    """Detect Classes 1-3 topology defects and return (defect_records, candidate_repair_bridges).

    Each candidate_repair_bridge is (node_idx_u, node_idx_v, length_m, defect_id).
    """
    defects: list[dict] = []
    bridges: list[tuple[int, int, float, str]] = []

    urban_prep = shapely.prepared.prep(graph.urban_union)
    crs_epsg = graph.walkable_ways.crs.to_epsg()

    # Main-component KDTree for nearest-main distance queries
    main_mask = graph.component_id == graph.main_component
    main_indices = np.nonzero(main_mask)[0]
    main_tree = cKDTree(graph.node_xy[main_indices])

    # Node degrees in the walkable graph
    degrees = np.diff(graph.adj.indptr)

    # ------------------------------------------------------------------
    # CLASS 1: Disconnected walkway islands / fragments
    # ------------------------------------------------------------------
    min_island_m = float(params.get("min_island_length_m", 15.0))
    max_island_bridge_m = float(params.get("max_island_bridge_m", 25.0))

    iso_ways = graph.walkable_ways[~graph.walkable_ways["in_main_component"]].copy()
    if len(iso_ways) > 0:
        for cid, grp in iso_ways.groupby("component_id", sort=True):
            total_len = float(grp["length_m"].sum())
            if total_len < min_island_m:
                continue
            union_geom = grp.geometry.union_all()
            rep_pt = union_geom.representative_point()
            if not urban_prep.contains(rep_pt):
                continue
            # Find closest node in this island to the main component
            comp_nodes = np.nonzero(graph.component_id == cid)[0]
            dists, nn_pos = main_tree.query(graph.node_xy[comp_nodes], k=1)
            best_i = int(np.argmin(dists))
            gap_m = float(dists[best_i])
            u_idx = int(comp_nodes[best_i])
            v_idx = int(main_indices[int(nn_pos[best_i])])
            osm_ids = sorted(int(x) for x in grp["osm_id"].unique())
            did = _stable_id(f"{city_id}-isl", f"{cid}:{osm_ids[0]}")
            hw_mix = ",".join(sorted(grp["hw_clean"].unique())[:3])
            defects.append({
                "defect_id": did,
                "city_id": city_id,
                "defect_class": "disconnected_island",
                "osm_id": int(osm_ids[0]),
                "metric_value": round(total_len, 1),
                "gap_m": round(gap_m, 1),
                "segment_count": int(len(grp)),
                "severity_score": round(min(100.0, 20.0 + total_len / 5.0), 1),
                "summary": f"Isolated {hw_mix} fragment ({total_len:.0f} m, {len(grp)} ways), {gap_m:.1f} m from main network",
                "geometry": rep_pt,
            })
            if gap_m <= max_island_bridge_m:
                bridges.append((u_idx, v_idx, max(gap_m, 1.0), did))

    # ------------------------------------------------------------------
    # Helper: ultra-fast bounded local Dijkstra (touches only nodes <= limit_m)
    # ------------------------------------------------------------------
    import heapq
    indptr = graph.adj.indptr
    indices_arr = graph.adj.indices
    weights_arr = graph.adj.data

    def _graph_dist_exceeds(u: int, v: int, limit_m: float) -> tuple[bool, float]:
        if graph.component_id[u] != graph.component_id[v]:
            return True, float("inf")
        pq = [(0.0, u)]
        best = {u: 0.0}
        while pq:
            d, cur = heapq.heappop(pq)
            if cur == v:
                return d > limit_m, d
            if d > limit_m:
                break
            if d > best.get(cur, 1e18):
                continue
            start, end = indptr[cur], indptr[cur + 1]
            for pos in range(start, end):
                nxt = int(indices_arr[pos])
                nd = d + float(weights_arr[pos])
                if nd <= limit_m and nd < best.get(nxt, 1e18):
                    best[nxt] = nd
                    heapq.heappush(pq, (nd, nxt))
        return True, float("inf")

    # Build crossing-node exclusion tree (don't flag near already mapped crossings)
    if len(osm_crossings) > 0:
        cx_xy = np.column_stack([osm_crossings.geometry.x.to_numpy(), osm_crossings.geometry.y.to_numpy()])
        crossing_tree = cKDTree(cx_xy)
    else:
        crossing_tree = None

    # Carriageway STRtree for crossing intersection check
    cw_geoms = graph.carriageways.geometry.to_numpy()
    cw_tree = shapely.STRtree(cw_geoms) if len(cw_geoms) > 0 else None

    # Identify dedicated-walkway-only dead-ends (degree == 1, on walkway, not on street, level == 0)
    # Exclude endpoints that belong to already-mapped crossing ways or building-entrance steps
    crossing_way_nids = set()
    for row in graph.walkable_ways[graph.walkable_ways["is_crossing_way"] | (graph.walkable_ways["hw_clean"] == "steps")].itertuples(index=False):
        crossing_way_nids.add(int(row.start_node_id))
        crossing_way_nids.add(int(row.end_node_id))

    dead_ends = []
    for idx in range(len(graph.node_ids)):
        if degrees[idx] != 1:
            continue
        if graph.node_layer[idx] != 0:
            continue
        pt = Point(graph.node_xy[idx, 0], graph.node_xy[idx, 1])
        if not urban_prep.contains(pt):
            continue
        dead_ends.append(idx)
    dead_ends_arr = np.array(dead_ends, dtype=np.int32)

    # Full node KDTree for candidate pairing
    all_node_tree = cKDTree(graph.node_xy)

    # ------------------------------------------------------------------
    # CLASS 2: Missing road crossings
    # ------------------------------------------------------------------
    min_cross_m = float(params.get("min_crossing_gap_m", 6.0))
    max_cross_m = float(params.get("max_crossing_gap_m", 26.0))
    detour_cross_m = float(params.get("crossing_detour_threshold_m", 120.0))

    walkway_dead_ends = [
        int(i) for i in dead_ends_arr
        if graph.node_is_walkway[i] and not graph.node_is_street[i]
        and int(graph.node_ids[i]) not in crossing_way_nids
    ]

    seen_cross_pairs: set[tuple[int, int]] = set()
    used_cross_nodes: set[int] = set()

    # Map node_idx -> one incident osm_id for traceability
    node_osm = {}
    for u_i, v_i, oid in zip(graph.edge_u, graph.edge_v, graph.edge_osm_id):
        node_osm.setdefault(int(u_i), int(oid))
        node_osm.setdefault(int(v_i), int(oid))

    if cw_tree is not None and walkway_dead_ends:
        for u in walkway_dead_ends:
            if u in used_cross_nodes:
                continue
            ux, uy = graph.node_xy[u]
            if crossing_tree is not None and crossing_tree.query([ux, uy], k=1)[0] < 14.0:
                continue
            # Candidate opposite walkway nodes within crossing span
            nbrs = all_node_tree.query_ball_point([ux, uy], r=max_cross_m)
            best_v = None
            best_gap = 1e9
            best_detour = 0.0
            for v in nbrs:
                if v == u or v in used_cross_nodes:
                    continue
                if not graph.node_is_walkway[v] or graph.node_layer[v] != 0:
                    continue
                if int(graph.node_ids[v]) in crossing_way_nids:
                    continue
                vx, vy = graph.node_xy[v]
                gap = float(np.hypot(vx - ux, vy - uy))
                if gap < min_cross_m or gap > max_cross_m or gap >= best_gap:
                    continue
                if crossing_tree is not None and crossing_tree.query([(ux + vx) / 2, (uy + vy) / 2], k=1)[0] < 14.0:
                    continue
                chord = LineString([(ux, uy), (vx, vy)])
                # Must cross an urban carriageway
                hits = cw_tree.query(chord, predicate="intersects")
                if len(hits) == 0:
                    continue
                exceeds, detour = _graph_dist_exceeds(u, v, detour_cross_m)
                if not exceeds:
                    continue
                best_v = v
                best_gap = gap
                best_detour = detour
            if best_v is not None:
                pair = (min(u, best_v), max(u, best_v))
                if pair in seen_cross_pairs:
                    continue
                seen_cross_pairs.add(pair)
                used_cross_nodes.add(u)
                used_cross_nodes.add(best_v)
                mx = 0.5 * (graph.node_xy[u, 0] + graph.node_xy[best_v, 0])
                my = 0.5 * (graph.node_xy[u, 1] + graph.node_xy[best_v, 1])
                did = _stable_id(f"{city_id}-crs", f"{graph.node_ids[pair[0]]}:{graph.node_ids[pair[1]]}")
                detour_txt = "disconnected" if not np.isfinite(best_detour) else f">{detour_cross_m:.0f} m detour"
                defects.append({
                    "defect_id": did,
                    "city_id": city_id,
                    "defect_class": "missing_crossing",
                    "osm_id": node_osm.get(u, 0),
                    "metric_value": round(best_gap, 1),
                    "gap_m": round(best_gap, 1),
                    "segment_count": 2,
                    "severity_score": round(85.0 if not np.isfinite(best_detour) else 65.0, 1),
                    "summary": f"Walkway dead-end stops across carriageway ({best_gap:.1f} m span, {detour_txt})",
                    "geometry": Point(mx, my),
                })
                bridges.append((u, best_v, best_gap, did))

    # ------------------------------------------------------------------
    # CLASS 3: Near-miss / un-noded intersections & dangling ends
    # ------------------------------------------------------------------
    min_nm_m = float(params.get("min_near_miss_m", 0.3))
    max_nm_m = float(params.get("max_near_miss_m", 6.0))
    detour_nm_m = float(params.get("near_miss_detour_threshold_m", 80.0))

    seen_nm_pairs: set[tuple[int, int]] = set()
    used_nm_nodes: set[int] = set()

    # 3a. Dangling near-miss nodes (dead-end within 0.3-6.0 m of another walkable node, same level, >80m graph detour)
    for u in dead_ends_arr:
        u = int(u)
        if u in used_nm_nodes or u in used_cross_nodes:
            continue
        ux, uy = graph.node_xy[u]
        nbrs = all_node_tree.query_ball_point([ux, uy], r=max_nm_m)
        best_v = None
        best_gap = 1e9
        best_detour = 0.0
        for v in nbrs:
            if v == u or graph.node_layer[v] != 0:
                continue
            vx, vy = graph.node_xy[v]
            gap = float(np.hypot(vx - ux, vy - uy))
            if gap < min_nm_m or gap > max_nm_m or gap >= best_gap:
                continue
            exceeds, detour = _graph_dist_exceeds(u, v, detour_nm_m)
            if not exceeds:
                continue
            best_v = v
            best_gap = gap
            best_detour = detour
        if best_v is not None:
            pair = (min(u, best_v), max(u, best_v))
            if pair in seen_nm_pairs:
                continue
            seen_nm_pairs.add(pair)
            used_nm_nodes.add(u)
            mx = 0.5 * (graph.node_xy[u, 0] + graph.node_xy[best_v, 0])
            my = 0.5 * (graph.node_xy[u, 1] + graph.node_xy[best_v, 1])
            did = _stable_id(f"{city_id}-nm", f"dangle:{graph.node_ids[pair[0]]}:{graph.node_ids[pair[1]]}")
            detour_txt = "disconnected" if not np.isfinite(best_detour) else f">{detour_nm_m:.0f} m detour"
            defects.append({
                "defect_id": did,
                "city_id": city_id,
                "defect_class": "near_miss_node",
                "osm_id": node_osm.get(u, 0),
                "metric_value": round(best_gap, 2),
                "gap_m": round(best_gap, 2),
                "segment_count": 2,
                "severity_score": round(80.0 if not np.isfinite(best_detour) else 55.0, 1),
                "summary": f"Dangling near-miss endpoint ({best_gap:.1f} m gap, {detour_txt})",
                "geometry": Point(mx, my),
            })
            bridges.append((u, best_v, max(best_gap, 0.5), did))

    # 3b. Un-noded same-level walkable crossings (two level-0 walkable ways crossing without a shared OSM node)
    lvl0 = graph.walkable_ways[graph.walkable_ways["level_int"] == 0].reset_index(drop=True)
    if len(lvl0) > 0:
        geoms = lvl0.geometry.to_numpy()
        w_nids = [set(json.loads(x)) if isinstance(x, str) else set(x) for x in lvl0["node_ids"]]
        w_oids = lvl0["osm_id"].to_numpy()
        stree = shapely.STRtree(geoms)
        pairs_i, pairs_j = stree.query(geoms, predicate="crosses")
        seen_way_pairs: set[tuple[int, int]] = set()
        for i, j in zip(pairs_i, pairs_j):
            if i >= j:
                continue
            if w_nids[i] & w_nids[j]:
                continue
            oid_a, oid_b = int(w_oids[i]), int(w_oids[j])
            wp = (min(oid_a, oid_b), max(oid_a, oid_b))
            if wp in seen_way_pairs:
                continue
            seen_way_pairs.add(wp)
            inter = geoms[i].intersection(geoms[j])
            if inter.is_empty:
                continue
            pt = inter if inter.geom_type == "Point" else inter.representative_point()
            if not urban_prep.contains(pt):
                continue
            # Verify routing detour between nearest nodes of way i and way j exceeds threshold
            n_i = [graph.node_index[nid] for nid in w_nids[i] if nid in graph.node_index]
            n_j = [graph.node_index[nid] for nid in w_nids[j] if nid in graph.node_index]
            if not n_i or not n_j:
                continue
            px, py = pt.x, pt.y
            u = min(n_i, key=lambda idx: (graph.node_xy[idx, 0] - px) ** 2 + (graph.node_xy[idx, 1] - py) ** 2)
            v = min(n_j, key=lambda idx: (graph.node_xy[idx, 0] - px) ** 2 + (graph.node_xy[idx, 1] - py) ** 2)
            exceeds, detour = _graph_dist_exceeds(u, v, detour_nm_m)
            if not exceeds:
                continue
            did = _stable_id(f"{city_id}-nm", f"unnoded:{wp[0]}:{wp[1]}")
            detour_txt = "disconnected" if not np.isfinite(detour) else f">{detour_nm_m:.0f} m detour"
            defects.append({
                "defect_id": did,
                "city_id": city_id,
                "defect_class": "near_miss_node",
                "osm_id": wp[0],
                "metric_value": 0.0,
                "gap_m": 0.0,
                "segment_count": 2,
                "severity_score": round(82.0 if not np.isfinite(detour) else 60.0, 1),
                "summary": f"Un-noded level-0 crossing of ways {wp[0]} & {wp[1]} ({detour_txt})",
                "geometry": pt,
            })
            uv_dist = float(np.hypot(*(graph.node_xy[u] - graph.node_xy[v])))
            bridges.append((u, v, max(uv_dist, 1.0), did))

    return defects, bridges
