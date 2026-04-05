"""Flask web application for testing the Boro-Carpool matching algorithm."""

import json
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request

from src.commute import Commute, TimeWindow
from src.matching import find_top_matches

app = Flask(__name__)

# ---------------------------------------------------------------------------
# In-memory commute pool (pre-loaded with sample data)
# ---------------------------------------------------------------------------

SAMPLE_COMMUTES: list[Commute] = [
    Commute(
        user_id="alice",
        origin=(35.8456, -86.3903),       # Murfreesboro
        destination=(36.1627, -86.7816),   # Nashville Downtown
        time_window=TimeWindow(
            start=datetime(2024, 1, 1, 7, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 1, 9, 0, tzinfo=timezone.utc),
        ),
        route_polyline=[
            (35.8456, -86.3903),
            (35.9600, -86.5500),
            (36.1627, -86.7816),
        ],
    ),
    Commute(
        user_id="bob",
        origin=(35.8700, -86.4100),        # Near Murfreesboro
        destination=(36.1627, -86.7816),   # Nashville Downtown
        time_window=TimeWindow(
            start=datetime(2024, 1, 1, 7, 30, tzinfo=timezone.utc),
            end=datetime(2024, 1, 1, 9, 30, tzinfo=timezone.utc),
        ),
    ),
    Commute(
        user_id="carol",
        origin=(36.0331, -86.7828),        # Brentwood
        destination=(36.1627, -86.7816),   # Nashville Downtown
        time_window=TimeWindow(
            start=datetime(2024, 1, 1, 8, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 1, 9, 0, tzinfo=timezone.utc),
        ),
    ),
    Commute(
        user_id="dave",
        origin=(36.1263, -86.6774),        # BNA Airport
        destination=(36.1627, -86.7816),   # Nashville Downtown
        time_window=TimeWindow(
            start=datetime(2024, 1, 1, 6, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 1, 8, 0, tzinfo=timezone.utc),
        ),
    ),
]

# Working pool — starts with sample data; new submissions are appended here
commute_pool: list[Commute] = list(SAMPLE_COMMUTES)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Serve the main HTML form."""
    return render_template("index.html", commutes=commute_pool)


@app.route("/commutes", methods=["GET"])
def list_commutes():
    """Return all commutes in the pool as JSON."""
    return jsonify([_commute_to_dict(c) for c in commute_pool])


@app.route("/match", methods=["POST"])
def match():
    """
    Accept a commute via JSON or form data, run the matching algorithm, and
    return results.

    Expected JSON body::

        {
            "user_id": "string",
            "origin_lat": float,
            "origin_lon": float,
            "dest_lat": float,
            "dest_lon": float,
            "time_start": "HH:MM",
            "time_end": "HH:MM",
            "route_polyline": [[lat, lon], ...]   // optional
        }
    """
    data = request.get_json(silent=True) or request.form

    # --- parse & validate ---
    errors = []

    user_id = (data.get("user_id") or "").strip()
    if not user_id:
        errors.append("user_id is required.")

    def _float(key):
        try:
            return float(data.get(key, ""))
        except (TypeError, ValueError):
            errors.append(f"'{key}' must be a number.")
            return None

    origin_lat = _float("origin_lat")
    origin_lon = _float("origin_lon")
    dest_lat = _float("dest_lat")
    dest_lon = _float("dest_lon")

    def _parse_time(key):
        val = (data.get(key) or "").strip()
        if not val:
            errors.append(f"'{key}' is required (HH:MM format).")
            return None
        try:
            t = datetime.strptime(val, "%H:%M")
            return datetime(2024, 1, 1, t.hour, t.minute, tzinfo=timezone.utc)
        except ValueError:
            errors.append(f"'{key}' must be in HH:MM format.")
            return None

    time_start = _parse_time("time_start")
    time_end = _parse_time("time_end")

    # Optional route polyline (JSON string or already-parsed list)
    route_polyline = []
    raw_poly = data.get("route_polyline")
    if raw_poly:
        if isinstance(raw_poly, str):
            try:
                raw_poly = json.loads(raw_poly)
            except json.JSONDecodeError:
                errors.append("'route_polyline' must be a valid JSON array.")
                raw_poly = None
        if raw_poly is not None:
            try:
                route_polyline = [(float(p[0]), float(p[1])) for p in raw_poly]
            except (TypeError, IndexError, ValueError):
                errors.append("Each polyline point must be [lat, lon].")

    if errors:
        return jsonify({"errors": errors}), 400

    # --- build Commute ---
    try:
        time_window = TimeWindow(start=time_start, end=time_end)
    except ValueError:
        return jsonify({"errors": ["Departure end time must be after start time."]}), 400

    new_commute = Commute(
        user_id=user_id,
        origin=(origin_lat, origin_lon),
        destination=(dest_lat, dest_lon),
        time_window=time_window,
        route_polyline=route_polyline,
    )

    # --- add to pool if not already present for this user ---
    if not any(c.user_id == user_id for c in commute_pool):
        commute_pool.append(new_commute)

    # --- run matching ---
    matches = find_top_matches(new_commute, commute_pool)

    return jsonify(
        {
            "new_commute": _commute_to_dict(new_commute),
            "matches": [_match_result_to_dict(m) for m in matches],
        }
    )


@app.route("/reset", methods=["POST"])
def reset():
    """Reset the commute pool to the original sample data."""
    global commute_pool
    commute_pool = list(SAMPLE_COMMUTES)
    return jsonify({"message": "Commute pool reset to sample data."})


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def _commute_to_dict(c: Commute) -> dict:
    return {
        "user_id": c.user_id,
        "origin": list(c.origin),
        "destination": list(c.destination),
        "time_start": c.time_window.start.strftime("%H:%M"),
        "time_end": c.time_window.end.strftime("%H:%M"),
        "route_polyline": [list(p) for p in c.route_polyline],
    }


def _match_result_to_dict(m) -> dict:
    return {
        "commute": _commute_to_dict(m.commute),
        "time_overlap_score": round(m.time_overlap_score, 3),
        "route_overlap_score": round(m.route_overlap_score, 3),
        "detour_distance_km": round(m.detour_distance_km, 2),
        "total_score": round(m.total_score, 3),
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(debug=False)
