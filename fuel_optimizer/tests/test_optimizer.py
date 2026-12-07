"""Unit tests for the fixed-route fuel optimization algorithm."""

from django.test import SimpleTestCase

from fuel_optimizer.services.exceptions import NoFeasibleRouteError
from fuel_optimizer.services.optimizer import optimize_fuel_stops
from fuel_optimizer.services.spatial import StationCandidate


def _station(
    opis_id: int,
    milepost: float,
    price: float,
    city: str = "TestCity",
    state: str = "OH",
) -> StationCandidate:
    return StationCandidate(
        opis_id=opis_id,
        name=f"Station {opis_id}",
        address="I-80",
        city=city,
        state=state,
        retail_price=price,
        latitude=40.0,
        longitude=-80.0,
        milepost_miles=milepost,
        distance_from_route_miles=1.0,
    )


class FuelOptimizerAlgorithmTests(SimpleTestCase):
    def test_short_trip_within_500_miles_requires_no_stops(self):
        stations = [_station(1, 150.0, 2.99), _station(2, 300.0, 2.89)]
        result = optimize_fuel_stops(stations, total_distance_miles=420.0)

        self.assertEqual(result.fuel_stops, [])
        self.assertEqual(result.total_gallons_purchased, 0.0)
        self.assertEqual(result.total_fuel_cost, 0.0)
        self.assertAlmostEqual(result.fuel_remaining_at_destination_gallons, 8.0, places=3)

    def test_exact_500_mile_boundary_requires_no_stops(self):
        result = optimize_fuel_stops([], total_distance_miles=500.0)

        self.assertEqual(result.fuel_stops, [])
        self.assertEqual(result.total_gallons_purchased, 0.0)
        self.assertEqual(result.total_fuel_cost, 0.0)
        self.assertAlmostEqual(result.fuel_remaining_at_destination_gallons, 0.0, places=3)

    def test_buys_only_enough_to_reach_cheaper_station_ahead(self):
        """
        Route: 800 miles, start with 50 gal (500 mi).
        - Station 1 at 300 mi: $4.00/gal (arrives with 20 gal).
        - Station 2 at 600 mi: $3.00/gal (cheaper, 300 mi from Station 1).
        Optimal: Buy 10 gal @ $4.00 at Station 1 (just enough to reach Station 2 empty),
        then buy 20 gal @ $3.00 at Station 2 to finish remaining 200 miles.
        Total cost = 10 * 4.00 + 20 * 3.00 = $100.00 (vs $120.00 if filling full at Station 1).
        """
        stations = [_station(1, 300.0, 4.00), _station(2, 600.0, 3.00)]
        result = optimize_fuel_stops(stations, total_distance_miles=800.0)

        self.assertEqual(len(result.fuel_stops), 2)
        stop1, stop2 = result.fuel_stops

        self.assertEqual(stop1.station.opis_id, 1)
        self.assertAlmostEqual(stop1.fuel_remaining_on_arrival_gallons, 20.0, places=3)
        self.assertAlmostEqual(stop1.gallons_purchased, 10.0, places=3)
        self.assertAlmostEqual(stop1.fuel_after_refuel_gallons, 30.0, places=3)
        self.assertAlmostEqual(stop1.fuel_cost, 40.0, places=2)

        self.assertEqual(stop2.station.opis_id, 2)
        self.assertAlmostEqual(stop2.fuel_remaining_on_arrival_gallons, 0.0, places=3)
        self.assertAlmostEqual(stop2.gallons_purchased, 20.0, places=3)
        self.assertAlmostEqual(stop2.fuel_cost, 60.0, places=2)

        self.assertAlmostEqual(result.total_gallons_purchased, 30.0, places=3)
        self.assertAlmostEqual(result.total_fuel_cost, 100.0, places=2)
        self.assertAlmostEqual(result.fuel_remaining_at_destination_gallons, 0.0, places=3)

    def test_fills_full_tank_at_cheapest_station_in_window_then_carries_residual(self):
        """
        Route: 1100 miles.
        - Station 1 at 400 mi: $2.50/gal (cheapest in [400, 900], arrives with 10 gal).
        - Station 2 at 700 mi: $3.50/gal
        - Station 3 at 850 mi: $3.20/gal
        Optimal: Fill to 50 gal (+40 gal @ $2.50 = $100) at Station 1,
        skip Station 2 ($3.50), arrive at Station 3 (850 mi) with 50 - 45 = 5 gal left,
        and buy 20 gal @ $3.20 = $64.00 to cover remaining 250 miles (25 gal needed).
        """
        stations = [
            _station(1, 400.0, 2.50),
            _station(2, 700.0, 3.50),
            _station(3, 850.0, 3.20),
        ]
        result = optimize_fuel_stops(stations, total_distance_miles=1100.0)

        self.assertEqual([s.station.opis_id for s in result.fuel_stops], [1, 3])
        self.assertAlmostEqual(result.fuel_stops[0].gallons_purchased, 40.0, places=3)
        self.assertAlmostEqual(result.fuel_stops[1].fuel_remaining_on_arrival_gallons, 5.0, places=3)
        self.assertAlmostEqual(result.fuel_stops[1].gallons_purchased, 20.0, places=3)
        self.assertAlmostEqual(result.total_gallons_purchased, 60.0, places=3)
        self.assertAlmostEqual(result.total_fuel_cost, 164.0, places=2)
        self.assertAlmostEqual(result.fuel_remaining_at_destination_gallons, 0.0, places=3)

    def test_skips_expensive_early_station_when_initial_tank_reaches_cheaper_one(self):
        """
        Route: 700 miles.
        - Station 1 at 100 mi: $4.50/gal
        - Station 2 at 450 mi: $3.00/gal (reachable on initial 50-gal tank)
        Optimal: Skip Station 1, arrive at Station 2 with 5 gal left, buy 20 gal @ $3.00.
        """
        stations = [_station(1, 100.0, 4.50), _station(2, 450.0, 3.00)]
        result = optimize_fuel_stops(stations, total_distance_miles=700.0)

        self.assertEqual(len(result.fuel_stops), 1)
        self.assertEqual(result.fuel_stops[0].station.opis_id, 2)
        self.assertAlmostEqual(result.fuel_stops[0].fuel_remaining_on_arrival_gallons, 5.0, places=3)
        self.assertAlmostEqual(result.fuel_stops[0].gallons_purchased, 20.0, places=3)
        self.assertAlmostEqual(result.total_fuel_cost, 60.0, places=2)

    def test_partial_initial_tank_support(self):
        stations = [_station(1, 100.0, 3.10)]
        result = optimize_fuel_stops(
            stations,
            total_distance_miles=300.0,
            initial_fuel_gallons=15.0,
        )
        self.assertEqual(len(result.fuel_stops), 1)
        self.assertAlmostEqual(result.fuel_stops[0].fuel_remaining_on_arrival_gallons, 5.0, places=3)
        self.assertAlmostEqual(result.fuel_stops[0].gallons_purchased, 15.0, places=3)
        self.assertAlmostEqual(result.total_fuel_cost, 46.50, places=2)

    def test_raises_when_no_stations_within_initial_500_miles(self):
        stations = [_station(1, 510.0, 3.00)]
        with self.assertRaises(NoFeasibleRouteError):
            optimize_fuel_stops(stations, total_distance_miles=800.0)

    def test_raises_when_gap_between_stations_exceeds_500_miles(self):
        stations = [_station(1, 200.0, 3.00), _station(2, 750.0, 3.10)]
        with self.assertRaises(NoFeasibleRouteError):
            optimize_fuel_stops(stations, total_distance_miles=900.0)

    def test_raises_when_last_station_cannot_reach_destination(self):
        stations = [_station(1, 400.0, 3.00)]
        with self.assertRaises(NoFeasibleRouteError):
            optimize_fuel_stops(stations, total_distance_miles=950.0)

    def test_never_exceeds_max_range_between_consecutive_stops(self):
        stations = [
            _station(1, 180.0, 3.40),
            _station(2, 460.0, 3.10),
            _station(3, 790.0, 3.60),
            _station(4, 920.0, 2.95),
            _station(5, 1380.0, 3.30),
        ]
        total_dist = 1600.0
        result = optimize_fuel_stops(stations, total_distance_miles=total_dist)

        prev = 0.0
        for stop in result.fuel_stops:
            self.assertLessEqual(stop.milepost_miles - prev, 500.0 + 1e-6)
            self.assertLessEqual(stop.fuel_after_refuel_gallons, 50.0 + 1e-6)
            self.assertGreaterEqual(stop.fuel_remaining_on_arrival_gallons, 0.0)
            prev = stop.milepost_miles
        self.assertLessEqual(total_dist - prev, 500.0 + 1e-6)

        sum_cost = round(sum(s.fuel_cost for s in result.fuel_stops), 2)
        self.assertEqual(result.total_fuel_cost, sum_cost)
