#!/usr/bin/env python3
"""Bounded 10/25-stop solver benchmark on deterministic synthetic directed matrices.

No network, geographic approximation or real-world savings claim. Fixtures stay here,
never in the application/provider path. Use the real-road benchmark separately.
"""

import argparse
import random
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.fleet import solve_fleet
from app.models import MAX_STOPS
from app.solver import SolverTimeout, solve_route


def measure(count, fleet=False):
    if not 2 <= count <= MAX_STOPS:
        raise ValueError("Choose 2–25 stops.")
    rng = random.Random(42 + count)
    n = count + 1
    matrix = [
        [0.0 if i == j else float(rng.randrange(30, 900)) for j in range(n)] for i in range(n)
    ]
    started = perf_counter()
    try:
        if fleet:
            result = solve_fleet(
                matrix,
                [7] * 4,
                [0] + [1] * count,
                [None] * n,
                locked_vehicles={i: (i - 1) % 4 for i in range(1, n)},
            )
            visited = [i for r in result["routes"] for i in r["order"][1:] if i]
        else:
            result = solve_route(matrix)
            visited = result["order"][1:-1]
        if sorted(visited) != list(range(1, n)):
            raise ValueError("Solver omitted or repeated a stop.")
        status = "Proven optimal" if result["optimal"] else "Feasible; optimality unproven"
    except SolverTimeout:
        status = "503: feasibility unknown"
        visited = []
    return {
        "stops": count,
        "mode": "4 vehicles, all locked" if fleet else "Single driver",
        "seconds": round(perf_counter() - started, 3),
        "visited": len(visited),
        "status": status,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stops", nargs="+", type=int, default=[10, 25])
    args = parser.parse_args(argv)
    if any(not 2 <= n <= MAX_STOPS for n in args.stops):
        parser.error("Stop counts must be 2–25.")
    print("Synthetic directed fixtures; no real-road latency or savings claim.")
    print("| Stops | Mode | Seconds | Visited | Result |")
    print("| --- | --- | ---: | ---: | --- |")
    for count in args.stops:
        for fleet in (False, True):
            row = measure(count, fleet)
            print(
                f"| {row['stops']} | {row['mode']} | {row['seconds']:.3f} | {row['visited']} | {row['status']} |",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
