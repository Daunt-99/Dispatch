# Dispatch · Route optimizer

A working route planner for one driver, a depot, and up to **10 delivery stops**. Google OR-Tools optimizes **OSRM road travel time**, and Leaflet displays the road-following route on OpenStreetMap. Search for a business or address, choose its location from the dropdown, or move a draggable pin, then optimize again.

## Run

Requires Python 3.11+ and internet access for routing and map tiles.

On macOS or Linux, run `./run.sh`. It finds a compatible Python, creates an isolated environment, installs dependencies, and starts the app. Alternatively:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Start with the ten Chicago sample deliveries, or click a stop and search for your delivery location. For example, `Kroger Texas` lists distinct store branches with street addresses; choosing one fills its coordinates automatically. Refine broad searches with a city or street. You can rename the stop separately, and manual coordinates remain available under **Enter coordinates instead**. API documentation is available at `/docs`.

Docker is also supported:

```sh
docker build -t dispatch .
docker run --rm -p 127.0.0.1:8000:8000 dispatch
```

## How it works

1. OSRM's Table API calculates a directed matrix of road durations and distances. Direction matters because of one-way streets.
2. OR-Tools CP-SAT's circuit constraint visits every stop exactly once. The objective minimizes drive duration in integer milliseconds. A round trip returns to depot; an open route uses a virtual zero-cost return arc, which is removed from the actual itinerary.
3. The solver has a ten-second limit and reports whether optimality is proved. A feasible result is labeled honestly and never exceeds the entered-order cost. The UI compares both orders using the same matrix.
4. OSRM's Route API returns the road-following GeoJSON for the optimized order. Each leg includes driving time, distance, and arrival offset. Service time is added at deliveries only.

## Limits and data

- **Road estimates, not live traffic.** The public OSRM demo has no availability guarantee. For regular/production use, run your own OSRM instance and set `OSRM_URL`. No Google API key is required.
- Locations are snapped to drivable roads. Pins over 5 km from a road, disconnected matrices, and routing outages produce explicit errors; there is no straight-line fallback.
- Up to 10 stops, with at least two. No capacity constraints, time windows, multiple drivers, turn-by-turn navigation, or live dispatch tracking.
- Stop names, selected addresses, and coordinates are saved only in your browser's local storage. Search text is sent to Photon (an OpenStreetMap-based geocoder); coordinates are sent to the configured OSRM server. Map tile requests go to OpenStreetMap. Names are not sent to OSRM.
- Autocomplete is debounced and results are cached for an hour in a bounded cache. Business matches and general address matches are combined, with duplicate OSM objects removed. Photon's public demo has no availability guarantee or complete business listing; set `PHOTON_URL` to your own instance for regular production use.
- The backend uses a bounded two-minute in-memory routing cache and limits concurrent optimizations. Keep the default local bind, or deploy behind an authenticated gateway before exposing it to a public network.
- Leaflet 1.9.4 is vendored under `app/static/vendor`; its license is included. Tiles use OpenStreetMap attribution and its standard tile service. Follow its usage policy for production deployments.

## Test

```sh
pip install -r requirements-dev.txt
python -m pytest -q
```

Solver tests compare directed round-trip and open-route solutions to exhaustive search, including all-stop coverage. API tests simulate road-service responses to check accounting, validation, and failures. The UI also has a real OSRM smoke-test path.

## References

- [Google OR-Tools](https://developers.google.com/optimization)
- [OSRM Table and Route APIs](https://project-osrm.org/docs/v5.24.0/api/)
- [Leaflet](https://leafletjs.com/reference.html)
- [Photon place search](https://github.com/komoot/photon/blob/master/docs/api-v1.md)
- [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
