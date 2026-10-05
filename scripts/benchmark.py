#!/usr/bin/env python3
"""Print a reproducible Markdown savings table using actual OSRM road estimates."""

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

# Support `python scripts/benchmark.py` without installing a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.solver import schedule_route, solve_route

CHICAGO = [
    (41.8825, -87.6521),
    (41.9211, -87.6513),
    (41.8566, -87.6272),
    (41.9088, -87.6778),
    (41.8931, -87.6212),
    (41.9287, -87.7065),
    (41.8924, -87.6347),
    (41.8991, -87.6842),
    (41.9401, -87.6534),
    (41.8865, -87.6489),
    (41.9104, -87.6376),
]


def fetch_matrix(url, points=CHICAGO):
    coords = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
    response = httpx.get(
        f"{url.rstrip('/')}/table/v1/driving/{coords}",
        params={"annotations": "duration"},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    matrix = data.get("durations")
    if (
        data.get("code") != "Ok"
        or not matrix
        or len(matrix) != len(points)
        or any(len(row) != len(points) for row in matrix)
    ):
        raise ValueError("OSRM returned an incomplete road matrix; benchmark aborted.")
    if any(p.get("distance", 0) > 5000 for p in data.get("sources", [])):
        raise ValueError("An example pin is over 5 km from a drivable road; benchmark aborted.")
    return matrix


def savings_table(matrix):
    n = len(matrix)
    windowed: list[tuple[int, int] | None] = [None] * n
    windowed[1] = (15 * 60, 35 * 60)
    windowed[-1] = (50 * 60, 100 * 60)
    rows = []
    for label, closed, windows in [
        ("Chicago round trip", True, None),
        ("Chicago open route", False, None),
        ("Chicago time windows", True, windowed),
    ]:
        result = solve_route(matrix, closed, windows, service_seconds=180)
        baseline = [*range(n)] + ([0] if closed else [])
        entered = sum(matrix[a][b] for a, b in zip(baseline, baseline[1:]))
        drive = sum(matrix[a][b] for a, b in zip(result["order"], result["order"][1:]))
        schedule = schedule_route(result["order"], matrix, windows, 180)
        feasible = result["baseline_feasible"]
        rows.append(
            {
                "case": label,
                "entered": entered,
                "optimized": drive,
                "total": schedule["total_seconds"],
                "waiting": sum(x["waiting_seconds"] for x in schedule["legs"]),
                "savings": (100 * (entered - drive) / entered if entered else 0)
                if feasible
                else None,
                "optimal": result["optimal"],
                "solver_seconds": result["solver_seconds"],
            }
        )
    lines = [
        "| Case | Entered drive (min) | Optimized drive (min) | Savings | Total incl. service/wait (min) | Solver |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        savings = (
            f"{row['savings']:.1f}%"
            if row["savings"] is not None
            else "N/A (entered order infeasible)"
        )
        status = "Proven optimal" if row["optimal"] else "Feasible; not proven optimal"
        lines.append(
            f"| {row['case']} | {row['entered'] / 60:.1f} | {row['optimized'] / 60:.1f} | {savings} | {row['total'] / 60:.1f} | {status} ({row['solver_seconds']:.3f}s) |"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--osrm-url", default=os.getenv("OSRM_URL", "https://router.project-osrm.org")
    )
    args = parser.parse_args(argv)
    try:
        matrix = fetch_matrix(args.osrm_url)
        table = savings_table(matrix)
    except (httpx.HTTPError, ValueError) as exc:
        print(
            f"Benchmark failed: {exc}. No estimated or straight-line fallback was used.",
            file=sys.stderr,
        )
        return 1
    print(
        f"OSRM road estimates from {args.osrm_url} · {datetime.now(timezone.utc).isoformat(timespec='seconds')} · no live traffic"
    )
    print(
        "10 Chicago deliveries; depart 09:00; 3 minutes service each; window case: stop 1 09:15–09:35, stop 10 09:50–10:40. Driving is the objective; total includes service and waiting."
    )
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
