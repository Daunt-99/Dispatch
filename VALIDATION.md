# Validation · October 4, 2026

- 14 automated tests passed on Python 3.11: exact optimization against exhaustive search for directed matrices, open and closed routes, all ten stops visited, stop-time accounting, coordinate/count/ID validation, disconnected roads, and upstream outages.
- JavaScript syntax, shell launcher syntax, and Git whitespace checks passed.
- Real OSRM round-trip requests returned a proved-optimal order for ten sample Chicago deliveries: about 54 minutes driving and 36.2 km, compared with about 107 minutes in the entered order. With three minutes per delivery, the total is about 84 minutes. These are road estimates without live traffic.
- Real OSRM open-route calculation returned ten deliveries with no depot-return leg, about 47 minutes driving, and 77 minutes including deliveries.
- Browser checks confirmed pin dragging updates coordinates and clears stale results; location editing, removing and adding stops, trip-type changes, and recalculation work.
- CSV export downloaded successfully; its header and sample rows were inspected.
- At a 390 px mobile viewport, document width and content width both measured 390 px, with no horizontal overflow. Desktop and mobile layouts were visually inspected. No browser console errors were observed.
- A map-sizing issue found during responsive checks was corrected with a container resize observer, explicit size invalidation before fitting, and non-animated bounds changes. Desktop road geometry and pins were rechecked after the fix.
- Leaflet JavaScript/CSS and its license are vendored. Map tiles and road routing still require internet access.

Docker configuration is supplied; a Docker build was not run in this environment.

## Address search update

- All 18 automated tests pass, including distinct store branches, address and coordinate normalization, cache reuse, regular address results, malformed-result filtering, empty results, and provider outages.
- Live `Kroger Texas` autocomplete returned distinct store addresses in Fort Worth, Texas City, Missouri City, Houston, and Dallas.
- Browser checks confirmed keyboard selection fills the stop label and coordinates, and saving an unselected new search is blocked so old coordinates cannot be silently reused. The user's existing deliveries were preserved during testing.

## Smooth map zoom update

- Restored Leaflet's map, tile, and marker animations for users without reduced-motion preferences. Wheel sensitivity is one-third of the Leaflet default, wheel input is grouped over 80 ms, and controls use half-level zoom increments.
- Container-size notifications are ignored unless dimensions actually change; real resize updates are grouped into an animation frame. Programmatic route fitting remains non-animated.
- JavaScript syntax and whitespace checks passed. Browser checks exercised zoom buttons, wheel zoom, and fitting all stops, confirmed animated markers remained present, and found no console errors. Existing delivery locations were preserved.

## Exports, delivery windows, and remaining deliveries · October 4, 2026

- 46 pytest cases pass on Python 3.11. The suite includes six Node built-in tests against the frontend's actual reorder/comparison helpers. Existing solver, API, search, and error tests continue to pass. No package dependencies were added.
- New checks compare time-window solutions against exhaustive feasible permutations; verify waiting, service-start boundaries, and infeasible baseline handling; distinguish proven infeasibility from unknown feasibility on timeout; and ensure feasible-only solver outcomes never claim optimality.
- Current-position API checks cover open and closed routes, a single remaining delivery, preserving the original depot endpoint, excluding completed coordinates from OSRM requests, and invalid or fully completed runs.
- CSV tests parse the generated data, including waiting, windows, formula escaping, and midnight rollover. GPX tests parse the XML, validate ordered route points and escaped labels, and confirm track coordinates match OSRM geometry. Maps-link tests verify visit order, section overlap, mobile waypoint limits, and per-leg endpoints.
- Browser checks ran on isolated port 8001, preserving the user's saved route on port 8000. Actual pointer dragging and arrow reordering updated baseline driving costs immediately while retaining the optimized geometry. Window editing and a live windowed OSRM route worked. Setting a current position on the map, marking two deliveries completed, and reoptimizing yielded eight deliveries from that position, ending at the original depot.
- The export dialog showed ordered Google Maps sections, individual Google legs, and Apple Maps legs. CSV and GPX download controls were exercised without console errors; the browser automation did not emit a download-completion event, so these new files were verified by automated content tests rather than a newly confirmed native download. Actual location permission and device Maps navigation were not invoked.
- The live benchmark fetched one real OSRM matrix and printed the README table: 49.9% round-trip driving savings and 53.2% open-route savings. The time-window case marked its entered order infeasible and did not claim savings. Timing and road estimates are observations, not guarantees.
- GitHub Actions was verified enabled for every push and pull request. The feature commit `d699fdd` passed [run 37246852493](https://github.com/Daunt-99/dispatch-route-optimizer/actions/runs/37246852493). Node 22 is explicitly installed so frontend helper tests cannot be skipped in CI.
- JavaScript syntax and Git whitespace checks passed. The usual port 8000 server was restarted with the new backend. Smooth Leaflet zoom settings remain in place. A full-page screenshot of the new current-position flow was saved outside the repository; the README includes a screenshot/GIF slot.

The existing httpx/Starlette test-client deprecation warning remains; all tests pass. Docker and continuous GPS/device navigation have not been tested.
