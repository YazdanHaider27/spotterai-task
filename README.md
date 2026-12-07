# Fuel Route Optimizer API

A production-quality Django REST Framework service that computes the driving route between two US locations and determines the **globally minimum-cost refueling strategy** using real OPIS fuel price data while honoring vehicle range and tank capacity constraints.

---

## Project Overview

Given a starting location and destination within the United States, the API:
1. Geocodes both locations via OpenStreetMap **Nominatim** (restricted to US locations and backed by persistent database + in-memory caching).
2. Fetches a single driving route via **OSRM** with **Leaflet-compatible GeoJSON** `LineString` geometry.
3. Matches US fuel stations from the supplied OPIS dataset (`dataset/fuel-prices-for-be-assessment.csv`) along the route corridor using a spatial grid index and local segment projection.
4. Solves the **Fixed-Route Gas Station Problem** using an exact lookahead / shortest-path dynamic programming algorithm to minimize total fuel expenditure.

---

## Architecture

```text
python project/
├── config/
│   ├── settings.py                 # Environment-driven Django & DRF configuration
│   ├── urls.py                     # Root URL routing (/api/v1/...)
│   ├── asgi.py / wsgi.py
├── dataset/
│   ├── fuel-prices-for-be-assessment.csv
│   └── us_city_coordinates.json    # Pre-resolved coordinates for all 3,813 US dataset cities
├── fuel_optimizer/
│   ├── management/commands/
│   │   └── load_fuel_stations.py   # Pandas ETL pipeline: clean, deduplicate, and load US stations
│   ├── services/
│   │   ├── exceptions.py           # Domain exception hierarchy mapped to HTTP status codes
│   │   ├── geocoding.py            # Nominatim client with LocMem + DB GeocodeCache
│   │   ├── osrm.py                 # Single-call OSRM route client with caching
│   │   ├── spatial.py              # Spatial grid + polyline projection for corridor matching
│   │   ├── optimizer.py            # Minimum-cost refueling optimization algorithm
│   │   └── route_optimizer.py      # End-to-end orchestration service
│   ├── tests/
│   │   ├── test_api.py             # API integration & error-handling tests
│   │   ├── test_loader.py          # Dataset ETL management command tests
│   │   ├── test_optimizer.py       # Optimization, range, residual fuel & edge-case tests
│   │   ├── test_services.py        # Geocoding & OSRM caching/failure tests
│   │   └── test_spatial.py         # Polyline corridor & deduplication tests
│   ├── models.py                   # FuelStation & GeocodeCache models
│   ├── serializers.py              # DRF input validation
│   ├── views.py                    # Thin DRF views
│   └── urls.py                     # /api/v1/optimize-route/ and /api/v1/health/
├── Fuel_Route_Optimizer.postman_collection.json
├── requirements.txt
├── .env.example
└── manage.py
```

---

## Installation & Environment Setup

### 1. Create and Activate a Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and adjust values if needed:

```powershell
Copy-Item .env.example .env
```

Key environment variables:
- `DJANGO_SECRET_KEY`: Django secret key
- `DJANGO_DEBUG`: `True` for local development, `False` in production
- `OSRM_BASE_URL`: Defaults to `https://router.project-osrm.org`
- `NOMINATIM_BASE_URL`: Defaults to `https://nominatim.openstreetmap.org`
- `NOMINATIM_USER_AGENT`: Identifying user-agent header sent to Nominatim/OSRM
- `HTTP_TIMEOUT_SECONDS`: HTTP timeout for upstream calls (default `15`)
- `VEHICLE_MAX_RANGE_MILES`: `500`
- `VEHICLE_MILES_PER_GALLON`: `10`
- `VEHICLE_TANK_CAPACITY_GALLONS`: `50`
- `ROUTE_CORRIDOR_MILES`: Primary highway corridor width in miles (default `10`, falls back to `ROUTE_CORRIDOR_MAX_MILES=25` on sparse rural corridors)

### 4. Run Migrations and Load the Fuel Dataset

```bash
python manage.py migrate
python manage.py load_fuel_stations
```

What `load_fuel_stations` does:
- Uses `pandas` to clean trailing whitespace, validate numeric fields, and filter out non-US entries (Canadian provinces present in the raw CSV).
- Deduplicates multiple OPIS price quotes per `OPIS Truckstop ID` by retaining the lowest listed retail price per physical truckstop.
- Resolves station coordinates from `dataset/us_city_coordinates.json` (100% coverage of all 3,813 unique US `(City, State)` pairs in the dataset, loading 6,626 unique US stations with zero runtime Nominatim calls).

---

## Running the Django Server

```bash
python manage.py runserver
```

Verify the service is ready:

```bash
curl http://127.0.0.1:8000/api/v1/health/
```

---

## API Usage

### Endpoint

`POST /api/v1/optimize-route/`

### Example Request

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL"
}
```

### Example Response (`200 OK`)

```json
{
  "success": true,
  "route": {
    "distance_miles": 790.57,
    "duration_minutes": 890.82,
    "geometry": {
      "type": "LineString",
      "coordinates": [
        [-74.005994, 40.712749],
        "... 12,833 Leaflet-compatible [lon, lat] points ...",
        [-87.624421, 41.875562]
      ]
    }
  },
  "vehicle": {
    "max_range_miles": 500,
    "miles_per_gallon": 10,
    "tank_capacity_gallons": 50
  },
  "fuel_stops": [
    {
      "opis_id": 72445,
      "name": "SHEETZ #639",
      "address": "I-80 Exit 223",
      "city": "Youngstown",
      "state": "OH",
      "coordinates": {
        "latitude": 41.099095,
        "longitude": -80.645902
      },
      "milepost_miles": 390.99,
      "distance_from_route_miles": 3.77,
      "distance_from_previous_stop_miles": 390.99,
      "price_per_gallon": 3.059,
      "fuel_remaining_on_arrival_gallons": 10.901,
      "gallons_purchased": 5.667,
      "fuel_after_refuel_gallons": 16.567,
      "fuel_cost": 17.33
    },
    {
      "opis_id": 72288,
      "name": "S&G #88",
      "address": "I-475 Exit 13 & US-20",
      "city": "Toledo",
      "state": "OH",
      "coordinates": {
        "latitude": 41.664071,
        "longitude": -83.581861
      },
      "milepost_miles": 556.67,
      "distance_from_route_miles": 5.78,
      "distance_from_previous_stop_miles": 165.67,
      "price_per_gallon": 3.009,
      "fuel_remaining_on_arrival_gallons": 0.0,
      "gallons_purchased": 23.39,
      "fuel_after_refuel_gallons": 23.39,
      "fuel_cost": 70.38
    }
  ],
  "fuel_summary": {
    "total_gallons_purchased": 29.057,
    "total_fuel_cost": 87.71,
    "currency": "USD"
  }
}
```

### Error Responses

- `400 Bad Request`: Missing/invalid payload fields, unresolvable location, or location outside the USA.
- `422 Unprocessable Entity`: No feasible driving route or refueling plan within the 500-mile range constraint.
- `503 Service Unavailable`: Upstream Nominatim or OSRM timeout/error.

A ready-to-import Postman collection is included at `Fuel_Route_Optimizer.postman_collection.json`.

---

## Routing Provider & Performance

- **Geocoding**: OpenStreetMap Nominatim (`/search`) resolves `start` and `finish` locations and verifies `country_code == "us"`. Results are cached in both Django's `LocMemCache` and the SQLite `GeocodeCache` model to avoid repeated API calls across requests or restarts.
- **Routing**: OSRM (`/route/v1/driving/...?overview=full&geometries=geojson`) fetches the driving distance, duration, and GeoJSON `LineString` in a **single HTTP request** per unique coordinate pair, cached via Django's cache framework.
- **Corridor Spatial Indexing**: Rather than checking every polyline vertex against every station (`O(S * V)`), `fuel_optimizer/services/spatial.py` executes a single bounding-box query on indexed `(latitude, longitude)` columns and indexes polyline segments into a 2D spatial grid hash so projection runs in tens of milliseconds even for coast-to-coast routes.

---

## Fuel Optimization Methodology

Implemented in `fuel_optimizer/services/optimizer.py` using the optimal lookahead / shortest-path algorithm for the **Fixed-Route Gas Station Problem** (Khuller, Malekian, & Mestre, 2007).

At each reachable station `i` (at milepost `d_i` with price `p_i` and current tank fuel `g`):
1. **Cheaper station within 500-mile range**: Let `j` be the closest reachable station ahead with `p_j < p_i`. Buy only the deficit `max(0, (d_j - d_i) / mpg - g)` so the vehicle arrives at `j` with `0` gallons (or coasts if `g` already suffices).
2. **Destination within 500-mile range (no cheaper station ahead)**: Buy only the deficit `max(0, (D - d_i) / mpg - g)` needed to reach the destination with `0` gallons remaining.
3. **Local minimum in the 500-mile window**: Fill the tank to capacity (`50` gallons), then advance to the cheapest reachable station within `500` miles.

From the start location (`mile = 0`), if `total_distance <= 500` miles, `0` stops are needed; otherwise the vehicle drives on its initial tank to the cheapest reachable station within range.

---

## Assumptions & Limitations

1. **Initial Tank State**: The vehicle starts at the origin with a **full tank (`50` gallons / `500` miles range)**. The optimizer function accepts an `initial_fuel_gallons` parameter if partial-tank starts are ever needed.
2. **Destination Residual Fuel**: Fuel remaining in the tank at the destination has **zero residual value**, so for trips >500 miles the algorithm buys only the exact fuel required to arrive at `0.0` gallons remaining.
3. **Dataset Deduplication & Coordinates**:
   - The supplied CSV (`fuel-prices-for-be-assessment.csv`) contains 8,151 rows across 6,738 unique OPIS IDs, including Canadian provinces (`AB`, `BC`, `MB`, `NB`, `NS`, `ON`, `QC`, `SK`, `YT`) and multiple price quotes per OPIS ID.
   - Canadian records are excluded when loading US stations, and multiple quotes for the same `OPIS Truckstop ID` are collapsed to the lowest retail price for that truckstop.
   - Because the supplied CSV provides `City` and `State` (plus highway exit descriptions) without latitude/longitude columns, station locations are anchored to their US Census / GeoNames / Nominatim city coordinates (`dataset/us_city_coordinates.json`). Consequently, two stations in the same city share city-centroid coordinates, and `spatial.py` deduplicates identical coordinates by keeping the lowest-priced station.
4. **Public OSRM / Nominatim Demo Servers**: Default upstream endpoints point to free public OSM servers (`router.project-osrm.org` and `nominatim.openstreetmap.org`), which enforce fair-use rate limits. For high-throughput production traffic, point `OSRM_BASE_URL` and `NOMINATIM_BASE_URL` in `.env` to self-hosted instances.

---

## Running Tests

Run the full Django test suite:

```bash
python manage.py test --verbosity=2
```
