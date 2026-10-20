# From addresses to a delivery run

## Import and reuse

Choose **Import CSV**. Use coordinates as before, or provide `customer,address,delivery_notes,service_minutes`. `name` is accepted instead of `customer`; use only one name column. Coordinates and addresses can be mixed in one file, with both coordinates supplied together. For every address-only row, select **Find matching locations**, check the candidates, and choose the correct address/pin. A single result still needs confirmation. An OpenStreetMap link lets you inspect the chosen location. No match means no invented coordinate. All rows must validate before **Apply validated file** replaces the list. Search requires a connection; results depend on Photon coverage.

```csv
customer,address,delivery_notes,service_minutes
Example customer,"123 Main Street, Chicago, IL",Call on arrival,5
Another customer,"456 State Street, Chicago, IL",Use side entrance,0
```

These are illustrative addresses, not verified sample deliveries. Files support at most 25 stops, 100 KB and 1,000 characters of notes per stop. Optional `service_minutes` is an integer 0–60, including zero; blank uses the shared default. Notes appear in Driver mode, CSV and driver sheets. Coordinate-only CSV remains supported.

**Plans & customers** saves up to 20 named plan copies and 100 reusable customer addresses in this browser. Loading a saved plan copies its settings and requires a fresh road solve. Adding a saved customer gives it a new stop ID. Saving under the same name replaces that library entry; file export gives you a portable backup. No account, cloud sync or paid service is needed. Browser storage can be cleared or evicted; keep file backups.

## Start and complete a run

Optimize, open **Driver mode**, and choose **Start this route**. Select the driver/vehicle, inspect the next delivery and notes, and choose **Navigate** to open that stop in Google Maps. The app uses a recorded optimized schedule: times say **Planned service**, not live ETA. Google Maps recalculates its own route. This does not add turn-by-turn navigation or continuous tracking.

- **Delivered** records completion and the stop as the last visited position.
- **Failed delivery** records a visit and keeps the stop available for retry.
- **Skip for now** skips it without assuming the driver went there.
- **Retry** returns a failed/skipped stop to pending. **All stops / undo status** lets you correct an action in the current route.
- **Mark planned break taken** records the driver’s confirmation and excludes that break from future reoptimization of this run. It is a user-entered record, not automatic compliance verification.
- **Reoptimize from last visited stop** requires a connection and an actual visited stop. Delivered IDs are excluded; failed/skipped deliveries remain mandatory. The departure clock becomes now. Existing windows or mandatory breaks may have expired, producing explicit 422 or unknown-feasibility 503 errors. Review settings before retrying.

For a fleet, the selected vehicle's start becomes its last visited stop, with other starts left as saved. Remaining stops can be reassigned across the fleet; this is a new plan, not live dispatch tracking or independent GPS telemetry for all drivers. Configure accurate starts when other vehicles have moved. On successful reoptimization, driver progress and the original run ID are retained with the new remaining routes. Earlier completed stops remain in the run's completion count; the itinerary shows the current route.

**Finish and archive run** stores a summary (up to 50, oldest evicted), even when some deliveries failed. Run history distinguishes elapsed wall-clock time from initially planned driving. It does not claim measured actual driving, measured savings, or on-time performance. **Download run backup** saves the active plan, recorded schedule and progress; **Restore run backup** replaces the active run. Plan JSON and run backups serve different purposes; neither contains the API key. Addresses, notes and coordinates are local personal data, so handle exported files accordingly.

## Offline driver access

While connected, open Driver mode and choose **Keep driver mode available offline**. After the app confirms readiness, bookmark `/app?driver=1`. You can also add the app to the phone's home screen where supported. Start/save a run before disconnecting.

The service worker stores the public app shell and its versioned local assets, including the clearly labeled public Chicago sample already embedded in that shell. The active run and progress are stored separately in this browser. With no connection, reopen the bookmark to read the itinerary/notes and record outcomes. Browser storage persistence is not guaranteed. Run backups provide recovery. Offline setup needs HTTPS (localhost is allowed for development).

Live API responses, API keys, live OSRM/Photon responses and map tiles are never added to the service worker cache. The bundled public Chicago recording is the explicit exception already included in the app shell; it remains labeled cached. No offline optimization, new address lookup, offline map download or guaranteed offline Google Maps navigation is promised. Failed live requests retain explicit errors; the recorded Chicago demo stays labeled cached. An origin/server outage can trigger the saved shell even if the browser still reports internet connectivity.

## Fleet settings and limits

In **Vehicles & capacity**, set a separate searchable starting location for each vehicle or keep the shared depot/current position. All leave at the shared departure clock. Round trips still end at the original common depot; open trips finish at their last delivery. Idle vehicles stay at their start. A shared current position and individual starting locations cannot be combined.

Choose an optimization goal:

- **Least total driving** minimizes the sum of directed road times.
- **Earliest fleet finish** minimizes the latest vehicle finish, including service, waits and breaks. It can use more driving to finish sooner.
- **Balanced driving + service workload** minimizes the sum of squared per-vehicle driving-plus-service milliseconds, plus total driving milliseconds. It penalizes concentrated work, excludes waiting and rest from workload, and does not guarantee equal routes or a particular split.

Separate starts, non-default objectives or driver breaks use OR-Tools RoutingModel with the existing three-second search limit. The legacy single-driver least-driving setup remains CP-SAT with its ten-second limit. A proof label always refers to the selected objective; a feasible heuristic route is labeled unproven. Savings still compare driving against the entered order with fixed vehicle assignments; choosing another goal can legitimately increase driving. With breaks, the baseline uses the same fixed solved break intervals; its feasibility is independently checked. Reordering a break-constrained plan requires Optimize to verify that comparison again.

Each vehicle may have one mandatory 1–120-minute break whose entire duration must fit inside its same-day opening/closing window. Breaks may occur before driving, during a leg, or while waiting, and never overlap delivery service. They are time reservations, not selected parking/rest locations or legal hours-of-service certification. Even an idle vehicle with a configured break has that reservation at its start. Break timing appears in the itinerary, Driver mode, driver sheet and CSV (a separate Break row with blank coordinates). Maps/GPX navigation does not enforce breaks. Advanced schedules have a 48-hour route/leg horizon. There is no overnight break window, per-vehicle departure time or pickup/reload model in this release.

Infeasible validation/capacity/window/break constraints return 422 where proven; a search without a verified feasible result returns 503. Provider failures remain 502. Every requested point must be road-connected; all drawn routes come from OSRM. No new runtime or build dependencies were added.

## Keep deliveries with a vehicle

Edit a delivery and choose **Assigned vehicle → Locked to …**, or optimize first and use **Vehicles & capacity → Lock current assignments** to keep the solved split. Other stops stay automatic. Locks constrain the vehicle, not visit order or the next stop. **Unlock all stops** is explicit; reducing the fleet is blocked while a removed vehicle still has a locked stop.

Locks persist through reoptimization, plan JSON, local plan copies and run backups. Completed stops are excluded from demand and routing, while remaining locks still apply. CSV accepts optional `locked_vehicle_id` using a vehicle ID from the retained fleet; review/validate the entire plan before Apply. Reusable customer addresses do not retain vehicle locks. Unknown vehicles and endpoint locks are validation errors; capacity conflicts never silently remove a lock.

## Fix a conflicting plan

Optimize now explains proven conflicts with stop/vehicle names, capacity shortages and relevant times. Use **Edit …** or **Review vehicles** beside the explanation, make an accurate change, and optimize again. Suggestions do not change your plan. A conflict among the full constraints may not have an isolated cause; the message says when it cannot pinpoint one. A timed-out search still means feasibility is unknown, not that your plan is impossible. [Explanation limits](DETAILS.md#assignment-locks-and-conflict-explanations).
