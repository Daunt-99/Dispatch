# Optimize latency and payload measurements

Measured locally on 2026-10-05 with Python 3.11, the same real OR-Tools single-vehicle solver, a deterministic directed eleven-point matrix (depot + ten deliveries), a 500-coordinate mocked road geometry, and **20 ms simulated provider delay per request**. Twelve cold and twelve warm requests per mode; medians include API validation, real solving, serialization and middleware. “Cold” clears the road-response cache before every request; “warm” keeps it. This is not live OSRM/Render latency, a cold-host measurement, or a road savings claim. See the separate [real road benchmark](benchmark.md) for savings.

| Mode | Cold road-cache median | Warm road-cache median | Decoded JSON bytes |
| --- | ---: | ---: | ---: |
| Before (full response) | 75.81 ms | 27.88 ms | 104,674 |
| After (planner, lazy exports) | 52.92 ms | 7.87 ms | 17,504 |
| After (compatible full response) | 62.57 ms | 12.02 ms | 104,662 |

The planner's median improved by **30.2% cold / 71.8% warm**, and its decoded payload shrank **83.3%**. QR caching also reduces repeated work for legacy full-response clients. Numbers vary with hardware and load; QR cache warming is part of repeated after/full requests. Gzip transfer bytes will differ from the decoded JSON sizes above. These are measurements, not guaranteed speedups.

Profiling before the change attributed 0.206 seconds of a four-request profiled run to printable sheets, almost all QR generation. That profiling run is diagnostic and was not used for the baseline timing table. Exports/QR generation were moved out of the planner solve response, duplicate per-vehicle matrix/geometry payloads were removed from the lean response, and repeated QR generation is bounded/cached. Independent fleet road requests now overlap. Identical concurrent road requests use single-flight deduplication. The existing two-minute road cache is preserved and now includes the provider in its key. A regular single-vehicle solve makes one matrix request and one optimized Route request on a miss; it never fetches a baseline route just to compare cost. All three measured runs made 13 table and 13 route requests across 24 solves (12 cold + one warm miss); no extra route calls were hidden in exports.

Reproduce the after measurements and inspect the profile:

```sh
python scripts/performance.py --iterations 12 --lean --output outputs/performance-after.json
python scripts/performance.py --iterations 12 --output outputs/performance-compatible.json
python scripts/performance.py --iterations 2 --profile outputs/optimize.prof
python -m pstats outputs/optimize.prof
```

The latency test runs a short mocked ten-stop workload with a loose 1.5-second ceiling to detect major regressions without pretending CI hardware is deterministic. Cache-call counts and payload bounds have separate assertions. The benchmark has no network requirement and never supplies mocked responses in the real application. Both solver time limits are unchanged.

Asset build: `npm ci --ignore-scripts && npm run build`. Terser is development-only; checked-in content-addressed assets need no Node runtime in the deployed container. CI rebuilds them and checks for source/output drift. CSS is compacted by the same build script without an extra package. The planner script is 34,194 bytes in source and 27,149 bytes minified (20.6% smaller); exports also move to a separate 2,510-byte lazy module. These sizes exclude gzip.
