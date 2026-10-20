"""Small, provable constraint conflicts. Never infer infeasibility from a heuristic failure."""

from itertools import combinations
from typing import Any

from .models import OptimizeRequest, seconds


def constraint_issues(payload: OptimizeRequest, points, durations=None) -> list[dict[str, Any]]:
    remaining = [p for p in payload.stops if p.id not in payload.completed_stop_ids]
    vehicles = payload.vehicles
    total = sum(p.demand for p in remaining)
    capacities = {v.id: total if v.capacity is None else v.capacity for v in vehicles}
    locked_load = {
        v.id: sum(p.demand for p in remaining if p.locked_vehicle_id == v.id) for v in vehicles
    }
    issues = []

    def add(code, message, suggestions, stops=(), owners=()):
        issues.append(
            dict(
                code=code,
                message=message,
                suggestions=suggestions,
                stop_ids=[p.id for p in stops],
                vehicle_ids=[v.id for v in owners],
            )
        )

    if total > sum(capacities.values()):
        shortage = total - sum(capacities.values())
        add(
            "capacity_total",
            f"Delivery demand is {total} units, but fleet capacity is {sum(capacities.values())}: short by {shortage} units.",
            ["Increase fleet capacity or reduce delivery demand by at least the shortage."],
            remaining,
            vehicles,
        )
    for v in vehicles:
        load = locked_load[v.id]
        if load > capacities[v.id]:
            add(
                "capacity_locked",
                f"{v.name} has {load} locked demand units but capacity {capacities[v.id]}: short by {load - capacities[v.id]} units.",
                [
                    "Increase this vehicle’s capacity, or explicitly unlock/reassign some of these stops."
                ],
                [p for p in remaining if p.locked_vehicle_id == v.id],
                [v],
            )
    for p in remaining:
        if p.locked_vehicle_id:
            continue
        available = max(max(0, capacities[v.id] - locked_load[v.id]) for v in vehicles)
        if p.demand > available:
            add(
                "capacity_stop",
                f"{p.name} needs {p.demand} units in one vehicle; the largest remaining capacity after locked deliveries is {available}.",
                [
                    "Increase one vehicle’s capacity or explicitly change its locked assignments. Demand cannot be split between vehicles."
                ],
                [p],
                vehicles,
            )
    departure = seconds(payload.start_time)
    for v in vehicles:
        rest = v.driver_break
        if rest and max(departure, seconds(rest.opens)) + rest.duration_minutes * 60 > seconds(
            rest.closes
        ):
            add(
                "break_window",
                f"{v.name} cannot fit its {rest.duration_minutes}-minute mandatory break after departure at {payload.start_time} and before {rest.closes}.",
                ["Depart earlier or edit this vehicle’s break window/duration."],
                owners=[v],
            )
    for p in remaining:
        if p.time_window and seconds(p.time_window.closes) < departure:
            add(
                "window_departure",
                f"{p.name} closes at {p.time_window.closes}, before departure at {payload.start_time}.",
                ["Depart earlier or extend this stop’s closing time."],
                [p],
            )
    if durations is None:
        return issues
    # Directed shortest-path closure is an optimistic bound even for nonmetric matrices.
    # Ignore service, other deliveries and breaks here; never call a direct matrix arc a lower bound.
    lower = [[round(d * 1000) for d in row] for row in durations]
    n = len(points)
    for k in range(n):
        for i in range(n):
            for j in range(n):
                lower[i][j] = min(lower[i][j], lower[i][k] + lower[k][j])
    indices = {p.id: i for i, p in enumerate(points)}

    def eligible(p):
        return [
            v
            for v in vehicles
            if (p.locked_vehicle_id is None or p.locked_vehicle_id == v.id)
            and capacities[v.id] >= p.demand
        ]

    def arrival_bound(p):
        return min(
            lower[indices[v.start_location.id] if v.start_location else 0][indices[p.id]]
            for v in eligible(p)
        )

    earliest = {}
    for p in remaining:
        if not eligible(p):
            continue  # Capacity issues already identify the conflict.
        window = p.time_window
        earliest[p.id] = max(
            arrival_bound(p), (seconds(window.opens) - departure) * 1000 if window else 0
        )
        if (
            window
            and seconds(window.closes) >= departure
            and earliest[p.id] > (seconds(window.closes) - departure) * 1000
        ):
            bound = arrival_bound(p) / 60000
            add(
                "window_travel",
                f"{p.name} closes at {window.closes}; even an optimistic road-time bound from its eligible vehicle starts is {bound:.2f} minutes after departure at {payload.start_time}.",
                [
                    "Depart earlier, extend this window, or review the starting location/vehicle lock."
                ],
                [p],
                eligible(p),
            )
    # Two stops forced onto the same vehicle must have at least one possible visit order.
    for a, b in combinations(remaining, 2):
        if a.id not in earliest or b.id not in earliest or not a.time_window or not b.time_window:
            continue
        av, bv = eligible(a), eligible(b)
        if len(av) != 1 or len(bv) != 1 or av[0].id != bv[0].id:
            continue
        if any(
            issue["code"].startswith("window_") and any(p.id in issue["stop_ids"] for p in (a, b))
            for issue in issues
        ):
            continue

        def can_follow(first, second):
            service = (
                first.service_minutes
                if first.service_minutes is not None
                else payload.service_minutes
            ) * 60000
            return (
                earliest[first.id] + service + lower[indices[first.id]][indices[second.id]]
                <= (seconds(second.time_window.closes) - departure) * 1000
            )

        if not can_follow(a, b) and not can_follow(b, a):
            add(
                "window_pair",
                f"{a.name} and {b.name} cannot both meet their windows on {av[0].name}, in either visit order, even before other deliveries or breaks.",
                [
                    "Widen one window, reduce service time if accurate, or explicitly allow different vehicles."
                ],
                [a, b],
                av,
            )
    return issues
