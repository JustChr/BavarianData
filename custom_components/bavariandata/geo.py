"""Distance on the Earth's surface: one formula for every module (review T11).

The trip builder, the charging places and the route weather each had their own
haversine with its own radius. Home Assistant-free.
"""

from __future__ import annotations

import math

# The Earth's mean radius (IUGG), what the trip builder has always used.
EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS-84 points, in kilometres."""

    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The same distance in metres."""

    return haversine_km(lat1, lon1, lat2, lon2) * 1000.0
