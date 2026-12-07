"""Nominatim geocoding service for US locations with persistent caching."""

from dataclasses import dataclass
import hashlib
import re

import requests
from django.conf import settings
from django.core.cache import cache

from fuel_optimizer.models import GeocodeCache
from fuel_optimizer.services.exceptions import (
    InvalidLocationError,
    LocationNotFoundError,
    RoutingServiceError,
)


@dataclass(frozen=True)
class GeocodedLocation:
    query: str
    display_name: str
    latitude: float
    longitude: float
    country_code: str


def _normalize_query(location: str) -> str:
    return re.sub(r"\s+", " ", location.strip().lower())


def geocode_us_location(location: str) -> GeocodedLocation:
    """
    Resolve a US location string into latitude/longitude via Nominatim.

    Uses in-memory Django cache backed by the GeocodeCache database table
    to avoid repeated Nominatim API calls for identical location strings.
    """
    if not location or not location.strip():
        raise InvalidLocationError("Location string must not be empty.")

    cleaned = location.strip()
    query_key = _normalize_query(cleaned)
    cache_digest = hashlib.sha256(query_key.encode("utf-8")).hexdigest()[:32]
    cache_key = f"geocode:v1:{cache_digest}"

    cached = cache.get(cache_key)
    if cached is not None:
        if cached.country_code != "us":
            raise InvalidLocationError(
                f"Location '{cleaned}' resolved outside the United States ({cached.display_name})."
            )
        return cached

    db_entry = GeocodeCache.objects.filter(query_key=query_key).first()
    if db_entry is not None:
        result = GeocodedLocation(
            query=cleaned,
            display_name=db_entry.display_name,
            latitude=db_entry.latitude,
            longitude=db_entry.longitude,
            country_code=db_entry.country_code,
        )
        cache.set(cache_key, result, timeout=settings.GEOCODE_CACHE_TTL)
        if result.country_code != "us":
            raise InvalidLocationError(
                f"Location '{cleaned}' resolved outside the United States ({result.display_name})."
            )
        return result

    url = f"{settings.NOMINATIM_BASE_URL}/search"
    params = {
        "q": cleaned,
        "format": "json",
        "addressdetails": 1,
        "limit": 1,
    }
    headers = {"User-Agent": settings.NOMINATIM_USER_AGENT}

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise RoutingServiceError(
            f"Geocoding service timed out while resolving '{cleaned}'."
        ) from exc
    except requests.RequestException as exc:
        raise RoutingServiceError(
            f"Geocoding service error while resolving '{cleaned}': {exc}"
        ) from exc
    except ValueError as exc:
        raise RoutingServiceError(
            "Geocoding service returned invalid JSON."
        ) from exc

    if not payload:
        raise LocationNotFoundError(f"Could not geocode location '{cleaned}'.")

    top = payload[0]
    address = top.get("address") or {}
    country_code = str(address.get("country_code", "")).lower().strip()
    display_name = str(top.get("display_name", cleaned))

    try:
        latitude = float(top["lat"])
        longitude = float(top["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RoutingServiceError(
            f"Geocoding service returned malformed coordinates for '{cleaned}'."
        ) from exc

    result = GeocodedLocation(
        query=cleaned,
        display_name=display_name,
        latitude=latitude,
        longitude=longitude,
        country_code=country_code,
    )

    GeocodeCache.objects.update_or_create(
        query_key=query_key,
        defaults={
            "display_name": display_name[:500],
            "latitude": latitude,
            "longitude": longitude,
            "country_code": country_code[:10],
        },
    )
    cache.set(cache_key, result, timeout=settings.GEOCODE_CACHE_TTL)

    if country_code != "us":
        raise InvalidLocationError(
            f"Location '{cleaned}' must be within the USA (resolved to: {display_name})."
        )

    return result
