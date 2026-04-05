"""Carpool commute matching algorithm.

Given a new commute and a list of existing commutes, returns the top candidates
ranked by a weighted combination of:

* **Time overlap** – fraction of the shorter time window that the two windows share.
* **Route overlap** – fraction of the candidate's polyline waypoints that lie within
  a configurable threshold distance of the new commute's route.
* **Detour distance** – estimated kilometres the new-commute driver would add if they
  picked up / dropped off the candidate (lower is better).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple

from .commute import Commute, Location, Polyline

# ---------------------------------------------------------------------------
# Haversine helpers
# ---------------------------------------------------------------------------

_EARTH_RADIUS_KM = 6_371.0


def haversine_km(point_a: Location, point_b: Location) -> float:
    """Return the great-circle distance between two (lat, lon) points in km."""
    lat1, lon1 = math.radians(point_a[0]), math.radians(point_a[1])
    lat2, lon2 = math.radians(point_b[0]), math.radians(point_b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2.0 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def _polyline_length_km(polyline: Polyline) -> float:
    """Sum of successive haversine distances along *polyline*."""
    return sum(haversine_km(polyline[i], polyline[i + 1]) for i in range(len(polyline) - 1))


def _effective_polyline(commute: Commute) -> Polyline:
    """Return the route polyline, falling back to [origin, destination] if empty."""
    return commute.route_polyline if commute.route_polyline else [commute.origin, commute.destination]


def _min_distance_to_polyline(point: Location, polyline: Polyline) -> float:
    """
    Minimum haversine distance in km from *point* to any vertex in *polyline*.

    For matching purposes an approximation over vertices is sufficient; a
    full segment-projection approach would require more complex geometry for
    spherical coordinates.
    """
    return min(haversine_km(point, vertex) for vertex in polyline)


# ---------------------------------------------------------------------------
# Individual scoring functions
# ---------------------------------------------------------------------------


def compute_time_overlap_score(commute_a: Commute, commute_b: Commute) -> float:
    """
    Fraction of the *shorter* time window covered by the overlap.

    Returns a value in [0, 1]:  1.0 means one window is entirely inside the other.
    """
    overlap = commute_a.time_window.overlap_seconds(commute_b.time_window)
    if overlap == 0.0:
        return 0.0
    shorter = min(
        commute_a.time_window.duration_seconds(),
        commute_b.time_window.duration_seconds(),
    )
    return min(overlap / shorter, 1.0)


def compute_route_overlap_score(
    commute_a: Commute,
    commute_b: Commute,
    threshold_km: float = 0.5,
) -> float:
    """
    Fraction of *commute_b*'s polyline vertices that are within *threshold_km*
    of *commute_a*'s polyline.

    Returns a value in [0, 1].

    Parameters
    ----------
    threshold_km:
        A vertex is considered "on route" when it lies within this distance
        (in km) of the nearest vertex on the other polyline.  Defaults to
        0.5 km.
    """
    poly_a = _effective_polyline(commute_a)
    poly_b = _effective_polyline(commute_b)

    nearby = sum(
        1 for v in poly_b if _min_distance_to_polyline(v, poly_a) <= threshold_km
    )
    return nearby / len(poly_b)


def compute_detour_distance_km(commute_a: Commute, commute_b: Commute) -> float:
    """
    Estimate the extra driving distance (km) the *commute_a* driver incurs by
    detouring to pick up and drop off the *commute_b* passenger.

    The estimate uses a direct-distance model:
    ``detour = d(A_origin → B_origin) + d(B_origin → B_dest) + d(B_dest → A_dest)
               − d(A_origin → A_dest)``

    The result is clamped to 0 to handle cases where the candidate's endpoints
    lie naturally along the driver's direct path.
    """
    direct_a = haversine_km(commute_a.origin, commute_a.destination)
    via_b = (
        haversine_km(commute_a.origin, commute_b.origin)
        + haversine_km(commute_b.origin, commute_b.destination)
        + haversine_km(commute_b.destination, commute_a.destination)
    )
    return max(via_b - direct_a, 0.0)


# ---------------------------------------------------------------------------
# Result dataclass and main matching function
# ---------------------------------------------------------------------------


@dataclass
class MatchResult:
    """Score details for a single candidate commute match."""

    commute: Commute
    time_overlap_score: float    # fraction in [0, 1], higher is better
    route_overlap_score: float   # fraction in [0, 1], higher is better
    detour_distance_km: float    # km, lower is better
    total_score: float           # weighted combined score in [0, 1], higher is better


def find_top_matches(
    new_commute: Commute,
    existing_commutes: List[Commute],
    top_n: int = 5,
    weights: Tuple[float, float, float] = (0.4, 0.4, 0.2),
    detour_decay_km: float = 5.0,
    route_threshold_km: float = 0.5,
) -> List[MatchResult]:
    """
    Return up to *top_n* best matches for *new_commute* from *existing_commutes*.

    Ranking uses a weighted sum of three normalised scores:

    1. **time_overlap_score** – computed by :func:`compute_time_overlap_score`.
    2. **route_overlap_score** – computed by :func:`compute_route_overlap_score`.
    3. **detour_score** – ``exp(−detour_km / detour_decay_km)`` so that a zero
       detour yields 1.0 and the score decays exponentially with distance.

    Parameters
    ----------
    new_commute:
        The commute for which matches are sought.
    existing_commutes:
        Pool of candidate commutes to score against.  The commuter with the
        same ``user_id`` as *new_commute* is automatically excluded.
    top_n:
        Maximum number of results to return (default 5).
    weights:
        Tuple of ``(time_weight, route_weight, detour_weight)``.  The three
        values must sum to 1.0.  Defaults to ``(0.4, 0.4, 0.2)``.
    detour_decay_km:
        Controls how quickly the detour score drops off.  A value of 5.0 means
        a 5 km detour scores roughly 0.37.  Defaults to 5.0.
    route_threshold_km:
        Distance threshold forwarded to :func:`compute_route_overlap_score`.
        Defaults to 0.5 km.

    Returns
    -------
    List[MatchResult]
        Matches sorted by *total_score* descending (best match first).
    """
    time_w, route_w, detour_w = weights
    if not math.isclose(time_w + route_w + detour_w, 1.0, rel_tol=1e-6):
        raise ValueError(
            f"weights must sum to 1.0, got {time_w + route_w + detour_w}"
        )

    results: List[MatchResult] = []
    for candidate in existing_commutes:
        if candidate.user_id == new_commute.user_id:
            continue

        time_score = compute_time_overlap_score(new_commute, candidate)
        route_score = compute_route_overlap_score(
            new_commute, candidate, threshold_km=route_threshold_km
        )
        detour_km = compute_detour_distance_km(new_commute, candidate)
        detour_score = math.exp(-detour_km / detour_decay_km)

        total = time_w * time_score + route_w * route_score + detour_w * detour_score

        results.append(
            MatchResult(
                commute=candidate,
                time_overlap_score=time_score,
                route_overlap_score=route_score,
                detour_distance_km=detour_km,
                total_score=total,
            )
        )

    results.sort(key=lambda r: r.total_score, reverse=True)
    return results[:top_n]
