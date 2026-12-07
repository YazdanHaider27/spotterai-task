"""High-level orchestration service for route calculation and fuel optimization."""

from django.conf import settings

from fuel_optimizer.models import FuelStation
from fuel_optimizer.services.exceptions import NoFeasibleRouteError
from fuel_optimizer.services.geocoding import geocode_us_location
from fuel_optimizer.services.optimizer import optimize_fuel_stops
from fuel_optimizer.services.osrm import fetch_driving_route
from fuel_optimizer.services.spatial import find_stations_along_route


def build_optimized_route_response(start: str, finish: str) -> dict:
    """
    Geocode US start/finish locations, fetch driving route from OSRM,
    match stations along the route corridor, and compute optimal fuel stops.
    """
    start_loc = geocode_us_location(start)
    finish_loc = geocode_us_location(finish)

    route = fetch_driving_route(start_loc, finish_loc)

    max_range = float(settings.VEHICLE_MAX_RANGE_MILES)
    mpg = float(settings.VEHICLE_MILES_PER_GALLON)
    tank_capacity = float(settings.VEHICLE_TANK_CAPACITY_GALLONS)
    corridor_miles = float(settings.ROUTE_CORRIDOR_MILES)
    max_corridor_miles = float(settings.ROUTE_CORRIDOR_MAX_MILES)

    coordinates = route.geometry["coordinates"]
    if route.distance_miles > max_range and not FuelStation.objects.exists():
        raise NoFeasibleRouteError(
            "Fuel station dataset is not loaded. Run 'python manage.py load_fuel_stations' first."
        )

    candidates = find_stations_along_route(
        coordinates=coordinates,
        route_distance_miles=route.distance_miles,
        corridor_miles=corridor_miles,
    )

    try:
        optimization = optimize_fuel_stops(
            stations=candidates,
            total_distance_miles=route.distance_miles,
            max_range_miles=max_range,
            miles_per_gallon=mpg,
            tank_capacity_gallons=tank_capacity,
        )
    except NoFeasibleRouteError:
        # Fallback: widen corridor once for sparse rural highway stretches
        if max_corridor_miles > corridor_miles:
            candidates = find_stations_along_route(
                coordinates=coordinates,
                route_distance_miles=route.distance_miles,
                corridor_miles=max_corridor_miles,
            )
            optimization = optimize_fuel_stops(
                stations=candidates,
                total_distance_miles=route.distance_miles,
                max_range_miles=max_range,
                miles_per_gallon=mpg,
                tank_capacity_gallons=tank_capacity,
            )
        else:
            raise

    serialized_stops = [
        {
            "opis_id": stop.station.opis_id,
            "name": stop.station.name,
            "address": stop.station.address,
            "city": stop.station.city,
            "state": stop.station.state,
            "coordinates": {
                "latitude": stop.station.latitude,
                "longitude": stop.station.longitude,
            },
            "milepost_miles": stop.milepost_miles,
            "distance_from_route_miles": round(stop.station.distance_from_route_miles, 2),
            "distance_from_previous_stop_miles": stop.distance_from_previous_stop_miles,
            "price_per_gallon": round(stop.station.retail_price, 4),
            "fuel_remaining_on_arrival_gallons": stop.fuel_remaining_on_arrival_gallons,
            "gallons_purchased": stop.gallons_purchased,
            "fuel_after_refuel_gallons": stop.fuel_after_refuel_gallons,
            "fuel_cost": stop.fuel_cost,
        }
        for stop in optimization.fuel_stops
    ]

    return {
        "success": True,
        "route": {
            "distance_miles": round(route.distance_miles, 2),
            "duration_minutes": round(route.duration_minutes, 2),
            "geometry": route.geometry,
        },
        "vehicle": {
            "max_range_miles": int(max_range) if max_range.is_integer() else max_range,
            "miles_per_gallon": int(mpg) if mpg.is_integer() else mpg,
            "tank_capacity_gallons": (
                int(tank_capacity) if tank_capacity.is_integer() else tank_capacity
            ),
        },
        "fuel_stops": serialized_stops,
        "fuel_summary": {
            "total_gallons_purchased": optimization.total_gallons_purchased,
            "total_fuel_cost": optimization.total_fuel_cost,
            "currency": "USD",
        },
    }
