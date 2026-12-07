"""Geospatial helpers to match fuel stations along an OSRM route polyline."""

from collections import defaultdict
from dataclasses import dataclass
import math

from fuel_optimizer.models import FuelStation

EARTH_RADIUS_MILES = 3958.7613
MILES_PER_DEGREE_LAT = 69.0


@dataclass(frozen=True)
class StationCandidate:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    retail_price: float
    latitude: float
    longitude: float
    milepost_miles: float
    distance_from_route_miles: float


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in miles between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_MILES * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _project_point_to_segment(
    plat: float,
    plon: float,
    alat: float,
    alon: float,
    blat: float,
    blon: float,
) -> tuple[float, float]:
    """
    Project point P onto segment AB using local equirectangular coordinates.

    Returns (t, perpendicular_distance_miles) where t is in [0, 1].
    """
    cos_lat = max(0.2, math.cos(math.radians(plat)))
    miles_per_deg_lon = MILES_PER_DEGREE_LAT * cos_lat

    ax = (alon - plon) * miles_per_deg_lon
    ay = (alat - plat) * MILES_PER_DEGREE_LAT
    bx = (blon - plon) * miles_per_deg_lon
    by = (blat - plat) * MILES_PER_DEGREE_LAT

    abx = bx - ax
    aby = by - ay
    ab_len_sq = abx * abx + aby * aby

    if ab_len_sq <= 1e-12:
        return 0.0, math.hypot(ax, ay)

    # P is at origin (0, 0), so AP = (-ax, -ay)
    t = -(ax * abx + ay * aby) / ab_len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0

    qx = ax + t * abx
    qy = ay + t * aby
    return t, math.hypot(qx, qy)


def find_stations_along_route(
    coordinates: list[list[float]],
    route_distance_miles: float,
    corridor_miles: float = 10.0,
) -> list[StationCandidate]:
    """
    Find fuel stations within `corridor_miles` of the GeoJSON polyline.

    Projects each station onto its nearest route segment, computes its exact
    milepost along the route (scaled to OSRM's road distance), deduplicates
    stations sharing identical coordinates by keeping the lowest price, and
    returns candidates sorted by milepost ascending.
    """
    if len(coordinates) < 2 or route_distance_miles <= 0:
        return []

    # Polyline coordinates from GeoJSON are [lon, lat]
    lats = [pt[1] for pt in coordinates]
    lons = [pt[0] for pt in coordinates]

    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)

    mid_lat = 0.5 * (min_lat + max_lat)
    lat_pad = corridor_miles / MILES_PER_DEGREE_LAT + 0.05
    lon_pad = corridor_miles / (MILES_PER_DEGREE_LAT * max(0.2, math.cos(math.radians(mid_lat)))) + 0.05

    db_stations = FuelStation.objects.filter(
        latitude__gte=min_lat - lat_pad,
        latitude__lte=max_lat + lat_pad,
        longitude__gte=min_lon - lon_pad,
        longitude__lte=max_lon + lon_pad,
    ).only(
        "opis_id",
        "name",
        "address",
        "city",
        "state",
        "retail_price",
        "latitude",
        "longitude",
    )

    if not db_stations:
        return []

    # Build cumulative segment lengths and a spatial grid index over segments
    # Cell size >= corridor_miles / 35 guarantees a 3x3 cell search covers the corridor
    cell_size = max(0.4, corridor_miles / 35.0)
    cum_miles = [0.0]
    seg_lengths: list[float] = []
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)

    for i in range(len(coordinates) - 1):
        lat_a, lon_a = lats[i], lons[i]
        lat_b, lon_b = lats[i + 1], lons[i + 1]
        seg_len = haversine_miles(lat_a, lon_a, lat_b, lon_b)
        seg_lengths.append(seg_len)
        cum_miles.append(cum_miles[-1] + seg_len)

        r_min = math.floor(min(lat_a, lat_b) / cell_size)
        r_max = math.floor(max(lat_a, lat_b) / cell_size)
        c_min = math.floor(min(lon_a, lon_b) / cell_size)
        c_max = math.floor(max(lon_a, lon_b) / cell_size)
        for r in range(r_min, r_max + 1):
            for c in range(c_min, c_max + 1):
                grid[(r, c)].append(i)

    polyline_total = cum_miles[-1]
    scale = (route_distance_miles / polyline_total) if polyline_total > 0 else 1.0

    # Keep only the cheapest station per exact coordinate to eliminate dominated duplicates
    best_by_coord: dict[tuple[float, float], StationCandidate] = {}

    for station in db_stations:
        slat = station.latitude
        slon = station.longitude
        sr = math.floor(slat / cell_size)
        sc = math.floor(slon / cell_size)

        candidate_seg_indices: set[int] = set()
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                segs = grid.get((sr + dr, sc + dc))
                if segs:
                    candidate_seg_indices.update(segs)

        if not candidate_seg_indices:
            continue

        best_dist = float("inf")
        best_milepost = 0.0

        for seg_idx in candidate_seg_indices:
            t, dist = _project_point_to_segment(
                slat,
                slon,
                lats[seg_idx],
                lons[seg_idx],
                lats[seg_idx + 1],
                lons[seg_idx + 1],
            )
            if dist < best_dist:
                best_dist = dist
                best_milepost = (cum_miles[seg_idx] + t * seg_lengths[seg_idx]) * scale

        if best_dist > corridor_miles:
            continue

        price = float(station.retail_price)
        coord_key = (round(slat, 6), round(slon, 6))
        existing = best_by_coord.get(coord_key)
        if existing is not None and (
            existing.retail_price < price
            or (existing.retail_price == price and existing.opis_id <= station.opis_id)
        ):
            continue

        best_by_coord[coord_key] = StationCandidate(
            opis_id=station.opis_id,
            name=station.name,
            address=station.address,
            city=station.city,
            state=station.state,
            retail_price=price,
            latitude=slat,
            longitude=slon,
            milepost_miles=min(max(best_milepost, 0.0), route_distance_miles),
            distance_from_route_miles=best_dist,
        )

    candidates = sorted(
        best_by_coord.values(),
        key=lambda s: (s.milepost_miles, s.retail_price, s.opis_id),
    )
    return candidates
