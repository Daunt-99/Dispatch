# Dispatch

[![Tests and coverage](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/test.yml/badge.svg)](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/test.yml)
[![Ruff](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/lint.yml/badge.svg)](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/lint.yml)
[![mypy](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/types.yml/badge.svg)](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/types.yml)
[![Regional Docker stack](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/compose.yml/badge.svg)](https://github.com/Daunt-99/dispatch-route-optimizer/actions/workflows/compose.yml)

Plan up to **10 delivery stops across 1–4 vehicles** with Google OR-Tools, real OSRM driving times, OpenStreetMap, and draggable Leaflet pins. Search addresses and businesses, set windows and capacities, compare entered order, and export driver routes.

**[Open Dispatch](https://dispatch-route-optimizer.onrender.com/)** · Hosted on
Render's free plan. The first visit after inactivity may take about a minute.

## Run

Python 3.11+ and internet access are required. On macOS/Linux:

```sh
./run.sh
```

Open [Dispatch](http://127.0.0.1:8000). Start with **Load sample route**, or search and select locations when editing a stop. Manual installation:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a public URL, [deploy the free Render Docker service](docs/HOSTING.md) using
`render.yaml`. Free hosting sleeps when idle; no paid add-ons are configured.

## Plan and drive

- **Vehicles & capacity:** choose 1–4 vehicles, name them, and optionally set integer capacities. Deliveries have nonnegative integer demand (default 1). Colored map routes and itineraries show assigned stops and loads. Vehicles share the depot, departure, service duration, and optional current-position snapshot.
- **Import CSV / Save plan / Load plan:** validate before applying. CSV replaces deliveries with row/field errors and no partial imports. JSON saves the active plan, including fleet and continuation settings. See [file formats](docs/DETAILS.md#files).
- **Drag to reorder:** comparison updates instantly from the directed road matrix. Fleet comparisons hold the solved vehicle assignments fixed. Edit a location or constraint to invalidate the result and solve again.
- **Delivery windows / Continue a run:** set same-day service-start windows, or set a current position and mark completed deliveries. Completed stops are excluded; round trips still end at the original depot.
- **Export / Maps:** choose a vehicle for CSV, GPX, Google Maps sections, Google legs, or Apple Maps legs. Endpoint labels identify sections with an “Opens in Google Maps” cue.
- **Driver sheets / QR:** print vehicle sheets; scan each vehicle's Google Maps sections in sequence on a phone. Mobile waypoint limits require multiple sections for longer routes.

<!-- Screenshot/GIF slot: replace this actual ten-stop capture with a GIF if desired. -->
![Real optimized ten-stop Chicago route](docs/dispatch-ten-stops.png)

## Honest limits

**No straight-line fallback. No live traffic.** “Minimum driving verified” requires a solver proof; feasible fleet results usually have **unproven optimality**. Proven infeasibility returns **422**; search failure with unknown feasibility returns **503**. Road outages return **502**. Navigation apps recalculate routes and do not enforce delivery windows.

Normal plans accept 2–10 deliveries; continuation supports 1–10 remaining. Fleets minimize **sum of vehicle driving time**, allow idle vehicles, and share a starting location. Capacity means one loading run without replenishment. No separate vehicle starts, overnight/date/time-zone windows, balancing objective, or live tracking. Fleet elapsed time is the last vehicle's finish; driving/service/wait metrics are sums. See [solver and limits](docs/DETAILS.md).

## Self-host and API settings

The Compose stack serves **Luxembourg** using matching regional OSRM and Photon data:

```sh
cp .env.example .env
docker compose --profile prepare run --rm prepare
docker compose --profile prepare run --rm osrm-prepare
docker compose up --build --wait --wait-timeout 300
```

Use locations inside Luxembourg; Chicago lies outside this dataset. Preparation needs network access and Docker resources; volumes retain data. [Self-host instructions](docs/SELF_HOST.md) cover other regions and updates. Map tiles still come from OpenStreetMap.

Optional `DISPATCH_API_KEY` requires `X-API-Key` except on public health. Enter it under **API access**; it stays in browser memory and is excluded from files. `DISPATCH_RATE_LIMIT` defaults to 60 API requests/minute/client and `DISPATCH_OPTIMIZE_LIMIT` to 10 optimizations; 0 disables a limit. Limits are bounded and per process; use a gateway for shared production limits and TLS. See [backend access](docs/DETAILS.md#backend-access).

## Development

```sh
pip install -r requirements-dev.txt
python -m pytest -q --cov --cov-report=term-missing --cov-report=html
ruff check app scripts tests
ruff format --check app scripts tests
mypy
```

CI runs pytest, Node helper tests, Ruff, and mypy on **every push and pull request**. Branch coverage must reach ≥80%; HTML/XML reports appear in the `coverage-report` artifact and job summary. A separate Docker workflow prepares real regional datasets and checks Photon search plus capacity-constrained OSRM fleet routing when deployment or app files change.

Run `python scripts/benchmark.py` for a fresh road savings table. [Benchmark observations](docs/benchmark.md) and [validation notes](VALIDATION.md) distinguish mocked tests from live checks.

**Segno** is the only added runtime package, for offline SVG QR generation. **Ruff, mypy, and pytest-cov** are development-only packages required for lint, types, and coverage. No new JavaScript packages. Dispatch code is [MIT licensed](LICENSE); vendored Leaflet retains its license, and OSM attribution and policies still apply.
