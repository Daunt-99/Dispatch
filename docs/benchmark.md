# Road benchmark

Run `python scripts/benchmark.py` from the repository root to print a fresh Markdown savings table. It fetches one real OSRM matrix and aborts on unavailable, disconnected, or invalid road data. `OSRM_URL` and `--osrm-url` select a provider. These cases use the exact single-vehicle solver; they are not fleet benchmarks. The Chicago sample requires a provider covering Chicago, so the Luxembourg Compose stack cannot run this benchmark.

Observed **2026-10-05 00:10:58 UTC** (October 4 locally), using `https://router.project-osrm.org`: ten Chicago sample deliveries, depart 09:00, three minutes service per delivery. The window case constrains stop 1 to 09:15–09:35 and stop 10 to 09:50–10:40. These are observations, not performance guarantees; road data and solver timing vary.

| Case | Entered drive (min) | Optimized drive (min) | Savings | Total incl. service/wait (min) | Solver |
| --- | ---: | ---: | ---: | ---: | --- |
| Chicago round trip | 107.5 | 53.8 | 49.9% | 83.8 | Proven optimal (0.012s) |
| Chicago open route | 99.9 | 46.8 | 53.2% | 76.8 | Proven optimal (0.008s) |
| Chicago time windows | 107.5 | 57.1 | N/A (entered order infeasible) | 87.2 | Proven optimal (0.016s) |

