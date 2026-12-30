"""Footprint matching between a reference set and a candidate set.

All geometry must already be in a metric CRS (the pipeline uses EPSG:3301).
The module has no file access and no project knowledge, so the rules can be
tested on small hand-made cases (see tests/).

The rule, in three steps:

1. Link.  Two footprints are linked when their overlap is at least
   ``link_share`` of the smaller footprint and at least ``min_overlap_m2``.
   Measuring against the smaller one catches annexes and terrace houses;
   the share ignores slivers along shared walls.
2. Group.  Linked footprints form connected groups: one to one (1:1), one
   reference with several candidates (1:n), several references with one
   candidate (n:1), or several with several (n:m).  A terrace drawn as one
   polygon in one dataset and as ten in the other is one group, not an error.
3. Class.  A footprint is ``matched`` when its linked partners together
   cover at least ``cover_share`` of its area, ``partial`` when it is linked
   but covered less, and ``unlinked`` when nothing is linked to it.  "Together"
   is the union of the partners: where two partners overlap each other, the
   shared part counts once, so the covered share never exceeds 1.  A footprint
   can overlap another one and still be unlinked, when the overlap is below
   the link rule.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

MATCHED, PARTIAL, UNLINKED = "matched", "partial", "unlinked"
GROUP_KINDS = ("1:1", "1:n", "n:1", "n:m")


@dataclass
class Match:
    """Result of matching ``n_ref`` reference and ``n_cand`` candidate footprints."""

    pair_ref: np.ndarray        # index of the reference footprint of every link
    pair_cand: np.ndarray       # index of the candidate footprint of every link
    pair_area: np.ndarray       # overlap area of every link, m2
    ref_area: np.ndarray
    cand_area: np.ndarray
    ref_cover: np.ndarray       # share of the reference footprint covered by linked candidates
    cand_cover: np.ndarray      # share of the candidate footprint covered by linked references
    ref_links: np.ndarray       # number of links of every reference footprint
    cand_links: np.ndarray
    ref_group: np.ndarray       # group label; -1 for footprints without a link
    cand_group: np.ndarray
    group_kind: dict            # group label -> "1:1" | "1:n" | "n:1" | "n:m"
    cover_share: float

    @property
    def ref_class(self) -> np.ndarray:
        return classify(self.ref_links, self.ref_cover, self.cover_share)

    @property
    def cand_class(self) -> np.ndarray:
        return classify(self.cand_links, self.cand_cover, self.cover_share)

    def kind_of(self, groups: np.ndarray) -> np.ndarray:
        """Group kind for an array of group labels ("" where there is no group)."""
        return np.array([self.group_kind.get(int(g), "") for g in groups], dtype=object)


def clean(geometries) -> np.ndarray:
    """Zero-width buffer, as shapely arrays: repairs self-touching rings without moving vertices."""
    return shapely.buffer(np.asarray(geometries, dtype=object), 0)


def overlap_pairs(ref, cand):
    """Indices and overlap areas of every (reference, candidate) pair that intersects."""
    ref, cand = np.asarray(ref, dtype=object), np.asarray(cand, dtype=object)
    if len(ref) == 0 or len(cand) == 0:
        empty = np.zeros(0, dtype=int)
        return empty, empty, np.zeros(0)
    tree = shapely.STRtree(cand)
    i, j = tree.query(ref, predicate="intersects")
    overlap = shapely.area(shapely.intersection(ref[i], cand[j]))
    order = np.lexsort((j, i))
    return i[order], j[order], overlap[order]


def link_pairs(ref, cand, link_share: float = 0.30, min_overlap_m2: float = 2.0, pairs=None):
    """Indices and overlap areas of all linked (reference, candidate) pairs.

    ``pairs`` may carry the result of ``overlap_pairs`` so that several thresholds
    can be tried without intersecting the footprints again.
    """
    ref, cand = np.asarray(ref, dtype=object), np.asarray(cand, dtype=object)
    i, j, overlap = overlap_pairs(ref, cand) if pairs is None else pairs
    if len(i) == 0:
        return i, j, overlap
    smaller = np.minimum(shapely.area(ref)[i], shapely.area(cand)[j])
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(smaller > 0, overlap / smaller, 0.0)
    keep = (share >= link_share) & (overlap >= min_overlap_m2)
    return i[keep], j[keep], overlap[keep]


def classify(links: np.ndarray, cover: np.ndarray, cover_share: float = 0.50) -> np.ndarray:
    """matched / partial / unlinked for every footprint."""
    out = np.full(len(links), UNLINKED, dtype=object)
    out[(links > 0) & (cover < cover_share)] = PARTIAL
    out[(links > 0) & (cover >= cover_share)] = MATCHED
    return out


def group_kind(n_ref: int, n_cand: int) -> str:
    if n_ref == 1 and n_cand == 1:
        return "1:1"
    if n_ref == 1:
        return "1:n"
    if n_cand == 1:
        return "n:1"
    return "n:m"


def union_cover(target: np.ndarray, partners: np.ndarray, target_index: np.ndarray, partner_index: np.ndarray,
                overlap: np.ndarray) -> np.ndarray:
    """Area of every target footprint that the union of its linked partners covers.

    With one partner that is the overlap of the link. With several, the partners are merged first,
    so that a part covered by two partners is counted once.
    """
    covered = np.zeros(len(target))
    if len(target_index) == 0:
        return covered
    links = np.bincount(target_index, minlength=len(target))
    single = links[target_index] == 1
    covered[target_index[single]] = overlap[single]
    if (~single).any():
        order = np.argsort(target_index[~single], kind="stable")
        t, p = target_index[~single][order], partner_index[~single][order]
        starts = np.flatnonzero(np.r_[True, t[1:] != t[:-1]])
        ends = np.r_[starts[1:], len(t)]
        merged = np.array([shapely.union_all(partners[p[a:b]]) for a, b in zip(starts, ends)], dtype=object)
        covered[t[starts]] = shapely.area(shapely.intersection(target[t[starts]], merged))
    return covered


def match(ref, cand, link_share: float = 0.30, min_overlap_m2: float = 2.0, cover_share: float = 0.50,
          pairs=None) -> Match:
    """Link, group and measure two sets of footprints (see the module text)."""
    ref, cand = np.asarray(ref, dtype=object), np.asarray(cand, dtype=object)
    n, m = len(ref), len(cand)
    i, j, overlap = link_pairs(ref, cand, link_share, min_overlap_m2, pairs)
    ref_area, cand_area = shapely.area(ref) if n else np.zeros(0), shapely.area(cand) if m else np.zeros(0)
    ref_sum = union_cover(ref, cand, i, j, overlap)
    cand_sum = union_cover(cand, ref, j, i, overlap)
    with np.errstate(divide="ignore", invalid="ignore"):
        ref_cover = np.where(ref_area > 0, ref_sum / ref_area, 0.0)
        cand_cover = np.where(cand_area > 0, cand_sum / cand_area, 0.0)
    ref_links, cand_links = np.bincount(i, minlength=n), np.bincount(j, minlength=m)

    graph = coo_matrix((np.ones(len(i)), (i, n + j)), shape=(n + m, n + m))
    _, labels = connected_components(graph, directed=False)
    ref_group = np.where(ref_links > 0, labels[:n], -1)
    cand_group = np.where(cand_links > 0, labels[n:], -1)
    ref_count = dict(zip(*np.unique(ref_group[ref_group >= 0], return_counts=True)))
    cand_count = dict(zip(*np.unique(cand_group[cand_group >= 0], return_counts=True)))
    kinds = {int(g): group_kind(int(ref_count[g]), int(cand_count[g])) for g in ref_count}
    return Match(i, j, overlap, ref_area, cand_area, ref_cover, cand_cover, ref_links, cand_links,
                 ref_group, cand_group, kinds, cover_share)


def one_to_one_metrics(ref, cand, result: Match) -> dict:
    """Centroid offset (m), offset vector and IoU for every 1:1 group.

    Returns arrays aligned with each other: ref index, cand index, dx, dy, distance, IoU.
    """
    ref, cand = np.asarray(ref, dtype=object), np.asarray(cand, dtype=object)
    kinds = result.kind_of(result.ref_group[result.pair_ref])
    keep = kinds == "1:1"
    i, j = result.pair_ref[keep], result.pair_cand[keep]
    if len(i) == 0:
        zero = np.zeros(0)
        return {"ref": i, "cand": j, "dx": zero, "dy": zero, "distance": zero, "iou": zero}
    a, b = ref[i], cand[j]
    ca, cb = shapely.get_coordinates(shapely.centroid(a)), shapely.get_coordinates(shapely.centroid(b))
    delta = cb - ca
    union = shapely.area(shapely.union(a, b))
    iou = np.where(union > 0, result.pair_area[keep] / union, 0.0)
    return {"ref": i, "cand": j, "dx": delta[:, 0], "dy": delta[:, 1],
            "distance": np.hypot(delta[:, 0], delta[:, 1]), "iou": iou}


def self_overlaps(geometries, min_overlap_m2: float = 2.0, duplicate_share: float = 0.90) -> dict:
    """Pairs inside one dataset that overlap: counts, and the footprints involved."""
    geometries = np.asarray(geometries, dtype=object)
    flagged_overlap = np.zeros(len(geometries), dtype=bool)
    flagged_duplicate = np.zeros(len(geometries), dtype=bool)
    if len(geometries) < 2:
        return {"overlap_pairs": 0, "duplicate_pairs": 0, "in_overlap": flagged_overlap, "in_duplicate": flagged_duplicate}
    tree = shapely.STRtree(geometries)
    a, b = tree.query(geometries, predicate="intersects")
    keep = a < b
    a, b = a[keep], b[keep]
    overlap = shapely.area(shapely.intersection(geometries[a], geometries[b]))
    smaller = np.minimum(shapely.area(geometries[a]), shapely.area(geometries[b]))
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(smaller > 0, overlap / smaller, 0.0)
    is_overlap, is_duplicate = overlap > min_overlap_m2, share > duplicate_share
    for flags, mask in ((flagged_overlap, is_overlap), (flagged_duplicate, is_duplicate)):
        flags[a[mask]] = True
        flags[b[mask]] = True
    return {"overlap_pairs": int(is_overlap.sum()), "duplicate_pairs": int(is_duplicate.sum()),
            "in_overlap": flagged_overlap, "in_duplicate": flagged_duplicate}


def ring_vertices(geometries) -> tuple[np.ndarray, np.ndarray]:
    """Vertices of polygon footprints, each one once: the coordinate that closes a ring is left out.

    Returns the coordinates and, for each, the index of the footprint it belongs to.
    """
    geometries = np.asarray(geometries, dtype=object)
    # get_rings skips multipolygons, so they are taken apart first.
    parts, part_owner = shapely.get_parts(geometries, return_index=True)
    rings, ring_part = shapely.get_rings(parts, return_index=True)
    ring_owner = part_owner[ring_part]
    coordinates, ring_index = shapely.get_coordinates(rings, return_index=True)
    if len(coordinates) == 0:
        return coordinates, np.zeros(0, dtype=int)
    closing = np.r_[ring_index[1:] != ring_index[:-1], True]
    return coordinates[~closing], ring_owner[ring_index[~closing]]


def vertex_coincidence(geometries, reference_vertices_tree, tolerance_m: float = 0.30) -> np.ndarray:
    """Share of each footprint's vertices that lie within ``tolerance_m`` of a reference vertex.

    ``reference_vertices_tree`` is a scipy cKDTree of the reference vertices. A share near 1 means
    the shape was copied from the reference; independent drawing gives a share near the chance level.
    Every vertex counts once (see ``ring_vertices``).
    """
    geometries = np.asarray(geometries, dtype=object)
    coordinates, index = ring_vertices(geometries)
    if len(coordinates) == 0:
        return np.zeros(len(geometries))
    near = reference_vertices_tree.query(coordinates)[0] <= tolerance_m
    total = np.bincount(index, minlength=len(geometries))
    hits = np.bincount(index, weights=near, minlength=len(geometries))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(total > 0, hits / total, 0.0)
