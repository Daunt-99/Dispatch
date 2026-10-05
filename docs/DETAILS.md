# Solver, files, and limits

## Road data and solver

OSRM's Table API supplies directed road durations/distances; A→B may differ from B→A. No straight-line fallback exists. All requested points must be connected, including pairs a fleet solution might not use. Road outages or malformed responses return 502; disconnected roads, unconnectable points, and snapping over 5 km return 422. Snapping over 200 m is shown as a warning. OSRM's Route API supplies each active vehicle's road geometry; costs consistently use the Table matrix. Idle vehicles have no invented geometry.

One vehicle uses OR-Tools **CP-SAT**, preserving the exact model and ten-second search limit. Every remaining delivery is mandatory. Open routes omit a virtual return arc; continuation with return fixes the original depot endpoint. Costs use integer milliseconds. A cheaper feasible entered order replaces an unproven result; an infeasible baseline is never used as a fallback.

Multiple vehicles use OR-Tools **RoutingModel** with capacity/time dimensions, parallel cheapest insertion, and guided local search with a three-second limit. Every remaining stop is mandatory and assigned once. The objective minimizes **total fleet driving**, not earliest fleet completion or balanced work. Vehicles may be idle. Empty vehicles stay at the common origin, including continuation, without a separate return journey. Unlimited capacity uses the remaining total demand as a finite model bound. Depot demand is ignored; delivery demand is consumed load per assigned run with no replenishment. All vehicles start together at the common depot or current-position snapshot.

Only CP-SAT OPTIMAL or RoutingModel ROUTING_OPTIMAL yields **Minimum driving verified**. Other feasible statuses yield **Feasible · optimality unproven**. Capacity lower-bound contradictions, expired windows, and solver-proven infeasibility yield **422**. Routing failures/timeouts without a proof yield **503**, stating unknown feasibility. Returned fleet schedules are independently checked before publication; verification failure yields 503. No route is fabricated on failure.

Reordering uses the cached matrix immediately. Fleet comparisons hold the solved vehicle split fixed and reorder each vehicle's stops according to the entered list. They do not solve a new assignment or compare against an invented capacity-violating single-driver baseline. Savings may be negative. If an entered-order schedule violates a window, savings are suppressed. Fleet driving/distance/wait are sums; elapsed time is the maximum vehicle finish duration.

## Windows and continuation

Clock inputs use the same local day/clock basis, HH:mm. Optional windows constrain **service start**, inclusive of opening and closing. Early arrivals wait; service may finish after closing. Departure and service duration are shared. Service is an integer 0–60 minutes; imported nonstandard durations appear in the selector. Depot/current-position windows are rejected. No overnight windows, dates, DST/time-zone conversion, per-vehicle departure, or per-stop service duration.

Normal plans contain 2–10 deliveries. Continuation allows 1–10 total and at least one remaining delivery. Completed IDs must be unique delivery IDs. Turning continuation off restores the full list. Position is a snapshot, not tracking; for a fleet it is a **shared origin for every vehicle**, not independent driver GPS. Round trips end at the original depot; open routes end at the last assigned stop. All-completed plans are rejected.

## Files

CSV requires exact lowercase headers `name,lat,lng`. Optional headers: `id,address,demand,opens,closes`. Coordinates are decimal WGS84; demand defaults to 1 and must be an integer 0–1,000,000. Both window fields are needed together and ordered on the same day. IDs are generated when absent and must be unique. Blank lines, BOM and quoted commas are supported. Unknown/duplicate headers, bad column counts, invalid coordinates, missing names, invalid windows, duplicate IDs, and over ten deliveries produce row/field errors. Import is atomic; the resulting whole plan must also pass validation before Apply. CSV replaces deliveries, keeps depot/vehicles/settings, and clears completed IDs. No implicit address geocoding.

```csv
id,name,lat,lng,address,demand,opens,closes
a,Delivery A,49.6102,6.1314,Luxembourg center,2,09:00,11:00
b,Delivery B,49.6228,6.1455,Kirchberg,1,,
```

Plan JSON is `{ "version": 1, "plan": { ...OptimizeRequest... } }`; `/docs` describes the schema and `/api/plan/validate` validates it. Files save depot, deliveries, addresses, windows, demand, vehicle IDs/names/capacities, departure, shared service time, return setting, current position and completed IDs for the active mode. Unknown fields/versions, duplicate IDs, invalid constraints, and malformed JSON are rejected. Inactive position/completion snapshots, solved routes, and API keys are excluded. Loading requires a fresh road solve. Browser imports are limited to 100 KB, CSV text to 100,000 characters, API bodies to 200 KB. Closing preview applies nothing.

CSV exports contain ordered coordinates, arrival/service starts, wait/drive/distance, service duration, and windows. Formula-prefix names are escaped for spreadsheets. Imported planning CSV and exported itinerary CSV have **different schemas**; exports are not directly re-importable. GPX 1.1 contains requested ordered pins and an OSRM snapped-road track without invented dates/timestamps.

Google sections contain at most three intermediate waypoints and join endpoint-to-start. Labels count deliveries, excluding depot returns. Individual Google/Apple driving legs are also provided. Driver sheets contain locally generated QR codes for **each vehicle's sections**, with labels and scan order. Long routes need multiple scans; Maps products can ignore waypoints, and a single QR cannot guarantee ten-stop support on every phone. Maps recalculates roads/times and ignores windows, capacity, and service duration. Printing uses the browser dialog; Save as PDF creates a portable sheet.

## Backend access

`DISPATCH_API_KEY` optionally requires a constant-time checked `X-API-Key` on `/api/*` except `/api/health`. Root/static and API documentation stay public. No user accounts or key management. The UI key stays in page memory and disappears on refresh. Files/sheets exclude it. Plain `uvicorn` does not automatically load `.env`; supply environment variables in the launcher (Compose reads `.env`).

Sliding-minute limits use request client IP: default 60 API and 10 optimize calls/minute. 429 includes `Retry-After` and an explicit message. Invalid limit settings return 503, malformed Content-Length 400, oversized bodies 413 (including streamed bodies). Health is exempt. Counts are bounded to 4,096 client/bucket keys **per process**, not persistent/distributed; restarts clear them, and eviction can reset counts. Uvicorn's trusted proxy settings determine client IP; middleware does not itself trust forwarded headers. Configure `--forwarded-allow-ips` only for trusted proxies and use a gateway/TLS for remote production.

Road data is cached for two minutes (64 entries); search for an hour (128). Concurrency is limited to four optimizations and two place searches per process. Public OSRM/Photon have no production SLA. `OSRM_URL` and `PHOTON_URL` select self-hosted services.

## Data and map limits

No live traffic, priorities, heterogeneous speeds, pickups, multi-trip reloads, separate vehicle starts/ends, balancing objectives, continuous GPS, or turn-by-turn navigation. Optimality applies only to the supplied road matrix rounded to milliseconds, not future traffic or Maps recalculations.

The browser stores plan locations/settings locally. Search text goes to Photon, coordinates to OSRM, tiles to OSM. Names are not sent to OSRM. Geolocation is requested only through Use my location. Opening navigation links sends coordinates to that provider. Plan files contain precise locations. Autocomplete depends on OSM coverage and can return no matches.

Leaflet 1.9.4 is vendored with its license. Reduced-motion disables animations; damped wheel input and resize handling preserve smooth zoom. Respect [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/). Self-hosting routing/search does not self-host tiles or phone navigation.

## References

- [OR-Tools capacities](https://developers.google.com/optimization/routing/cvrp) and [time windows](https://developers.google.com/optimization/routing/vrptw)
- [OSRM APIs](https://project-osrm.org/docs/v5.24.0/api/)
- [Google Maps URLs and waypoint limits](https://developers.google.com/maps/documentation/urls/get-started)
- [Apple Maps links](https://developer.apple.com/library/archive/featuredarticles/iPhoneURLScheme_Reference/MapLinks/MapLinks.html)
