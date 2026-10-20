"""Capacity- and window-constrained fleet routing; no heuristic proof claims."""

from math import isfinite
from time import monotonic
from typing import Any

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from .solver import InfeasibleRoute, SolverTimeout, schedule_route, service_at

COLORS = ["#e65836", "#2479b5", "#258354", "#9254ac"]


def validate_locks(locked_vehicles, deliveries, count, demands, bounds):
    locks = locked_vehicles or {}
    if any(
        i not in deliveries or not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < count
        for i, v in locks.items()
    ):
        raise ValueError("Assignment locks must reference delivery indices and existing vehicles.")
    if any(
        sum(demands[i] for i, owner in locks.items() if owner == v) > bounds[v]
        for v in range(count)
    ):
        raise InfeasibleRoute(
            "Locked delivery demand exceeds the assigned vehicle capacity. Explicitly unlock stops or increase its capacity."
        )
    return locks


def solve_fleet(
    durations: list[list[float]],
    capacities: list[int | None],
    demands: list[int],
    windows: list[tuple[int, int] | None],
    service_seconds: Any = 0,
    return_to_depot: bool = True,
    end_index: int = 0,
    time_limit_seconds: int = 3,
    locked_vehicles: dict[int, int] | None = None,
) -> dict[str, Any]:
    n, count = len(durations), len(capacities)
    if (
        not 1 <= count <= 4
        or len(demands) != n
        or len(windows) != n
        or any(len(row) != n for row in durations)
    ):
        raise ValueError("Invalid fleet road matrix or vehicle configuration.")
    if any(v is None or not isfinite(v) or v < 0 for row in durations for v in row):
        raise ValueError("Every location must be reachable by road.")
    if any(d < 0 for d in demands) or any(c is not None and c < 0 for c in capacities):
        raise ValueError("Demand and capacity must be nonnegative units.")
    deliveries = [i for i in range(1, n) if i != end_index]
    total_demand = sum(demands[i] for i in deliveries)
    bounds = [total_demand if c is None else c for c in capacities]
    locks = validate_locks(locked_vehicles, deliveries, count, demands, bounds)
    if total_demand > sum(bounds) or any(demands[i] > max(bounds) for i in deliveries):
        raise InfeasibleRoute(
            "No feasible fleet assignment: delivery demand exceeds available vehicle capacity."
        )
    if any(w and w[1] < 0 for i, w in enumerate(windows) if i in deliveries):
        raise InfeasibleRoute(
            "No feasible route: a remaining delivery window closes before departure."
        )
    end = end_index if return_to_depot else n
    manager = pywrapcp.RoutingIndexManager(
        n if return_to_depot else n + 1, count, [0] * count, [end] * count
    )
    routing = pywrapcp.RoutingModel(manager)
    for i, vehicle in locks.items():
        routing.VehicleVar(manager.NodeToIndex(i)).SetValue(vehicle)
    costs = [[round(v * 1000) for v in row] for row in durations]

    def drive(a: int, b: int) -> int:
        i, j = manager.IndexToNode(a), manager.IndexToNode(b)
        # Idle vehicles stay at the common start, including current-position mode.
        return 0 if i == n or j == n or (i == 0 and j == end) else costs[i][j]

    cost_callback = routing.RegisterTransitCallback(drive)
    routing.SetArcCostEvaluatorOfAllVehicles(cost_callback)

    def demand(a: int) -> int:
        i = manager.IndexToNode(a)
        return demands[i] if i in deliveries else 0

    routing.AddDimensionWithVehicleCapacity(
        routing.RegisterUnaryTransitCallback(demand), 0, bounds, True, "Load"
    )
    horizon = max(
        1,
        sum(max(row) for row in costs)
        + sum(service_at(service_seconds, i) for i in range(n)) * 1000
        + max([0] + [max(0, w[0]) * 1000 for w in windows if w]),
    )

    def transit(a: int, b: int) -> int:
        i = manager.IndexToNode(a)
        return drive(a, b) + (service_at(service_seconds, i) * 1000 if i in deliveries else 0)

    routing.AddDimension(routing.RegisterTransitCallback(transit), horizon, horizon, True, "Time")
    time_dimension = routing.GetDimensionOrDie("Time")
    for i in deliveries:
        window = windows[i]
        if window:
            opens, closes = window
            lo, hi = max(0, opens * 1000), min(horizon, closes * 1000)
            if lo > hi:
                raise InfeasibleRoute("No feasible route meets the delivery time windows.")
            time_dimension.CumulVar(manager.NodeToIndex(i)).SetRange(lo, hi)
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
                "No feasible fleet route meets the delivery windows and capacities."
            )
        if status == routing_enums_pb2.RoutingSearchStatus.ROUTING_INVALID:
            raise ValueError("The fleet routing model is invalid. Check vehicle settings.")
        raise SolverTimeout(
            "No feasible fleet route was found within the search limit. Feasibility is unknown; relax constraints or try again."
        )
    routes: list[dict[str, Any]] = []
    for vehicle in range(count):
        index, order = routing.Start(vehicle), [0]
        while not routing.IsEnd(index):
            index = assignment.Value(routing.NextVar(index))
            i = manager.IndexToNode(index)
            if i < n:
                order.append(i)
        stops = [i for i in order[1:] if i in deliveries]
        if not stops:
            order = [0]
        schedule = schedule_route(order, durations, windows, service_seconds, end_index)
        if not schedule["feasible"]:
            raise SolverTimeout(
                "The returned fleet schedule could not be verified; no route was published. Try again."
            )
        routes.append(
            {
                "order": order,
                "vehicle_index": vehicle,
                "load": sum(demands[i] for i in stops),
                "capacity": capacities[vehicle],
                "stop_count": len(stops),
                "drive_seconds": sum(durations[a][b] for a, b in zip(order, order[1:])),
            }
        )
    visited = [i for route in routes for i in route["order"][1:] if i in deliveries]
    if sorted(visited) != sorted(deliveries) or any(
        locks.get(i, route["vehicle_index"]) != route["vehicle_index"]
        for route in routes
        for i in route["order"][1:]
        if i in deliveries
    ):
        raise SolverTimeout(
            "Returned vehicle assignments could not be verified; no route was published."
        )
    return {
        "routes": routes,
        "optimal": status == routing_enums_pb2.RoutingSearchStatus.ROUTING_OPTIMAL,
        "solver_seconds": monotonic() - started,
        "solver_status": status,
    }
