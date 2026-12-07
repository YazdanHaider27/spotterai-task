"""Optimal fixed-route fuel stop optimization algorithm."""

from dataclasses import dataclass

from fuel_optimizer.services.exceptions import NoFeasibleRouteError
from fuel_optimizer.services.spatial import StationCandidate


@dataclass(frozen=True)
class FuelStopPlan:
    station: StationCandidate
    milepost_miles: float
    distance_from_previous_stop_miles: float
    fuel_remaining_on_arrival_gallons: float
    gallons_purchased: float
    fuel_after_refuel_gallons: float
    fuel_cost: float


@dataclass(frozen=True)
class OptimizationResult:
    fuel_stops: list[FuelStopPlan]
    total_gallons_purchased: float
    total_fuel_cost: float
    fuel_remaining_at_destination_gallons: float


def optimize_fuel_stops(
    stations: list[StationCandidate],
    total_distance_miles: float,
    max_range_miles: float = 500.0,
    miles_per_gallon: float = 10.0,
    tank_capacity_gallons: float = 50.0,
    initial_fuel_gallons: float | None = None,
) -> OptimizationResult:
    """
    Compute the globally minimum-cost refueling plan along a fixed route.

    Implements the optimal lookahead / shortest-path algorithm for the
    Fixed-Route Gas Station Problem (Khuller, Malekian, Mestre, 2007):

    Assumptions:
    1. By default, the vehicle begins the trip with a full tank
       (`initial_fuel_gallons = tank_capacity_gallons`).
    2. Fuel remaining in the tank at the destination has zero residual value,
       so the optimal plan never purchases more fuel than required to reach
       the destination.
    3. Stations are ordered along the route by `milepost_miles`.

    Decision rules at each station `i` with price `p_i`:
    - If there is a strictly cheaper station `j` (`p_j < p_i`) reachable within
      `max_range_miles`, buy only the deficit needed to arrive at the closest
      such cheaper station `j` with an empty tank (or 0 if current fuel suffices).
    - Otherwise, if the destination is reachable within `max_range_miles`, buy
      only the deficit needed to reach the destination with 0 gallons remaining.
    - Otherwise, station `i` is the cheapest reachable option ahead; fill the
      tank to `tank_capacity_gallons` and drive to the cheapest station within
      `max_range_miles`.
    """
    if total_distance_miles < 0:
        raise ValueError("total_distance_miles must be non-negative.")
    if max_range_miles <= 0 or miles_per_gallon <= 0 or tank_capacity_gallons <= 0:
        raise ValueError("Vehicle parameters must be positive.")

    current_fuel = (
        tank_capacity_gallons if initial_fuel_gallons is None else float(initial_fuel_gallons)
    )
    if current_fuel < 0 or current_fuel > tank_capacity_gallons + 1e-9:
        raise ValueError("initial_fuel_gallons must be between 0 and tank_capacity_gallons.")

    if total_distance_miles <= current_fuel * miles_per_gallon + 1e-9:
        remaining = max(0.0, current_fuel - total_distance_miles / miles_per_gallon)
        return OptimizationResult(
            fuel_stops=[],
            total_gallons_purchased=0.0,
            total_fuel_cost=0.0,
            fuel_remaining_at_destination_gallons=round(remaining, 3),
        )

    ordered = sorted(
        (s for s in stations if 0.0 <= s.milepost_miles <= total_distance_miles),
        key=lambda s: (s.milepost_miles, s.retail_price, s.opis_id),
    )

    if not ordered:
        raise NoFeasibleRouteError(
            "No fuel stations found along the route within vehicle driving range."
        )

    eps = 1e-9
    initial_reach = current_fuel * miles_per_gallon
    initial_candidates = [
        idx for idx, st in enumerate(ordered) if st.milepost_miles <= initial_reach + eps
    ]
    if not initial_candidates:
        raise NoFeasibleRouteError(
            f"First fuel station at {ordered[0].milepost_miles:.1f} miles exceeds "
            f"initial driving range of {initial_reach:.1f} miles."
        )

    # Start at origin (0 miles) with `current_fuel` and drive to the cheapest
    # reachable station in the initial window.
    current_idx = min(
        initial_candidates,
        key=lambda i: (ordered[i].retail_price, ordered[i].milepost_miles),
    )
    current_dist = ordered[current_idx].milepost_miles
    current_fuel = max(0.0, current_fuel - current_dist / miles_per_gallon)
    prev_stop_milepost = 0.0

    stops: list[FuelStopPlan] = []

    while True:
        station = ordered[current_idx]
        window_limit = current_dist + max_range_miles

        reachable_ahead = [
            j
            for j in range(current_idx + 1, len(ordered))
            if ordered[j].milepost_miles <= window_limit + eps
        ]

        # Look for the first strictly cheaper station within max_range_miles
        cheaper_idx = None
        for j in reachable_ahead:
            if ordered[j].retail_price < station.retail_price - 1e-12:
                cheaper_idx = j
                break

        if cheaper_idx is not None:
            next_station = ordered[cheaper_idx]
            leg_miles = next_station.milepost_miles - current_dist
            needed_gallons = leg_miles / miles_per_gallon

            if current_fuel + eps >= needed_gallons:
                buy_gallons = 0.0
                fuel_after = current_fuel
            else:
                buy_gallons = needed_gallons - current_fuel
                fuel_after = needed_gallons

            if buy_gallons > 1e-6:
                stop_cost = round(buy_gallons * station.retail_price, 2)
                stops.append(
                    FuelStopPlan(
                        station=station,
                        milepost_miles=round(station.milepost_miles, 2),
                        distance_from_previous_stop_miles=round(
                            station.milepost_miles - prev_stop_milepost, 2
                        ),
                        fuel_remaining_on_arrival_gallons=round(current_fuel, 3),
                        gallons_purchased=round(buy_gallons, 3),
                        fuel_after_refuel_gallons=round(fuel_after, 3),
                        fuel_cost=stop_cost,
                    )
                )
                prev_stop_milepost = station.milepost_miles

            current_fuel = max(0.0, fuel_after - needed_gallons)
            current_dist = next_station.milepost_miles
            current_idx = cheaper_idx
            continue

        # No cheaper station within max_range_miles: check if destination is reachable
        remaining_to_dest = total_distance_miles - current_dist
        if remaining_to_dest <= max_range_miles + eps:
            needed_gallons = remaining_to_dest / miles_per_gallon
            if current_fuel + eps >= needed_gallons:
                buy_gallons = 0.0
                fuel_after = current_fuel
            else:
                buy_gallons = needed_gallons - current_fuel
                fuel_after = needed_gallons

            if buy_gallons > 1e-6:
                stop_cost = round(buy_gallons * station.retail_price, 2)
                stops.append(
                    FuelStopPlan(
                        station=station,
                        milepost_miles=round(station.milepost_miles, 2),
                        distance_from_previous_stop_miles=round(
                            station.milepost_miles - prev_stop_milepost, 2
                        ),
                        fuel_remaining_on_arrival_gallons=round(current_fuel, 3),
                        gallons_purchased=round(buy_gallons, 3),
                        fuel_after_refuel_gallons=round(fuel_after, 3),
                        fuel_cost=stop_cost,
                    )
                )

            fuel_at_dest = max(0.0, fuel_after - needed_gallons)
            total_gallons = round(sum(s.gallons_purchased for s in stops), 3)
            total_cost = round(sum(s.fuel_cost for s in stops), 2)
            return OptimizationResult(
                fuel_stops=stops,
                total_gallons_purchased=total_gallons,
                total_fuel_cost=total_cost,
                fuel_remaining_at_destination_gallons=round(fuel_at_dest, 3),
            )

        # Destination not yet reachable and current station is cheapest in window:
        # fill tank to capacity and drive to the cheapest reachable station ahead.
        if not reachable_ahead:
            raise NoFeasibleRouteError(
                f"Cannot reach another fuel station or destination within "
                f"{max_range_miles:.0f} miles after mile {current_dist:.1f} "
                f"({station.city}, {station.state})."
            )

        buy_gallons = max(0.0, tank_capacity_gallons - current_fuel)
        fuel_after = current_fuel + buy_gallons

        if buy_gallons > 1e-6:
            stop_cost = round(buy_gallons * station.retail_price, 2)
            stops.append(
                FuelStopPlan(
                    station=station,
                    milepost_miles=round(station.milepost_miles, 2),
                    distance_from_previous_stop_miles=round(
                        station.milepost_miles - prev_stop_milepost, 2
                    ),
                    fuel_remaining_on_arrival_gallons=round(current_fuel, 3),
                    gallons_purchased=round(buy_gallons, 3),
                    fuel_after_refuel_gallons=round(fuel_after, 3),
                    fuel_cost=stop_cost,
                )
            )
            prev_stop_milepost = station.milepost_miles

        next_idx = min(
            reachable_ahead,
            key=lambda j: (ordered[j].retail_price, ordered[j].milepost_miles),
        )
        next_station = ordered[next_idx]
        leg_gallons = (next_station.milepost_miles - current_dist) / miles_per_gallon
        current_fuel = max(0.0, fuel_after - leg_gallons)
        current_dist = next_station.milepost_miles
        current_idx = next_idx
