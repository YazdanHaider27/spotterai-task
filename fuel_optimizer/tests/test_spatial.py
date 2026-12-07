"""Unit tests for spatial corridor matching along OSRM polylines."""

from django.test import TestCase

from fuel_optimizer.models import FuelStation
from fuel_optimizer.services.spatial import find_stations_along_route


class SpatialCorridorTests(TestCase):
    def setUp(self):
        # Straight east-west polyline roughly along latitude 40.0 from lon -85.0 to -80.0 (~265 mi)
        self.coords = [[-85.0, 40.0], [-82.5, 40.0], [-80.0, 40.0]]
        self.route_distance_miles = 265.0

        # Station directly on route at midpoint (-82.5, 40.0)
        FuelStation.objects.create(
            opis_id=1001,
            name="On Route Expensive",
            address="I-70",
            city="Midway",
            state="OH",
            rack_id=1,
            retail_price="3.50000000",
            latitude=40.0,
            longitude=-82.5,
        )
        # Cheaper duplicate at exact same coordinates
        FuelStation.objects.create(
            opis_id=1002,
            name="On Route Cheaper",
            address="I-70",
            city="Midway",
            state="OH",
            rack_id=1,
            retail_price="3.10000000",
            latitude=40.0,
            longitude=-82.5,
        )
        # Station ~5 miles north of route (5 / 69 ~ 0.072 deg)
        FuelStation.objects.create(
            opis_id=1003,
            name="Near Route",
            address="US-40",
            city="Northside",
            state="OH",
            rack_id=2,
            retail_price="3.20000000",
            latitude=40.072,
            longitude=-81.0,
        )
        # Station ~35 miles north of route (outside 10-mile corridor)
        FuelStation.objects.create(
            opis_id=1004,
            name="Far Off Route",
            address="SR-99",
            city="Faraway",
            state="OH",
            rack_id=3,
            retail_price="2.50000000",
            latitude=40.5,
            longitude=-82.0,
        )

    def test_filters_by_corridor_deduplicates_and_sorts_by_milepost(self):
        candidates = find_stations_along_route(
            coordinates=self.coords,
            route_distance_miles=self.route_distance_miles,
            corridor_miles=10.0,
        )
        self.assertEqual([c.opis_id for c in candidates], [1002, 1003])
        self.assertLess(candidates[0].milepost_miles, candidates[1].milepost_miles)
        self.assertAlmostEqual(candidates[0].distance_from_route_miles, 0.0, places=2)
        self.assertLessEqual(candidates[1].distance_from_route_miles, 10.0)
