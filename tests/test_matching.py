"""Unit tests for the carpool commute matching system."""

import math
import unittest
from datetime import datetime, timezone

from src.commute import Commute, TimeWindow
from src.matching import (
    MatchResult,
    compute_detour_distance_km,
    compute_route_overlap_score,
    compute_time_overlap_score,
    find_top_matches,
    haversine_km,
)

# ---------------------------------------------------------------------------
# Helper factories
# ---------------------------------------------------------------------------

def _tw(h_start: int, h_end: int, day: int = 1) -> TimeWindow:
    """Create a TimeWindow on 2024-01-*day* with the given hours (UTC)."""
    return TimeWindow(
        start=datetime(2024, 1, day, h_start, 0, tzinfo=timezone.utc),
        end=datetime(2024, 1, day, h_end, 0, tzinfo=timezone.utc),
    )


def _commute(
    uid: str,
    origin,
    destination,
    h_start: int = 7,
    h_end: int = 9,
    polyline=None,
) -> Commute:
    return Commute(
        user_id=uid,
        origin=origin,
        destination=destination,
        time_window=_tw(h_start, h_end),
        route_polyline=polyline or [],
    )


# Nashville area coordinates (approximate, in degrees)
DOWNTOWN = (36.1627, -86.7816)   # Nashville downtown
AIRPORT = (36.1263, -86.6774)    # BNA airport
BRENTWOOD = (36.0331, -86.7828)  # Brentwood
MURFREESBORO = (35.8456, -86.3903)  # Murfreesboro


# ---------------------------------------------------------------------------
# TimeWindow tests
# ---------------------------------------------------------------------------

class TestTimeWindow(unittest.TestCase):

    def test_duration_seconds(self):
        tw = _tw(7, 9)
        self.assertAlmostEqual(tw.duration_seconds(), 7200.0)

    def test_overlap_identical(self):
        tw = _tw(7, 9)
        self.assertAlmostEqual(tw.overlap_seconds(tw), 7200.0)

    def test_overlap_partial(self):
        tw1 = _tw(7, 9)
        tw2 = _tw(8, 10)
        # overlap is 08:00–09:00 = 3600 s
        self.assertAlmostEqual(tw1.overlap_seconds(tw2), 3600.0)

    def test_overlap_none(self):
        tw1 = _tw(6, 7)
        tw2 = _tw(8, 9)
        self.assertAlmostEqual(tw1.overlap_seconds(tw2), 0.0)

    def test_overlap_contained(self):
        outer = _tw(6, 10)
        inner = _tw(7, 9)
        self.assertAlmostEqual(inner.overlap_seconds(outer), 7200.0)

    def test_invalid_window_raises(self):
        with self.assertRaises(ValueError):
            _tw(9, 7)  # end before start

    def test_invalid_equal_times_raises(self):
        with self.assertRaises(ValueError):
            TimeWindow(
                start=datetime(2024, 1, 1, 8, tzinfo=timezone.utc),
                end=datetime(2024, 1, 1, 8, tzinfo=timezone.utc),
            )


# ---------------------------------------------------------------------------
# Haversine tests
# ---------------------------------------------------------------------------

class TestHaversine(unittest.TestCase):

    def test_same_point_is_zero(self):
        self.assertAlmostEqual(haversine_km(DOWNTOWN, DOWNTOWN), 0.0)

    def test_known_distance_approximate(self):
        # Nashville downtown to Murfreesboro is roughly 50 km straight line
        dist = haversine_km(DOWNTOWN, MURFREESBORO)
        self.assertGreater(dist, 40.0)
        self.assertLess(dist, 65.0)

    def test_symmetry(self):
        self.assertAlmostEqual(
            haversine_km(DOWNTOWN, AIRPORT),
            haversine_km(AIRPORT, DOWNTOWN),
            places=6,
        )


# ---------------------------------------------------------------------------
# Time overlap score tests
# ---------------------------------------------------------------------------

class TestTimeOverlapScore(unittest.TestCase):

    def test_identical_windows_score_one(self):
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, 7, 9)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO, 7, 9)
        self.assertAlmostEqual(compute_time_overlap_score(c1, c2), 1.0)

    def test_no_overlap_score_zero(self):
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, 6, 7)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO, 8, 9)
        self.assertAlmostEqual(compute_time_overlap_score(c1, c2), 0.0)

    def test_partial_overlap(self):
        # c1: 07–09 (7200 s), c2: 08–10 (7200 s), overlap 08–09 (3600 s)
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, 7, 9)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO, 8, 10)
        score = compute_time_overlap_score(c1, c2)
        self.assertAlmostEqual(score, 0.5)

    def test_contained_window_score_one(self):
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, 6, 10)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO, 7, 9)
        score = compute_time_overlap_score(c1, c2)
        self.assertAlmostEqual(score, 1.0)


# ---------------------------------------------------------------------------
# Route overlap score tests
# ---------------------------------------------------------------------------

class TestRouteOverlapScore(unittest.TestCase):

    def test_identical_routes_score_one(self):
        poly = [DOWNTOWN, BRENTWOOD, MURFREESBORO]
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, polyline=poly)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO, polyline=poly)
        self.assertAlmostEqual(compute_route_overlap_score(c1, c2), 1.0)

    def test_no_overlap_when_far_apart(self):
        # Use points that are many km apart
        far_away = (0.0, 0.0)   # Equator / prime meridian
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, polyline=[DOWNTOWN, MURFREESBORO])
        c2 = _commute("u2", (1.0, 1.0), (2.0, 2.0), polyline=[(1.0, 1.0), (2.0, 2.0)])
        score = compute_route_overlap_score(c1, c2)
        self.assertAlmostEqual(score, 0.0)

    def test_fallback_without_polyline(self):
        # When polyline is empty, [origin, destination] is used
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO)
        score = compute_route_overlap_score(c1, c2)
        self.assertAlmostEqual(score, 1.0)

    def test_partial_overlap(self):
        # c1 goes downtown→airport→murfreesboro, c2 shares first leg only
        poly1 = [DOWNTOWN, AIRPORT, MURFREESBORO]
        poly2 = [DOWNTOWN, AIRPORT, BRENTWOOD]  # last point diverges
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO, polyline=poly1)
        c2 = _commute("u2", DOWNTOWN, BRENTWOOD, polyline=poly2)
        score = compute_route_overlap_score(c1, c2, threshold_km=1.0)
        # DOWNTOWN and AIRPORT are on both routes, BRENTWOOD is not near poly1
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)


# ---------------------------------------------------------------------------
# Detour distance tests
# ---------------------------------------------------------------------------

class TestDetourDistance(unittest.TestCase):

    def test_same_od_pair_no_detour(self):
        c1 = _commute("u1", DOWNTOWN, MURFREESBORO)
        c2 = _commute("u2", DOWNTOWN, MURFREESBORO)
        detour = compute_detour_distance_km(c1, c2)
        self.assertAlmostEqual(detour, 0.0, places=2)

    def test_perpendicular_route_adds_detour(self):
        # c1 goes east; c2 goes north — picking up c2 requires a detour
        c1 = _commute("u1", (0.0, 0.0), (0.0, 1.0))   # east
        c2 = _commute("u2", (0.0, 0.5), (1.0, 0.5))   # north from midpoint
        detour = compute_detour_distance_km(c1, c2)
        self.assertGreater(detour, 0.0)

    def test_detour_non_negative(self):
        c1 = _commute("u1", DOWNTOWN, AIRPORT)
        c2 = _commute("u2", MURFREESBORO, BRENTWOOD)
        self.assertGreaterEqual(compute_detour_distance_km(c1, c2), 0.0)


# ---------------------------------------------------------------------------
# find_top_matches tests
# ---------------------------------------------------------------------------

class TestFindTopMatches(unittest.TestCase):

    def _base_commutes(self):
        """Three commutes on the same corridor with varying quality."""
        # Perfect match: same route, same window
        perfect = _commute("perfect", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        # Partial match: same route, offset window
        partial = _commute("partial", DOWNTOWN, MURFREESBORO, 8, 10, [DOWNTOWN, MURFREESBORO])
        # Poor match: completely different route and time
        poor = _commute("poor", (1.0, 1.0), (2.0, 2.0), 0, 1)
        return [perfect, partial, poor]

    def test_returns_list_of_match_results(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        results = find_top_matches(new, self._base_commutes())
        self.assertIsInstance(results, list)
        for r in results:
            self.assertIsInstance(r, MatchResult)

    def test_perfect_match_ranks_first(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        results = find_top_matches(new, self._base_commutes())
        self.assertEqual(results[0].commute.user_id, "perfect")

    def test_poor_match_ranks_last(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        results = find_top_matches(new, self._base_commutes())
        self.assertEqual(results[-1].commute.user_id, "poor")

    def test_excludes_same_user(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9)
        same = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9)  # same user_id
        results = find_top_matches(new, [same])
        self.assertEqual(len(results), 0)

    def test_top_n_limits_results(self):
        commutes = [_commute(f"u{i}", DOWNTOWN, MURFREESBORO, 7, 9) for i in range(10)]
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9)
        results = find_top_matches(new, commutes, top_n=3)
        self.assertLessEqual(len(results), 3)

    def test_empty_pool_returns_empty(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9)
        self.assertEqual(find_top_matches(new, []), [])

    def test_scores_in_valid_range(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        results = find_top_matches(new, self._base_commutes())
        for r in results:
            self.assertGreaterEqual(r.time_overlap_score, 0.0)
            self.assertLessEqual(r.time_overlap_score, 1.0)
            self.assertGreaterEqual(r.route_overlap_score, 0.0)
            self.assertLessEqual(r.route_overlap_score, 1.0)
            self.assertGreaterEqual(r.detour_distance_km, 0.0)
            self.assertGreaterEqual(r.total_score, 0.0)
            self.assertLessEqual(r.total_score, 1.0)

    def test_invalid_weights_raise(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9)
        with self.assertRaises(ValueError):
            find_top_matches(new, [], weights=(0.5, 0.5, 0.5))

    def test_sorted_descending_by_total_score(self):
        new = _commute("new", DOWNTOWN, MURFREESBORO, 7, 9, [DOWNTOWN, MURFREESBORO])
        results = find_top_matches(new, self._base_commutes())
        scores = [r.total_score for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))


if __name__ == "__main__":
    unittest.main()
