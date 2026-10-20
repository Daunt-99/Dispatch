"""Single-driver road-time optimization with optional service-start windows."""

from math import isfinite

from ortools.sat.python import cp_model

from .models import MAX_STOPS


class InfeasibleRoute(ValueError):
    pass


class SolverTimeout(ValueError):
    pass


def service_at(service_seconds, index):
    return service_seconds[index] if isinstance(service_seconds, list) else service_seconds


def schedule_route(order, durations, windows=None, service_seconds=0, end_index=0):
    """Earliest service-start schedule, using the solver's integer milliseconds."""
    windows = windows or [None] * len(durations)
    elapsed = 0
    legs = []
    feasible = True
    for a, b in zip(order, order[1:]):
        elapsed += round(durations[a][b] * 1000)
        arrival = elapsed
        is_return = b == end_index
        window = windows[b] if not is_return else None
        if window:
            elapsed = max(elapsed, window[0] * 1000)
            feasible = feasible and elapsed <= window[1] * 1000
        start = elapsed
        service = 0 if is_return else service_at(service_seconds, b) * 1000
        elapsed += service
        legs.append(
            {
                "from_index": a,
                "to_index": b,
                "arrival_seconds": arrival / 1000,
                "service_start_seconds": start / 1000,
                "waiting_seconds": (start - arrival) / 1000,
                "departure_seconds": elapsed / 1000,
                "is_return": is_return,
                "service_seconds": service / 1000,
            }
        )
    return {"legs": legs, "total_seconds": elapsed / 1000, "feasible": feasible}


def solve_route(
    durations: list[list[float]],
    return_to_depot: bool = True,
    windows=None,
    service_seconds=0,
    end_index=0,
    allow_single_stop=False,
) -> dict:
    n = len(durations)
    minimum = 2 if allow_single_stop else 3
    if (
        not minimum <= n
        or n - 1 - bool(end_index) > MAX_STOPS
        or any(len(row) != n for row in durations)
    ):
        raise ValueError("Provide a square road matrix for a start and up to 25 delivery stops.")
    if any(v is None or not isfinite(v) or v < 0 for row in durations for v in row):
        raise ValueError("Every location must be reachable by road from every other location.")
    windows = windows or [None] * n
    if len(windows) != n or any(w and (len(w) != 2 or w[0] > w[1]) for w in windows):
        raise ValueError("Each time window needs an opening time no later than its closing time.")
    if (
        any(service_at(service_seconds, i) < 0 for i in range(n))
        or not 0 <= end_index < n
        or (end_index and not return_to_depot)
    ):
        raise ValueError("Invalid service time or route endpoint.")
    costs = [[round(v * 1000) for v in row] for row in durations]
    model = cp_model.CpModel()
    arcs = {
        (i, j): model.new_bool_var(f"arc_{i}_{j}") for i in range(n) for j in range(n) if i != j
    }
    model.add_circuit([(i, j, var) for (i, j), var in arcs.items()])
    if end_index:
        # A distinct original depot is the fixed endpoint; its return arc is virtual.
        model.add(arcs[end_index, 0] == 1)
    virtual_return = not return_to_depot or bool(end_index)
    model.minimize(
        sum((0 if j == 0 and virtual_return else costs[i][j]) * var for (i, j), var in arcs.items())
    )
    if any(windows):
        horizon = (
            sum(max(row) for row in costs)
            + sum(service_at(service_seconds, i) for i in range(n)) * 1000
        )
        horizon += max([0] + [max(0, w[0]) * 1000 for w in windows if w])
        starts = [model.new_int_var(0, max(1, horizon), f"start_{i}") for i in range(n)]
        model.add(starts[0] == 0)
        for i, window in enumerate(windows):
            if i and i != end_index and window:
                model.add(starts[i] >= window[0] * 1000)
                model.add(starts[i] <= window[1] * 1000)
        for (i, j), var in arcs.items():
            if j != 0:
                service = 0 if i == 0 or i == end_index else service_at(service_seconds, i) * 1000
                model.add(starts[j] >= starts[i] + service + costs[i][j]).only_enforce_if(var)
    deliveries = [i for i in range(1, n) if i != end_index]
    baseline = [0, *deliveries] + ([end_index] if return_to_depot else [])
    hint = [0, *deliveries] + ([end_index] if end_index else []) + [0]
    hint_edges = set(zip(hint, hint[1:]))
    for edge, var in arcs.items():
        model.add_hint(var, int(edge in hint_edges))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10
    solver.parameters.num_search_workers = 4
    status = solver.solve(model)
    if status == cp_model.INFEASIBLE:
        raise InfeasibleRoute(
            "No feasible route meets all delivery time windows at this departure time and service duration. Adjust the windows, departure time, or stop time."
        )
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise SolverTimeout(
            "The search limit was reached without a feasible route. Feasibility is unknown; try again or relax the time windows."
        )
    successor = {i: j for (i, j), var in arcs.items() if solver.value(var)}
    order, current = [0], successor[0]
    while current != 0:
        order.append(current)
        current = successor[current]
    if return_to_depot and not end_index:
        order.append(0)
    cost = lambda path: sum(costs[a][b] for a, b in zip(path, path[1:]))
    baseline_schedule = schedule_route(baseline, durations, windows, service_seconds, end_index)
    if baseline_schedule["feasible"] and cost(order) > cost(baseline):
        order = baseline
    return {
        "order": order,
        "optimal": status == cp_model.OPTIMAL,
        "solver_seconds": solver.wall_time,
        "objective_seconds": cost(order) / 1000,
        "lower_bound_seconds": solver.best_objective_bound / 1000,
        "baseline_feasible": baseline_schedule["feasible"],
    }
