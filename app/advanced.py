"""RoutingModel objectives, independent starts and explicitly scheduled driver breaks."""

from time import monotonic

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .fleet import validate_locks
from .solver import InfeasibleRoute, SolverTimeout

HORIZON = 48 * 3600 * 1000


def fixed_schedule(order, durations, windows, services, end_index, breaks=()):
    """Verify an entered order against the same fixed break schedule; never guess feasibility."""
    elapsed, legs, feasible = 0, [], True
    intervals = [(round(b["start_seconds"] * 1000), round(b["end_seconds"] * 1000)) for b in breaks]
    for a, b in zip(order, order[1:]):
        arrival = elapsed + round(durations[a][b] * 1000)
        for start, end in intervals:
            if elapsed < end and start < arrival:
                arrival += end - max(start, elapsed)
        start = max(arrival, max(0, windows[b][0]) * 1000 if windows[b] and b != end_index else 0)
        service = 0 if b == end_index else services[b] * 1000
        for lo, hi in intervals:
            if start < hi and lo < start + service:
                start = hi
        if windows[b] and b != end_index:
            feasible = feasible and start <= windows[b][1] * 1000
        pause = sum(max(0, min(start, hi) - max(elapsed, lo)) for lo, hi in intervals)
        waiting = max(0, start - elapsed - round(durations[a][b] * 1000) - pause)
        elapsed = start + service
        legs.append(
            {
                "from_index": a,
                "to_index": b,
                "arrival_seconds": arrival / 1000,
                "service_start_seconds": start / 1000,
                "waiting_seconds": waiting / 1000,
                "departure_seconds": elapsed / 1000,
                "is_return": b == end_index,
                "service_seconds": service / 1000,
            }
        )
    elapsed = max([elapsed] + [hi for _, hi in intervals])
    return {
        "legs": legs,
        "total_seconds": elapsed / 1000,
        "feasible": feasible and elapsed <= HORIZON,
    }


def solve_advanced(
    durations,
    capacities,
    demands,
    windows,
    services,
    starts,
    end_index,
    deliveries,
    return_to_depot=True,
    breaks=None,
    objective="total_driving",
    time_limit_seconds=3,
    locked_vehicles=None,
):
    n, count = len(durations), len(capacities)
    if (
        objective not in ("total_driving", "earliest_finish", "balanced_workload")
        or len(starts) != count
    ):
        raise ValueError("Invalid objective or vehicle starts.")
    total = sum(demands[i] for i in deliveries)
    bounds = [total if c is None else c for c in capacities]
    locks = validate_locks(locked_vehicles, deliveries, count, demands, bounds)
    if total > sum(bounds) or any(demands[i] > max(bounds) for i in deliveries):
        raise InfeasibleRoute("No feasible fleet assignment: demand exceeds capacity.")
    breaks = breaks or [None] * count
    costs = [[round(d * 1000) for d in row] for row in durations]
    if any(d < 0 or d > HORIZON for row in costs for d in row):
        raise ValueError("Advanced plans support at most 48 hours per road leg/route.")
    ends = [end_index] * count if return_to_depot else [n] * count
    manager = pywrapcp.RoutingIndexManager(n if return_to_depot else n + 1, count, starts, ends)
    routing = pywrapcp.RoutingModel(manager)
    for i, vehicle in locks.items():
        routing.VehicleVar(manager.NodeToIndex(i)).SetValue(vehicle)
    # Unused common depot/start nodes must never become mandatory delivery visits.
    endpoints = set(starts + ends)
    for i in range(n):
        if i not in deliveries and i not in endpoints:
            routing.AddDisjunction([manager.NodeToIndex(i)], 0)
            routing.solver().Add(routing.ActiveVar(manager.NodeToIndex(i)) == 0)

    def drive(a, b):
        i, j = manager.IndexToNode(a), manager.IndexToNode(b)
        if i == n or j == n or (routing.IsStart(a) and routing.IsEnd(b)):
            return 0
        return costs[i][j]

    drive_id = routing.RegisterTransitCallback(drive)
    routing.SetArcCostEvaluatorOfAllVehicles(
        drive_id
        if objective != "earliest_finish"
        else routing.RegisterTransitCallback(lambda a, b: 0)
    )

    def load(a):
        i = manager.IndexToNode(a)
        return demands[i] if i in deliveries else 0

    routing.AddDimensionWithVehicleCapacity(
        routing.RegisterUnaryTransitCallback(load), 0, bounds, True, "Load"
    )

    def transit(a, b):
        i = manager.IndexToNode(a)
        return drive(a, b) + (services[i] * 1000 if i in deliveries else 0)

    routing.AddDimension(routing.RegisterTransitCallback(transit), HORIZON, HORIZON, True, "Time")
    dim = routing.GetDimensionOrDie("Time")
    for i in deliveries:
        if windows[i]:
            lo, hi = max(0, windows[i][0] * 1000), min(HORIZON, windows[i][1] * 1000)
            if lo > hi:
                raise InfeasibleRoute("A remaining delivery window closes before departure.")
            dim.CumulVar(manager.NodeToIndex(i)).SetRange(lo, hi)
    if objective == "earliest_finish":
        dim.SetGlobalSpanCostCoefficient(1)
    elif objective == "balanced_workload":
        routing.AddDimension(routing.RegisterTransitCallback(transit), 0, HORIZON, True, "Work")
        work = routing.GetDimensionOrDie("Work")
        for v in range(count):
            work.SetQuadraticCostSoftSpanUpperBoundForVehicle(pywrapcp.BoundCost(0, 1), v)
    intervals = {}
    visits = [
        services[manager.IndexToNode(i)] * 1000 if manager.IndexToNode(i) in deliveries else 0
        for i in range(routing.Size())
    ]
    for v, rest in enumerate(breaks):
        if not rest:
            continue
        lo, hi, duration = rest
        lo, hi, duration = max(0, lo * 1000), hi * 1000, duration * 1000
        if lo + duration > hi or lo + duration > HORIZON:
            raise InfeasibleRoute(
                "The mandatory driver break cannot fit after departure inside its window."
            )
        interval = routing.solver().FixedDurationIntervalVar(
            lo, hi - duration, duration, False, f"break_{v}"
        )
        routing.solver().Add(interval.EndExpr() <= dim.CumulVar(routing.End(v)))
        dim.SetBreakIntervalsOfVehicle([interval], v, visits)
        routing.AddIntervalToAssignment(interval)
        intervals[v] = interval
    for v in range(count):
        routing.AddVariableMinimizedByFinalizer(dim.CumulVar(routing.End(v)))
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(time_limit_seconds)
    started = monotonic()
    assignment = routing.SolveWithParameters(params)
    status = routing.status()
    if assignment is None:
        if status == routing_enums_pb2.RoutingSearchStatus.ROUTING_INFEASIBLE:
            raise InfeasibleRoute(
                "No feasible routes meet the vehicle starts, windows, breaks and capacities."
            )
        raise SolverTimeout(
            "No feasible route found within the search limit. Feasibility is unknown; relax constraints or try again."
        )
    routes = []
    for v in range(count):
        index = routing.Start(v)
        indices = [index]
        while not routing.IsEnd(index):
            index = assignment.Value(routing.NextVar(index))
            indices.append(index)
        order = [manager.IndexToNode(i) for i in indices if manager.IndexToNode(i) < n]
        stops = [i for i in order[1:] if i in deliveries]
        rest = []
        if v in intervals:
            interval = intervals[v]
            rest = [
                {
                    "start_seconds": assignment.StartValue(interval) / 1000,
                    "end_seconds": assignment.EndValue(interval) / 1000,
                    "duration_seconds": assignment.DurationValue(interval) / 1000,
                    "location": "En route or at the starting point; no rest location was geocoded.",
                }
            ]
        if not stops:
            order = [starts[v]]
        schedule = fixed_schedule(order, durations, windows, services, end_index, rest)
        # Read actual service starts; independently verify travel, visits and break disjointness.
        legs = []
        for a, b in zip(indices, indices[1:]):
            i, j = manager.IndexToNode(a), manager.IndexToNode(b)
            if j == n or not stops:
                continue
            departure = assignment.Value(dim.CumulVar(a)) + (
                services[i] * 1000 if i in deliveries else 0
            )
            target = assignment.Value(dim.CumulVar(b))
            arrival = departure + costs[i][j]
            for pause in rest:
                lo, hi = round(pause["start_seconds"] * 1000), round(pause["end_seconds"] * 1000)
                if departure < hi and lo < arrival:
                    arrival += hi - max(lo, departure)
            service = services[j] * 1000 if j in deliveries else 0
            if (
                arrival > target
                or (
                    windows[j]
                    and j in deliveries
                    and not windows[j][0] * 1000 <= target <= windows[j][1] * 1000
                )
                or any(
                    target < r["end_seconds"] * 1000
                    and r["start_seconds"] * 1000 < target + service
                    for r in rest
                )
            ):
                raise SolverTimeout(
                    "The returned break/road schedule could not be verified; no route was published."
                )
            pause = sum(
                max(
                    0,
                    min(target, r["end_seconds"] * 1000)
                    - max(departure, r["start_seconds"] * 1000),
                )
                for r in rest
            )
            legs.append(
                {
                    "from_index": i,
                    "to_index": j,
                    "arrival_seconds": arrival / 1000,
                    "service_start_seconds": target / 1000,
                    "departure_seconds": (target + service) / 1000,
                    "service_seconds": service / 1000,
                    "waiting_seconds": max(0, (target - departure - costs[i][j] - pause) / 1000),
                    "is_return": return_to_depot and j == end_index,
                }
            )
        finish = assignment.Value(dim.CumulVar(routing.End(v))) / 1000
        if any(r["end_seconds"] > finish for r in rest):
            raise SolverTimeout("Driver break verification failed; no route was published.")
        schedule.update(legs=legs, total_seconds=finish, feasible=True)
        routes.append(
            {
                "vehicle_index": v,
                "order": order,
                "load": sum(demands[i] for i in stops),
                "capacity": capacities[v],
                "stop_count": len(stops),
                "drive_seconds": sum(durations[a][b] for a, b in zip(order, order[1:])),
                "schedule": schedule,
                "breaks": rest,
            }
        )
    visited = [i for r in routes for i in r["order"][1:] if i in deliveries]
    if (
        any(
            locks.get(i, r["vehicle_index"]) != r["vehicle_index"]
            for r in routes
            for i in r["order"][1:]
            if i in deliveries
        )
        or sorted(visited) != sorted(deliveries)
        or any(r["capacity"] is not None and r["load"] > r["capacity"] for r in routes)
    ):
        raise SolverTimeout("Returned assignments could not be verified; no route was published.")
    return {
        "routes": routes,
        "optimal": status == routing_enums_pb2.RoutingSearchStatus.ROUTING_OPTIMAL,
        "solver_status": status,
        "solver_seconds": monotonic() - started,
        "objective": objective,
    }
