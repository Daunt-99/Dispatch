# 25-stop validation and scale measurements

Measured locally on **2026-10-20**, Python 3.11 / OR-Tools 9.15.6755. These are observations, not latency guarantees. No dependencies or solver time limits were added/increased.

## Repeatable solver workload

```sh
python scripts/scale_benchmark.py
```

Deterministic seeded **synthetic directed matrices**, integer seconds, ten or 25 deliveries. Four-vehicle cases lock every delivery round-robin, with capacity seven per vehicle. This measures real OR-Tools execution without HTTP, serialization, map rendering or provider latency; it is not geographic routing or a real-road savings claim. Fixtures exist only in the script/tests, never in the application routing path.

| Stops | Mode | Seconds | Visited | Result |
| --- | --- | ---: | ---: | --- |
| 10 | Single driver | 0.007 | 10 | Proven optimal |
| 10 | 4 vehicles, all locked | 3.003 | 10 | Feasible; optimality unproven |
| 25 | Single driver | 0.023 | 25 | Proven optimal |
| 25 | 4 vehicles, all locked | 3.001 | 25 | Feasible; optimality unproven |

No claim is made that arbitrary 25-stop instances solve this quickly. CP-SAT retains its ten-second limit, RoutingModel three seconds. The script reports an unsuccessful search as feasibility unknown, never as a proven impossible plan.

## Live road smoke check

The local app fetched real public OSRM road data for the ten Chicago sample locations plus fifteen test pins on a central-Chicago grid. Both plans returned HTTP 200 and visited every delivery exactly once. The fleet case reused the matrix cache from the single-driver request; each route geometry came from OSRM. No straight-line fallback or live traffic.

| 25-stop mode | Whole request | Solver | Verification |
| --- | ---: | ---: | --- |
| Single driver, return to depot | 0.686 s | 0.027 s | Proven optimal for this road matrix |
| Four vehicles, all assignments locked, capacity seven each | 3.476 s | 3.000 s | Feasible; optimality unproven; all locks/capacities respected |

This is one local-host observation using the provider's current data. It does not measure Render cold starts, worst-case plans, independent cold fleet requests or road savings. See [the recorded ten-stop road benchmark](benchmark.md) for the separate savings example.

Boundary regressions cover 25 versus 26 stops, normal/open/continuation solves, coordinate/address CSV imports, JSON/local restoration, Driver run backups, exports and four separate vehicle starts (30 matrix points). Existing no-fallback, provider-error, unknown-search and optimality checks remain enforced.
