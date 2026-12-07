"""OSRM driving route client returning Leaflet-compatible GeoJSON geometry."""

from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from fuel_optimizer.services.exceptions import NoFeasibleRouteError, RoutingServiceError
from fuel_optimizer.services.geocoding import GeocodedLocation

METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class DrivingRoute:
    distance_miles: float
    duration_minutes: float
    geometry: dict


def fetch_driving_route(
    start: GeocodedLocation,
    finish: GeocodedLocation,
) -> DrivingRoute:
    """
    Fetch a single driving route between start and finish using OSRM.

    Returns GeoJSON LineString geometry compatible with Leaflet.
    """
    cache_key = (
        f"osrm:v1:"
        f"{round(start.latitude, 5)},{round(start.longitude, 5)}:"
        f"{round(finish.latitude, 5)},{round(finish.longitude, 5)}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    coords = f"{start.longitude},{start.latitude};{finish.longitude},{finish.latitude}"
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
    }

    try:
        response = requests.get(
            url,
            params=params,
            headers={"User-Agent": settings.NOMINATIM_USER_AGENT},
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise RoutingServiceError("Routing service (OSRM) timed out.") from exc
    except requests.RequestException as exc:
        raise RoutingServiceError(f"Routing service (OSRM) request failed: {exc}") from exc
    except ValueError as exc:
        raise RoutingServiceError("Routing service (OSRM) returned invalid JSON.") from exc

    code = payload.get("code")
    if code == "NoRoute":
        raise NoFeasibleRouteError(
            "No driving route exists between the specified locations."
        )
    if code != "Ok" or not payload.get("routes"):
        raise RoutingServiceError(
            f"Routing service (OSRM) error: {payload.get('message', code or 'Unknown error')}"
        )

    primary = payload["routes"][0]
    geometry = primary.get("geometry")
    if (
        not isinstance(geometry, dict)
        or geometry.get("type") != "LineString"
        or not isinstance(geometry.get("coordinates"), list)
        or len(geometry["coordinates"]) < 2
    ):
        raise RoutingServiceError("Routing service returned invalid GeoJSON geometry.")

    distance_miles = float(primary["distance"]) / METERS_PER_MILE
    duration_minutes = float(primary["duration"]) / 60.0

    route = DrivingRoute(
        distance_miles=distance_miles,
        duration_minutes=duration_minutes,
        geometry=geometry,
    )
    cache.set(cache_key, route, timeout=settings.ROUTE_CACHE_TTL)
    return route
