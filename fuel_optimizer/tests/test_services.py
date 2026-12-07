"""Unit tests for Nominatim geocoding and OSRM routing services."""

from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase
import requests

from fuel_optimizer.models import GeocodeCache
from fuel_optimizer.services.exceptions import (
    InvalidLocationError,
    LocationNotFoundError,
    NoFeasibleRouteError,
    RoutingServiceError,
)
from fuel_optimizer.services.geocoding import GeocodedLocation, geocode_us_location
from fuel_optimizer.services.osrm import fetch_driving_route


class GeocodingServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("fuel_optimizer.services.geocoding.requests.get")
    def test_geocodes_and_caches_us_location(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = [
            {
                "lat": "40.7127281",
                "lon": "-74.0060152",
                "display_name": "New York, NY, USA",
                "address": {"country_code": "us"},
            }
        ]
        mock_get.return_value = mock_resp

        loc1 = geocode_us_location("New York, NY")
        loc2 = geocode_us_location("  new york,   ny ")

        self.assertAlmostEqual(loc1.latitude, 40.7127281)
        self.assertAlmostEqual(loc1.longitude, -74.0060152)
        self.assertEqual(loc1.latitude, loc2.latitude)
        # Second call served from cache without hitting Nominatim again
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(GeocodeCache.objects.count(), 1)

    @patch("fuel_optimizer.services.geocoding.requests.get")
    def test_rejects_non_us_location(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = [
            {
                "lat": "43.6534817",
                "lon": "-79.3839347",
                "display_name": "Toronto, Ontario, Canada",
                "address": {"country_code": "ca"},
            }
        ]
        mock_get.return_value = mock_resp

        with self.assertRaises(InvalidLocationError):
            geocode_us_location("Toronto, Canada")

    @patch("fuel_optimizer.services.geocoding.requests.get")
    def test_raises_not_found_for_unknown_location(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = []
        mock_get.return_value = mock_resp

        with self.assertRaises(LocationNotFoundError):
            geocode_us_location("Atlantis, ZZ")

    @patch("fuel_optimizer.services.geocoding.requests.get")
    def test_raises_service_error_on_timeout(self, mock_get):
        mock_get.side_effect = requests.Timeout("timed out")
        with self.assertRaises(RoutingServiceError):
            geocode_us_location("Boston, MA")


class OsrmServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.start = GeocodedLocation("New York, NY", "New York, NY", 40.7127, -74.0060, "us")
        self.finish = GeocodedLocation("Chicago, IL", "Chicago, IL", 41.8781, -87.6298, "us")

    @patch("fuel_optimizer.services.osrm.requests.get")
    def test_fetches_route_once_and_caches(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "code": "Ok",
            "routes": [
                {
                    "distance": 1272000.0,  # ~790.38 miles
                    "duration": 53400.0,    # 890 minutes
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-74.006, 40.7127], [-87.6298, 41.8781]],
                    },
                }
            ],
        }
        mock_get.return_value = mock_resp

        route1 = fetch_driving_route(self.start, self.finish)
        route2 = fetch_driving_route(self.start, self.finish)

        self.assertAlmostEqual(route1.distance_miles, 790.38, places=1)
        self.assertAlmostEqual(route1.duration_minutes, 890.0, places=1)
        self.assertEqual(route1.geometry["type"], "LineString")
        self.assertEqual(route1.distance_miles, route2.distance_miles)
        self.assertEqual(mock_get.call_count, 1)

    @patch("fuel_optimizer.services.osrm.requests.get")
    def test_handles_osrm_no_route(self, mock_get):
        mock_resp = Mock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {"code": "NoRoute", "message": "Impossible route"}
        mock_get.return_value = mock_resp

        with self.assertRaises(NoFeasibleRouteError):
            fetch_driving_route(self.start, self.finish)
