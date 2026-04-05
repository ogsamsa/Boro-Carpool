"""Data structures for carpool commute matching."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Tuple

# Type aliases for readability
Location = Tuple[float, float]       # (latitude, longitude)
Polyline = List[Tuple[float, float]]  # Ordered sequence of (latitude, longitude) points


@dataclass
class TimeWindow:
    """Represents a departure time window for a commute."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("TimeWindow end must be after start.")

    def duration_seconds(self) -> float:
        """Total duration of this window in seconds."""
        return (self.end - self.start).total_seconds()

    def overlap_seconds(self, other: "TimeWindow") -> float:
        """
        Overlap duration with *other* in seconds.

        Returns 0.0 when the windows do not overlap.
        """
        overlap_start = max(self.start, other.start)
        overlap_end = min(self.end, other.end)
        if overlap_start >= overlap_end:
            return 0.0
        return (overlap_end - overlap_start).total_seconds()


@dataclass
class Commute:
    """
    Represents a user's regular commute.

    Attributes
    ----------
    user_id:
        Unique identifier for the commuter.
    origin:
        Departure location as (latitude, longitude).
    destination:
        Arrival location as (latitude, longitude).
    time_window:
        Acceptable departure time range.
    route_polyline:
        Ordered sequence of (latitude, longitude) waypoints that describe the
        preferred route.  May be empty when no preferred route is specified.
    """

    user_id: str
    origin: Location
    destination: Location
    time_window: TimeWindow
    route_polyline: Polyline = field(default_factory=list)
