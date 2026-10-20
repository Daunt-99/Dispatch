# Dispatch

Plan up to **25 delivery stops across 1–4 vehicles** with Google OR-Tools, real OSRM road times and draggable Leaflet pins. Search addresses, set windows and capacities, compare entered order, and export routes.

<!-- Screenshot / animation slot: this is the actual ten-stop optimized capture. -->
![Real optimized ten-stop Chicago route](app/static/demo-poster.png)

**[Try it](https://dispatch-route-optimizer.onrender.com/app)** · [Home](https://dispatch-route-optimizer.onrender.com/) · [About & limits](https://dispatch-route-optimizer.onrender.com/about)

The free demo opens with an already optimized, **clearly labeled cached Chicago sample**, then requests a live refresh. The recorded [road benchmark](docs/benchmark.md) measures savings; it is not a guarantee. Render may take about a minute to wake after inactivity.

[![Tests and coverage](https://github.com/Daunt-99/Dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/Daunt-99/Dispatch/actions/workflows/test.yml)
[![Ruff](https://github.com/Daunt-99/Dispatch/actions/workflows/lint.yml/badge.svg)](https://github.com/Daunt-99/Dispatch/actions/workflows/lint.yml)
[![mypy](https://github.com/Daunt-99/Dispatch/actions/workflows/types.yml/badge.svg)](https://github.com/Daunt-99/Dispatch/actions/workflows/types.yml)
[![Regional Docker stack](https://github.com/Daunt-99/Dispatch/actions/workflows/compose.yml/badge.svg)](https://github.com/Daunt-99/Dispatch/actions/workflows/compose.yml)

## Run locally

Python 3.11+ and internet access:

```sh
./run.sh
```

Open [the planner](http://127.0.0.1:8000/app). `/` is the landing page; `/planner`, `/index.html`, `/static/index.html` and trailing `/app/` redirect to `/app`. Existing API paths remain compatible. Saved plans stay in your browser; changing origin requires Save plan / Load plan.

## Plan and drive

- Search for locations or drag map pins. Reorder deliveries to compare costs instantly from the same directed road matrix.
- Add vehicles with separate starts, capacities, delivery windows, per-stop service, mandatory breaks and vehicle assignment locks. Choose least driving, earliest fleet finish, or balanced workload.
- Import CSV coordinates or review address-only matches, including delivery notes and per-stop service time. Save/load JSON plans and keep named plans and customers in this browser. Files exclude API keys and solved results.
- Use phone-friendly Driver mode for notes, navigation, delivery/failure/skip progress and retries. Prepare offline access to a saved run; reconnect for new road estimates.
- Open Google/Apple Maps links, export CSV/GPX, or print driver sheets with route QR codes. Archive runs and back up plans/progress as files.

**No straight-line fallback or live traffic.** Optimality requires a proof; feasible results without one are labeled unproven. Infeasibility returns 422, unknown feasibility after a search limit 503, and road-provider failures 502. A recorded sample is never substituted for a changed/custom plan. Navigation apps recalculate routes and do not enforce windows. [Full method and limits](docs/DETAILS.md).

## Development and documentation

Development builds require Node 22+; the deployed Python app does not.

```sh
pip install -r requirements-dev.txt
npm ci --ignore-scripts
npm run build
python -m pytest -q --cov --cov-report=term-missing --cov-report=html
ruff check app scripts tests
ruff format --check app scripts tests
mypy
```

CI runs tests, Node helper checks, Ruff and mypy on every push and pull request, with an **80% branch-inclusive coverage gate** and downloadable HTML/XML reports. CI also rebuilds assets and checks that committed minified files match their sources. The regional Docker workflow checks real Luxembourg providers when deployment/app files change.

- [Driver workflow, saved plans, offline access and fleet goals](docs/DRIVER.md)
- [25-stop measurements, vehicle locks and conflict explanations](docs/SCALING.md) · `python scripts/scale_benchmark.py`
- [Measured before/after latency and profiling](docs/PERFORMANCE.md) · `python scripts/performance.py --lean`
- [Real road savings benchmark](docs/benchmark.md) · `python scripts/benchmark.py`
- [Free hosting and health monitoring](docs/HOSTING.md)
- [Luxembourg Compose / other regions](docs/SELF_HOST.md)
- [API key, rate limits, file formats, solver and limits](docs/DETAILS.md)
- [GitHub description, topics and social preview notes](docs/REPOSITORY.md)
- [Validation](VALIDATION.md) · [Plan → optimize → export walkthrough](app/static/demo-route.mp4) · [Full ten-stop screenshot](docs/dispatch-ten-stops.png)

No new runtime dependencies for this iteration. **Terser** is a pinned build-only JavaScript dependency because reliable minification needs a parser; generated assets are committed, so running the Python app or Docker image needs no Node installation. Existing Segno generates QR codes offline. Code is [MIT licensed](LICENSE); Leaflet retains its license and OpenStreetMap attribution/policies apply.
