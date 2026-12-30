"""Which footprints are compared, and what a comparison result is called.

Pure functions on arrays, so that the rules can be tested without data.
The values are mirrored in project.yaml (processing.parameters); a difference
between the two is a failed validation check.
"""

from __future__ import annotations

import numpy as np

from matching import MATCHED, PARTIAL

MIN_AREA_M2 = 20.0
# The official map's own lower limit for a building. Footprints between the two
# limits are reported separately, because they sit at the edge of what is mapped.
ETAK_MIN_AREA_M2 = 16.0

# Official map (ETAK) building types that are not a standing building above ground.
# Vare = ruin, Vundament = foundation, Ehitatav hoone = building under construction, Kelder = cellar.
ETAK_NOT_STANDING = frozenset({"Vare", "Vundament", "Ehitatav hoone", "Kelder"})
# Building Register (EHR) states that say the building is not finished.
# Kavandatav = planned, Püstitamisel = under construction.
EHR_NOT_BUILT = frozenset({"Kavandatav", "Püstitamisel"})

# OpenStreetMap building=* values (and Overture classes) that the official map does not
# record as a building: glasshouses, canopies, ruins, building sites, temporary structures.
NOT_COMPARABLE_KINDS = frozenset({"greenhouse", "roof", "ruins", "construction", "carport", "no",
                                  "container", "kiosk", "tent", "shelter", "collapsed", "proposed", "demolished"})

# Reference scopes
CORE = "core"
UNDER_MIN_AREA = "under_20_m2"
NOT_STANDING = "not_a_standing_building"
NOT_BUILT = "planned_or_under_construction"
# Candidate scopes
COMPARABLE = "comparable"
OTHER_KIND = "other_kind_of_structure"

# Result names
R_MATCHED, R_OUTDATED, R_MISSING = "matched", "outdated_shape", "missing"
C_MATCHED, C_DIFFERS, C_SURPLUS = "matched", "shape_differs", "surplus"


def _text(values) -> np.ndarray:
    return np.array(["" if v is None or v != v else str(v) for v in values], dtype=object)


def reference_scope(area_m2, etak_type, ehr_status=None) -> np.ndarray:
    """core, or the reason a reference building is reported apart from the core set.

    Order of the rules: type first, then register status, then size.
    """
    area = np.asarray(area_m2, dtype=float)
    kind = _text(etak_type)
    status = _text(ehr_status) if ehr_status is not None else np.full(len(area), "", dtype=object)
    scope = np.full(len(area), CORE, dtype=object)
    scope[area < MIN_AREA_M2] = UNDER_MIN_AREA
    scope[np.isin(status, list(EHR_NOT_BUILT))] = NOT_BUILT
    scope[np.isin(kind, list(ETAK_NOT_STANDING))] = NOT_STANDING
    return scope


def candidate_scope(area_m2, kind, underground=None) -> np.ndarray:
    """comparable, or the reason a candidate footprint is not counted as surplus."""
    area = np.asarray(area_m2, dtype=float)
    kind = _text(kind)
    scope = np.full(len(area), COMPARABLE, dtype=object)
    scope[area < MIN_AREA_M2] = UNDER_MIN_AREA
    other = np.isin(kind, list(NOT_COMPARABLE_KINDS))
    if underground is not None:
        other |= np.asarray(underground, dtype=bool)
    scope[other] = OTHER_KIND
    return scope


def reference_result(match_class) -> np.ndarray:
    """matched / outdated_shape / missing for reference buildings."""
    match_class = np.asarray(match_class, dtype=object)
    out = np.full(len(match_class), R_MISSING, dtype=object)
    out[match_class == PARTIAL] = R_OUTDATED
    out[match_class == MATCHED] = R_MATCHED
    return out


def candidate_result(match_class) -> np.ndarray:
    """matched / shape_differs / surplus for candidate footprints (the mirror rule)."""
    match_class = np.asarray(match_class, dtype=object)
    out = np.full(len(match_class), C_SURPLUS, dtype=object)
    out[match_class == PARTIAL] = C_DIFFERS
    out[match_class == MATCHED] = C_MATCHED
    return out
