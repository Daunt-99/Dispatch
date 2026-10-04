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
