"""Exact single-driver optimization using Google OR-Tools CP-SAT."""
from math import isfinite
from ortools.sat.python import cp_model


def solve_route(durations: list[list[float]], return_to_depot: bool = True) -> dict:
    n = len(durations)
    if not 3 <= n <= 11 or any(len(row) != n for row in durations):
        raise ValueError("Provide a square matrix for a depot and 2–10 stops.")
    if any(v is None or not isfinite(v) or v < 0 for row in durations for v in row):
        raise ValueError("Every location must be reachable by road from every other location.")
    costs = [[round(v * 1000) for v in row] for row in durations]
    model = cp_model.CpModel()
    arcs = {}
    for i in range(n):
        for j in range(n):
            if i != j:
                arcs[i, j] = model.new_bool_var(f"arc_{i}_{j}")
    model.add_circuit([(i, j, var) for (i, j), var in arcs.items()])
    # In an open route, returning to depot is a virtual zero-cost arc.
    model.minimize(sum((0 if j == 0 and not return_to_depot else costs[i][j]) * var
                       for (i, j), var in arcs.items()))
    baseline = list(range(n)) + ([0] if return_to_depot else [])
    hint = list(range(n)) + [0]
    hint_edges = set(zip(hint, hint[1:]))
    for edge, var in arcs.items():
        model.add_hint(var, int(edge in hint_edges))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10
    solver.parameters.num_search_workers = 4
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError("The solver could not find a route. Try again.")
    successor = {i: j for (i, j), var in arcs.items() if solver.value(var)}
    order = [0]
    current = successor[0]
    while current != 0:
        order.append(current)
        current = successor[current]
    if return_to_depot:
        order.append(0)
    # Never show a route worse than the input order after a timed-out search.
    cost = lambda path: sum(costs[a][b] for a, b in zip(path, path[1:]))
    if cost(order) > cost(baseline):
        order = baseline
    return {"order": order, "optimal": status == cp_model.OPTIMAL,
            "solver_seconds": solver.wall_time, "objective_seconds": cost(order) / 1000,
            "lower_bound_seconds": solver.best_objective_bound / 1000}
