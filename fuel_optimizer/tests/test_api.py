"""API integration tests for POST /api/v1/optimize-route/."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from fuel_optimizer.models import FuelStation
from fuel_optimizer.services.exceptions import (
    InvalidLocationError,
    RoutingServiceError,
)
from fuel_optimizer.services.geocoding import GeocodedLocation
from fuel_optimizer.services.osrm import DrivingRoute


class OptimizeRouteAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.url = "/api/v1/optimize-route/"

        FuelStation.objects.create(
            opis_id=5001,
            name="Midwest Stop",
            address="I-80 Exit 10",
            city="Youngstown",
            state="OH",
            rack_id=10,
            retail_price="3.10000000",
            latitude=41.0,
            longitude=-80.5,
        )

    @patch("fuel_optimizer.services.route_optimizer.fetch_driving_route")
    @patch("fuel_optimizer.services.route_optimizer.geocode_us_location")
    def test_optimize_route_success_response_structure(self, mock_geocode, mock_route):
        mock_geocode.side_effect = [
            GeocodedLocation("New York, NY", "New York, NY, USA", 40.7127, -74.0060, "us"),
            GeocodedLocation("Chicago, IL", "Chicago, IL, USA", 41.8781, -87.6298, "us"),
        ]
        mock_route.return_value = DrivingRoute(
            distance_miles=780.0,
            duration_minutes=720.0,
            geometry={
                "type": "LineString",
                "coordinates": [
                    [-74.0060, 40.7127],
                    [-80.5, 41.0],
                    [-87.6298, 41.8781],
                ],
            },
        )

        resp = self.client.post(
            self.url,
            {"start": "New York, NY", "finish": "Chicago, IL"},
            format="json",
        )

        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertTrue(data["success"])
        self.assertEqual(data["route"]["distance_miles"], 780.0)
        self.assertEqual(data["route"]["duration_minutes"], 720.0)
        self.assertEqual(data["route"]["geometry"]["type"], "LineString")
        self.assertEqual(
            data["vehicle"],
            {
                "max_range_miles": 500,
                "miles_per_gallon": 10,
                "tank_capacity_gallons": 50,
            },
        )
        self.assertEqual(len(data["fuel_stops"]), 1)
        stop = data["fuel_stops"][0]
        self.assertEqual(stop["opis_id"], 5001)
        self.assertAlmostEqual(stop["gallons_purchased"], 28.0, places=2)
        self.assertAlmostEqual(data["fuel_summary"]["total_gallons_purchased"], 28.0, places=2)
        self.assertAlmostEqual(data["fuel_summary"]["total_fuel_cost"], 86.80, places=2)
        self.assertEqual(data["fuel_summary"]["currency"], "USD")

    def test_invalid_payload_returns_400(self):
        resp = self.client.post(self.url, {"start": ""}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["success"])

    @patch("fuel_optimizer.services.route_optimizer.geocode_us_location")
    def test_non_us_location_returns_400(self, mock_geocode):
        mock_geocode.side_effect = InvalidLocationError("Location outside USA")
        resp = self.client.post(
            self.url,
            {"start": "Toronto, Canada", "finish": "Chicago, IL"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["success"])

    @patch("fuel_optimizer.services.route_optimizer.fetch_driving_route")
    @patch("fuel_optimizer.services.route_optimizer.geocode_us_location")
    def test_no_feasible_route_returns_422(self, mock_geocode, mock_route):
        FuelStation.objects.all().delete()
        mock_geocode.side_effect = [
            GeocodedLocation("New York, NY", "New York, NY, USA", 40.7127, -74.0060, "us"),
            GeocodedLocation("Chicago, IL", "Chicago, IL, USA", 41.8781, -87.6298, "us"),
        ]
        mock_route.return_value = DrivingRoute(
            distance_miles=780.0,
            duration_minutes=720.0,
            geometry={
                "type": "LineString",
                "coordinates": [[-74.0060, 40.7127], [-87.6298, 41.8781]],
            },
        )
        resp = self.client.post(
            self.url,
            {"start": "New York, NY", "finish": "Chicago, IL"},
            format="json",
        )
        self.assertEqual(resp.status_code, 422)
        self.assertFalse(resp.json()["success"])

    @patch("fuel_optimizer.services.route_optimizer.geocode_us_location")
    def test_external_service_failure_returns_503(self, mock_geocode):
        mock_geocode.side_effect = RoutingServiceError("Upstream timeout")
        resp = self.client.post(
            self.url,
            {"start": "New York, NY", "finish": "Chicago, IL"},
            format="json",
        )
        self.assertEqual(resp.status_code, 503)
        self.assertFalse(resp.json()["success"])

    def test_health_endpoint(self):
        resp = self.client.get("/api/v1/health/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")
        self.assertEqual(resp.json()["stations_loaded"], 1)
