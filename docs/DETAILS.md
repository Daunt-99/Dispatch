# Solver, files, and limits

## Road data and solver

OSRM's Table API supplies directed road durations/distances; A→B may differ from B→A. No straight-line fallback exists. All requested points must be connected, including pairs a fleet solution might not use. Road outages or malformed responses return 502; disconnected roads, unconnectable points, and snapping over 5 km return 422. Snapping over 200 m is shown as a warning. OSRM's Route API supplies each active vehicle's road geometry; costs consistently use the Table matrix. Idle vehicles have no invented geometry.

One vehicle uses OR-Tools **CP-SAT**, preserving the exact model and ten-second search limit. Every remaining delivery is mandatory. Open routes use a zero-cost virtual closing arc instead of a real return trip; continuation with return fixes the original depot endpoint. Costs use integer milliseconds. A cheaper feasible entered order replaces an unproven result; an infeasible baseline is never used as a fallback.

Multiple vehicles use OR-Tools **RoutingModel** with capacity/time dimensions, parallel cheapest insertion, and guided local search with a three-second limit. Every remaining stop is mandatory and assigned once. The default objective minimizes **total fleet driving**. Separate starts, breaks, earliest-finish and balanced driving/service-workload objectives use the advanced RoutingModel path described in [the driver guide](DRIVER.md). Vehicles may be idle. Empty vehicles stay at the common origin, including continuation, without a separate return journey. Unlimited capacity uses the remaining total demand as a finite model bound. Depot demand is ignored; delivery demand is consumed load per assigned run with no replenishment. All vehicles depart at the shared clock; each may have its own start or use the shared depot/current-position snapshot.

Only CP-SAT OPTIMAL or RoutingModel ROUTING_OPTIMAL yields a minimum-verified label for the **selected objective**; only the driving objective is labeled Minimum driving verified. Other feasible statuses yield **Feasible · optimality unproven**. Capacity lower-bound contradictions, expired windows, and solver-proven infeasibility yield **422**. Routing failures/timeouts without a proof yield **503**, stating unknown feasibility. Returned fleet schedules are independently checked before publication; verification failure yields 503. No route is fabricated on failure.

Reordering uses the cached matrix immediately. Fleet comparisons hold the solved vehicle split fixed and reorder each vehicle's stops according to the entered list. They do not solve a new assignment or compare against an invented capacity-violating single-driver baseline. Savings may be negative. If an entered-order schedule violates a window, savings are suppressed. Fleet driving/distance/wait are sums; elapsed time is the maximum vehicle finish duration.

## Windows and continuation

Clock inputs use the same local day/clock basis, HH:mm. Optional windows constrain **service start**, inclusive of opening and closing. Early arrivals wait; service may finish after closing. Departure and service duration are shared. Default service is an integer 0–60 minutes; imported nonstandard durations appear in the selector. Depot/current-position windows are rejected. Per-stop service_minutes (0–60) overrides the shared default, including zero. No overnight windows, dates, DST/time-zone conversion, or per-vehicle departure.

Normal plans contain 2–25 deliveries. Continuation allows 1–25 total and at least one remaining delivery. Completed IDs must be unique delivery IDs. Turning continuation off restores the full list. Shared current position is a snapshot for every vehicle, not independent GPS. Driver mode can instead update one separate vehicle start from its last visited stop; other saved starts stay unchanged. Round trips end at the original depot; open routes end at the last assigned stop. All-completed plans are rejected.

## Files

CSV uses lowercase `name` (or `customer`) and either `address` or paired `lat,lng` headers. Optional fields include `id,demand,opens,closes,delivery_notes,service_minutes,locked_vehicle_id`. Address-only rows return unresolved entries without coordinates; the UI requires the user to search and confirm every candidate before validation and Apply. No geocoder match is selected automatically. Coordinates are decimal WGS84; demand defaults to 1 and must be an integer 0–1,000,000. Both window fields are needed together and ordered on the same day. IDs are generated when absent and must be unique. Blank lines, BOM and quoted commas are supported. Unknown/duplicate headers, bad column counts, invalid coordinates, missing names, invalid windows, duplicate IDs, and over 25 deliveries produce row/field errors. Import is atomic; the resulting whole plan must also pass validation before Apply. CSV replaces deliveries, keeps depot/vehicles/settings, and clears completed IDs. Mixed address/coordinate rows preserve their input order; incomplete coordinate pairs are rejected. Notes are limited to 1,000 characters and escaped in printed/exported output.

```csv
id,name,lat,lng,address,demand,opens,closes
a,Delivery A,49.6102,6.1314,Luxembourg center,2,09:00,11:00
b,Delivery B,49.6228,6.1455,Kirchberg,1,,
```

Plan JSON is `{ "version": 1, "plan": { ...OptimizeRequest... } }`; `/docs` describes the schema and `/api/plan/validate` validates it. Files save depot, deliveries, addresses, windows, demand, vehicle IDs/names/capacities, per-delivery vehicle locks, departure, shared service time, return setting, current position and completed IDs for the active mode. Unknown fields/versions, duplicate IDs, invalid constraints, and malformed JSON are rejected. Inactive position/completion snapshots, solved routes, and API keys are excluded. Loading requires a fresh road solve. Browser imports are limited to 100 KB, CSV text to 100,000 characters, API bodies to 200 KB. Closing preview applies nothing.

CSV exports contain ordered coordinates, arrival/service starts, wait/drive/distance, service duration, and windows. Formula-prefix names are escaped for spreadsheets. Imported planning CSV and exported itinerary CSV have **different schemas**; exports are not directly re-importable. GPX 1.1 contains requested ordered pins and an OSRM snapped-road track without invented dates/timestamps.

Google sections contain at most three intermediate waypoints and join endpoint-to-start. Labels count deliveries, excluding depot returns. Individual Google/Apple driving legs are also provided. Driver sheets contain locally generated QR codes for **each vehicle's sections**, with labels and scan order. Long routes need multiple scans; Maps products can ignore waypoints, and a single QR cannot guarantee support for all stops on every phone. Maps recalculates roads/times and ignores windows, capacity, and service duration. Printing uses the browser dialog; Save as PDF creates a portable sheet.

## Backend access

`DISPATCH_API_KEY` optionally requires a constant-time checked `X-API-Key` on `/api/*` except `/api/health`. Root/static and API documentation stay public. No user accounts or key management. Driver progress and the local library are browser-local; there is no cross-device synchronization. The UI key stays in page memory and disappears on refresh. Files/sheets exclude it. Plain `uvicorn` does not automatically load `.env`; supply environment variables in the launcher (Compose reads `.env`).

Sliding-minute limits use request client IP: default 60 API and 10 optimize calls/minute. 429 includes `Retry-After` and an explicit message. Invalid limit settings return 503, malformed Content-Length 400, oversized bodies 413 (including streamed bodies). Health is exempt. Counts are bounded to 4,096 client/bucket keys **per process**, not persistent/distributed; restarts clear them, and eviction can reset counts. Uvicorn's trusted proxy settings determine client IP; middleware does not itself trust forwarded headers. Configure `--forwarded-allow-ips` only for trusted proxies and use a gateway/TLS for remote production.

Road data is cached for two minutes (64 entries); search for an hour (128). Concurrency is limited to four optimizations and two place searches per process. Public OSRM/Photon have no production SLA. `OSRM_URL` and `PHOTON_URL` select self-hosted services.

## Data and map limits

No live traffic, priorities, heterogeneous speeds, pickups, multi-trip reloads, separate return depots, continuous GPS or turn-by-turn navigation. Separate starting positions, selectable goals and mandatory breaks are supported; see [Driver guide](DRIVER.md) for their exact semantics and limits. Optimality applies only to the supplied road matrix rounded to milliseconds, not future traffic or Maps recalculations.

The browser stores plan locations/settings locally. Search text goes to Photon, coordinates to OSRM, tiles to OSM. Names are not sent to OSRM. Geolocation is requested only through Use my location. Opening navigation links sends coordinates to that provider. Plan files contain precise locations. Autocomplete depends on OSM coverage and can return no matches.

Leaflet 1.9.4 is vendored with its license. Reduced-motion disables animations; damped wheel input and resize handling preserve smooth zoom. Respect [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/). Self-hosting routing/search does not self-host tiles or phone navigation.

## References

- [OR-Tools capacities](https://developers.google.com/optimization/routing/cvrp) and [time windows](https://developers.google.com/optimization/routing/vrptw)
- [OSRM APIs](https://project-osrm.org/docs/v5.24.0/api/)
- [Google Maps URLs and waypoint limits](https://developers.google.com/maps/documentation/urls/get-started)
- [Apple Maps links](https://developer.apple.com/library/archive/featuredarticles/iPhoneURLScheme_Reference/MapLinks/MapLinks.html)

## Pages and the recorded demo

`/` is the landing page, `/app` the planner, and `/about` the short formulation/limits explanation. `/planner`, `/planner/`, `/index.html`, `/static/index.html` and `/app/` redirect permanently (308) to `/app`. Old links to `/` now show the landing page with a prominent Try it link; redirecting `/` would defeat the requested landing page.

The landing savings text is read at request time from the Chicago round-trip row in `docs/benchmark.md`. Missing/malformed measurements show “Unavailable,” never an invented percentage. Docker includes that document. [`app/data/chicago-sample.json`](../app/data/chicago-sample.json) records an actual public OSRM matrix, road geometry and CP-SAT solution with its capture timestamp. Its objective and bound agree. The initial page embeds that sample, displays its savings immediately, and explicitly labels it **cached / not live** while checking backend health and attempting a live optimization. Existing valid saved plans are preserved instead of replaced by the sample.

Only an exact matching plan can initially display the cached solution. Changing coordinates, labels, stop order, windows, departure time, service time, demands, capacities, completion or current-position settings prevents sample substitution. Editing invalidates the result; drag-to-reorder can continue comparing the recorded matrix but keeps its cached label. The server's live optimize endpoint never returns a cached sample on a failure, even for the sample plan. Sample exports and printed sheets remain available without OSRM, with explicit cached labels in the UI, printed sheet, CSV Source column and GPX metadata.

Health probing displays a “waking up the server” state during a slow connection, then switches to fetching roads once health succeeds. A free host cannot display application loading UI until it delivers the initial HTML; Render controls that initial cold-start page. Provider failures are explicit. A sample remains visibly cached after a failed refresh, while custom plans get the actual error without a substituted route. API keys are still required for live/custom operations and export APIs when configured; the public sample HTML contains only the public Chicago example.

## Response caching and lazy exports

OSRM table and ordered-route responses share a per-process LRU of 64 entries, with a 120-second TTL. Keys include provider URL, service, ordered coordinates rounded to six decimal places, and request parameters. Repeated stops still preserve ordering. Concurrent identical misses share one HTTP request; cancelling a waiter does not cancel another client's provider request. Errors and malformed geometry are not stored. Fleet road geometry requests run concurrently; idle vehicles need no geometry request. Photon already makes independent business/general searches concurrently and caches successful searches for an hour. Caches are process-local, not durable or shared between workers.

Single-vehicle CP-SAT retains its ten-second solver limit; fleet RoutingModel retains three seconds. These limits exclude road HTTP calls, serialization and exports. QR SVGs use a bounded 128-entry process cache; a changed navigation URL gets a different QR. Cache contents may include submitted coordinates/navigation URLs and disappear on eviction or process restart; there is no database or coordinate logging added here.

The default `POST /api/optimize` response still includes exports and printable HTML for existing clients. The planner uses `?include_exports=false`, which omits those heavy fields and redundant per-vehicle matrix/geometry copies. The aggregate matrix and geometry remain available. It returns an opaque `artifact_id` for `/api/results/{id}/exports` and `/api/results/{id}/driver-sheet`. These endpoints use a server-held immutable plan/result snapshot, never a client-submitted result. IDs are unguessable 192-bit tokens, expire after ten minutes, and are bounded to 64 snapshots per process; missing/expired IDs return 404 with instructions to optimize again. They are bearer capabilities under the existing optional shared API key, not per-user authenticated storage. Restarting the server loses these sessions. A cached public sample has separate `/api/demo/exports` and `/api/demo/driver-sheet` paths.

The export modal module, its HTML and driver iframe are fetched only on first use. Failed loads can be retried, and a result changed during loading prevents stale UI from opening. Exports do not trigger another solve or Road Route request. Vendored Leaflet URLs carry a version query and have year-long immutable cache headers. Generated JS/CSS filenames contain content hashes and receive the same long cache policy. HTML, source assets and API responses use revalidation/no-store as appropriate. HTTP gzip compresses sufficiently large responses. Location inputs retain 600 ms debounce, request cancellation and stale-result checks; solver skeletons respect reduced-motion preferences. The landing's looping video includes controls and pauses autoplay under reduced motion.

## Local library

Plans & customers stores up to 20 named plan copies and 100 customer addresses on this browser. Loading a named plan validates it and clears solved results. Reusing a customer assigns a fresh stop ID. Existing names replace their entries; removal is explicit. Quota errors are displayed. Export plan JSON for backup; clearing browser data removes the library. There is no cloud sync or new account.

## Driver and offline operation

See [Driver guide](DRIVER.md) for run outcomes, retries, elapsed versus planned metrics, backup formats, goals, starting positions, breaks and the 48-hour advanced schedule horizon. `/sw.js` is public, revalidated and versioned from the built asset manifest. Offline setup is opt-in and precaches only the public `/app` shell and local assets; it never caches live API/provider responses or map tiles. The explicitly cached public Chicago sample is already embedded in the saved public shell. It falls back only for planner navigation/assets, never API calls. Snapshots/progress stay in local storage and are explicitly recorded estimates, not live ETAs.

## Assignment locks and conflict explanations

Each delivery may set `locked_vehicle_id` to an existing vehicle ID. OR-Tools' vehicle variable is fixed to that vehicle in both RoutingModel paths, and returned assignments are checked. Single-vehicle CP-SAT needs no additional assignment variable. Omitted/null locks keep automatic assignment; locks do not fix visit order or the next stop. Unknown vehicles, locks on starts/depots, and fleet removal that would orphan a lock are rejected. Plan version 1 remains compatible; older files need no new field. Remaining locks survive continuation; completed stops consume no remaining capacity. Locks never relax themselves.

A proven constraint conflict returns 422 with the compatible string `detail`, plus `proven_infeasible: true` and an `issues` array. Each issue includes a stable `code`, `message`, `stop_ids`, `vehicle_ids`, and review-only `suggestions`. Codes cover `capacity_total`, `capacity_locked`, `capacity_stop` (indivisible demand after reserved locked load), `window_departure`, `window_travel`, `window_pair`, `break_window`, and `combined_constraints`. The planner offers direct stop-edit/vehicle-review controls. Structural validation still uses FastAPI's field errors; disconnected roads remain their existing 422 errors.

Road-window diagnostics use a directed shortest-path closure of the integer-millisecond OSRM matrix as an optimistic lower bound, ignoring other service and breaks. A direct arc alone is not assumed to be a lower bound: nonmetric matrices must not create a false proof. Pair diagnostics only identify two stops forced to the same vehicle when both visit orders miss a window, accounting for service duration. They do not find every conflict or a minimal unsatisfiable subset. If OR-Tools proves the full model infeasible without an isolated reason, the message says so. A search without a verified feasible result remains 503 with feasibility unknown, without proven-conflict issues. Provider failures remain explicit 502. No suggestion is applied automatically, no stop is dropped, and no straight-line distance is used.

The supported boundary is **25 deliveries total**, across 1–4 vehicles, not 25 per vehicle. Matrix size can reach 30 points with four separate starts, or 27 in shared-current-position return mode. Search limits remain ten seconds for CP-SAT and three for RoutingModel; larger/tighter plans may be feasible but unproven, or return 503. Public provider/free-host availability and total request latency are not guaranteed. [Scale measurements](SCALING.md).
