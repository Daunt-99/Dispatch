# Dispatch · Route optimizer

A route planner for one driver, a depot, and up to **10 delivery stops**. Google OR-Tools minimizes **OSRM road driving time**, and Leaflet displays the road-following route on OpenStreetMap. Search for businesses or addresses, choose a location from the dropdown, or move a draggable pin.

<!-- Screenshot / GIF slot: add docs/dispatch-demo.gif here when available. -->
> **Demo screenshot or GIF:** reserved here for the map, draggable delivery order, comparison, and export controls.

## Run

Requires Python 3.11+ and internet access for routing, place search, and map tiles.

On macOS or Linux, run `./run.sh`. It finds a compatible Python, creates an isolated environment, installs dependencies, and starts the app. Alternatively:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Start with the Chicago sample or edit a stop. Search by business, city, or street address and select a matching location to fill its coordinates. Results depend on OpenStreetMap coverage; broad searches may need a city or street to narrow them. Stop labels are editable separately, and coordinates remain available under **Enter coordinates instead**. API documentation is at `/docs`.

Docker configuration is also included:

```sh
docker build -t dispatch .
docker run --rm -p 127.0.0.1:8000:8000 dispatch
```

## Plan, compare, and export

- **Reorder deliveries:** drag a grip in the entered-order list. On touch devices, drag the same grip. Arrow buttons and Arrow Up/Down on a focused grip provide keyboard alternatives. After optimization, reordering updates entered-order driving cost and savings instantly from the existing directed OSRM matrix. The optimized order and geometry stay visible. Editing locations, service time, departure time, completion status, or trip settings invalidates the result and requires another optimization.
- **Time windows:** edit a delivery, enable its optional window, and enter opening and closing times. These are same-day local clock times relative to the selected departure time. Service must **start** within the inclusive window; early arrivals wait, and service may finish after closing. Waiting, service starts, and finish time appear in the itinerary. Impossible windows produce an explicit infeasibility error. A feasible optimized route may require more driving than an infeasible entered order; savings are suppressed in that case.
- **Continue a delivery run:** expand **Reoptimize remaining deliveries**, use **Set on map** or **Use my location**, and mark completed stops in the list. Setting a position enables this mode and defaults departure to the device's current local time; check it before optimizing. Only remaining deliveries are routed, beginning at the chosen current position. **Return to depot** still ends at the original depot. One remaining delivery is supported; no remaining deliveries produces an explicit error. Turning the mode off restores planning from the depot with the complete stop list. Position is a snapshot, not continuous tracking.
- **Export / Maps:** download a CSV with ordered deliveries, coordinates, arrival/service-start times, waiting, leg driving distances/times, service durations, and windows. GPX 1.1 contains the ordered route points and an OSRM road-geometry track, without invented dates or timestamps. CSV cells with spreadsheet formula prefixes are escaped.
- **Navigation links:** Google Maps sections contain at most three intermediate waypoints so ten-stop routes fit mobile-browser limits; each section starts where the previous section ends. Individual Google Maps legs are also provided for products that ignore waypoints. Apple Maps uses individual driving legs for broad compatibility. Follow the links in order. Maps providers recalculate geometry and travel times and do not enforce Dispatch's windows or service durations.

## How it works and honest outcomes

1. OSRM's Table API supplies a directed matrix of road durations and distances. One-way streets can make A→B different from B→A. There is **no straight-line fallback**.
2. OR-Tools CP-SAT visits each remaining delivery exactly once. The objective is the sum of driving duration in integer milliseconds, **not earliest finish time**. Time windows add conditional service-start constraints, including driving and service from the preceding stop. Waiting is allowed and reported. An open route omits a virtual zero-cost return arc; a current-position round trip fixes the original depot as its endpoint.
3. The solver has a ten-second search limit. **Minimum driving verified** means optimality was proved for that matrix and constraints. **Feasible · optimality unproven** means the search found a valid route without proving the minimum. A feasible entered-order route is retained if it is cheaper than an unproven solution; an infeasible baseline is never used as a fallback. Reordering can introduce a cheaper feasible baseline after solving, so its comparison may show negative savings honestly.
4. Proven infeasibility returns HTTP 422 with an explanation. A search timeout without a feasible solution returns HTTP 503 and explicitly says feasibility is unknown. Routing outages/incomplete data return HTTP 502; disconnected roads or excessive snapping return HTTP 422. No route is invented for any failure.
5. OSRM's Route API supplies the road-following GeoJSON. Driving comparison and itinerary costs use the Table matrix, consistently across orders; the Route request determines the display geometry. Arrival scheduling uses the same integer-millisecond rounding as the solver.

## Benchmark

Run this explicitly when you want fresh road estimates (it is not part of CI):

```sh
python scripts/benchmark.py
# Optional: --osrm-url http://your-osrm-host:5000
```

The script fetches a real OSRM matrix once, solves three cases, and prints a Markdown savings table for this README. Network failures, disconnected data, or infeasibility abort with a nonzero exit code and an explicit error. There are no synthetic fallback costs. `OSRM_URL` is honored.

Observed **2026-10-05 00:10:58 UTC** (October 4 locally), using `https://router.project-osrm.org`: ten Chicago sample deliveries, depart 09:00, three minutes service per delivery. The window case constrains stop 1 to 09:15–09:35 and stop 10 to 09:50–10:40. These are observations, not performance guarantees; road data and solver timing vary.

| Case | Entered drive (min) | Optimized drive (min) | Savings | Total incl. service/wait (min) | Solver |
| --- | ---: | ---: | ---: | ---: | --- |
| Chicago round trip | 107.5 | 53.8 | 49.9% | 83.8 | Proven optimal (0.012s) |
| Chicago open route | 99.9 | 46.8 | 53.2% | 76.8 | Proven optimal (0.008s) |
| Chicago time windows | 107.5 | 57.1 | N/A (entered order infeasible) | 87.2 | Proven optimal (0.016s) |

## Limits and data

- **Road estimates, not live traffic.** Public OSRM and Photon demos have no availability guarantee. For regular production use, host your own instances and set `OSRM_URL` and `PHOTON_URL`. No Google API key is required.
- Normal planning accepts 2–10 deliveries; current-position planning supports 1–10 remaining deliveries. One driver only. No capacity constraints, priority deliveries, overnight windows, dates/time zones/DST conversion, turn-by-turn navigation, or live dispatch tracking. All clock inputs must use the same local day and clock basis. A depot has no time window. Service time is shared across all deliveries, 0–60 minutes through the API; the UI offers common durations up to 15 minutes.
- The objective minimizes driving among feasible orders, so the route with the least driving can finish later because of waiting. Optimality applies to the provided road matrix rounded to milliseconds, not to future traffic or a navigation provider's recalculated route.
- Pins over 5 km from a drivable road, disconnected matrices, and routing outages produce explicit errors. Snapping over 200 m is reported in the UI. GPX route points retain requested pins; its track follows OSRM's snapped road geometry.
- Stop labels, addresses, windows, coordinates, completion selections, and a chosen current-position snapshot are stored in your browser's local storage. Search text goes to Photon, optimization coordinates to OSRM, and tile requests to OpenStreetMap. Names are not sent to OSRM. Location permission is requested only when you click **Use my location**; if denied or unavailable, set it on the map. Opening navigation links sends their coordinates to the chosen Maps provider.
- Autocomplete is debounced; general address and business matches are combined and duplicate OSM objects removed. Results are cached for an hour in a bounded cache. Photon is not a complete business directory and can return no matches.
- The backend has a bounded two-minute routing cache and limits concurrent optimizations. Keep the local bind, or put an authenticated gateway in front before public deployment. Matrix costs returned to the browser are used only while the associated result is valid.
- Leaflet 1.9.4 is vendored with its license. Map zoom animations respect reduced-motion preferences; wheel input is damped and resize handling avoids unnecessary resets. Follow [OpenStreetMap's tile usage policy](https://operations.osmfoundation.org/policies/tiles/) for production.
- Google/Apple links are handoff links, not a guarantee of identical routes, timing, or waypoint support on every device. CSV/GPX downloads use browser file-download support. Docker configuration is supplied, but its build has not been verified here.

## Tests and CI

```sh
pip install -r requirements-dev.txt
python -m pytest -q
node --check app/static/app.js
node --check app/static/route-utils.js
```

GitHub Actions runs pytest on **every push and pull request**, with Python 3.11 and Node 22. No new Python or JavaScript package dependencies were added. The pytest suite also invokes Node's built-in test runner for the actual frontend cost/reorder helpers; that check is skipped locally only if Node is unavailable. CI installs Node explicitly.

Coverage includes exhaustive directed-route comparisons, all-stop coverage, time-window feasibility/waiting, honest optimality and timeout labels, current-position endpoints/completed deliveries, export order/escaping/geometry, instant reordered costs, benchmark calculations, and road-provider failures. Automated tests use mocked road responses; live benchmark observations are listed above. See [VALIDATION.md](VALIDATION.md) for browser checks and validation history.

## References

- [Google OR-Tools](https://developers.google.com/optimization)
- [OSRM Table and Route APIs](https://project-osrm.org/docs/v5.24.0/api/)
- [Leaflet](https://leafletjs.com/reference.html)
- [Photon place search](https://github.com/komoot/photon/blob/master/docs/api-v1.md)
- [Google Maps URL limits](https://developers.google.com/maps/documentation/urls/get-started)
- [Apple Maps direction links](https://developer.apple.com/library/archive/featuredarticles/iPhoneURLScheme_Reference/MapLinks/MapLinks.html)
