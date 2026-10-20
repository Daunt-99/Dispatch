from itertools import permutations, product

import httpx
import pytest
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from test_api import payload

from app.fleet import COLORS, solve_fleet
from app.main import app
from app.solver import InfeasibleRoute, SolverTimeout, schedule_route

MATRIX = [[0, 120, 600], [600, 0, 120], [120, 600, 0]]


def test_capacity_split_visits_every_stop_once():
    result = solve_fleet(MATRIX, [1, 1], [0, 1, 1], [None] * 3, time_limit_seconds=1)
    routes = result["routes"]
    assert sorted(i for r in routes for i in r["order"][1:-1]) == [1, 2]
    assert all(r["load"] == 1 and r["stop_count"] == 1 for r in routes)
    assert sum(r["drive_seconds"] for r in routes) == 1440
    assert not result["optimal"]  # a heuristic success is never a proof


@pytest.mark.parametrize("closed", [True, False])
def test_fleet_directed_cost_matches_exhaustive_small_instance(closed):
    matrix = [[0, 1, 9, 9], [9, 0, 1, 9], [1, 9, 0, 1], [1, 9, 9, 0]]
    result = solve_fleet(
        matrix, [2, 2], [0, 1, 1, 1], [None] * 4, return_to_depot=closed, time_limit_seconds=1
    )
    feasible = []
    for assignment in product(range(2), repeat=3):
        groups = [[i + 1 for i, v in enumerate(assignment) if v == vehicle] for vehicle in range(2)]
        if any(len(g) > 2 for g in groups):
            continue
        for orders in product(*(list(permutations(g)) for g in groups)):
            cost = 0
            for order in orders:
                path = [0, *order] + ([0] if closed and order else [])
                cost += sum(matrix[a][b] for a, b in zip(path, path[1:]))
            feasible.append(cost)
    assert sum(r["drive_seconds"] for r in result["routes"]) == min(feasible)
    assert sorted(i for r in result["routes"] for i in r["order"][1:] if i) == [1, 2, 3]


def test_fleet_windows_wait_service_and_idle_vehicle():
    result = solve_fleet(
        MATRIX, [None, None, None], [0, 0, 1], [None, (600, 600), None], 180, time_limit_seconds=1
    )
    assert sum(r["stop_count"] for r in result["routes"]) == 2
    assert any(r["order"] == [0] and r["drive_seconds"] == 0 for r in result["routes"])
    for route in result["routes"]:
        schedule = schedule_route(route["order"], MATRIX, [None, (600, 600), None], 180)
        assert schedule["feasible"]


def test_current_position_routes_end_at_original_depot():
    matrix = [[0, 10, 20, 30], [10, 0, 10, 20], [20, 10, 0, 10], [30, 20, 10, 0]]
    result = solve_fleet(
        matrix, [1, 1], [0, 1, 1, 0], [None] * 4, end_index=3, time_limit_seconds=1
    )
    assert all(r["order"][0] == 0 and r["order"][-1] == 3 for r in result["routes"])
    assert sorted(i for r in result["routes"] for i in r["order"][1:-1]) == [1, 2]


@pytest.mark.parametrize(
    "caps,demands", [([0, 0], [0, 1, 1]), ([1, 1], [0, 3, 0]), ([1, 1], [0, 2, 1])]
)
def test_proven_capacity_infeasibility(caps, demands):
    with pytest.raises(InfeasibleRoute, match="capacity"):
        solve_fleet(MATRIX, caps, demands, [None] * 3)


def test_proven_past_window_infeasibility():
    with pytest.raises(InfeasibleRoute, match="before departure"):
        solve_fleet(MATRIX, [None, None], [0, 1, 1], [None, (-100, -1), None])


def test_search_failure_is_unknown_not_proven_infeasible(monkeypatch):
    monkeypatch.setattr(pywrapcp.RoutingModel, "SolveWithParameters", lambda *args: None)
    monkeypatch.setattr(
        pywrapcp.RoutingModel,
        "status",
        lambda *args: routing_enums_pb2.RoutingSearchStatus.ROUTING_FAIL_TIMEOUT,
    )
    with pytest.raises(SolverTimeout, match="Feasibility is unknown"):
        solve_fleet(MATRIX, [None, None], [0, 1, 1], [None] * 3)
    monkeypatch.setattr(
        pywrapcp.RoutingModel,
        "status",
        lambda *args: routing_enums_pb2.RoutingSearchStatus.ROUTING_INFEASIBLE,
    )
    with pytest.raises(InfeasibleRoute, match="No feasible fleet route"):
        solve_fleet(MATRIX, [None, None], [0, 1, 1], [None] * 3)


def test_fleet_api_colors_exports_print_and_round_trip(client):
    p = payload()
    p["vehicles"] = [
        {"id": "red", "name": "Van <one>", "capacity": 1},
        {"id": "blue", "name": "Van two", "capacity": 1},
    ]
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 200
    data = response.json()
    routes = data["vehicle_routes"]
    assert data["vehicle_count"] == 2
    assert [r["color"] for r in routes] == COLORS[:2]
    assert not data["optimal"]
    assert data["drive_seconds"] == 1440
    assert sorted(id for r in routes for id in r["remaining_stop_ids"]) == ["a", "b"]
    assert all(r["legs"][-1]["is_return"] and r["exports"]["google_maps"] for r in routes)
    assert "Van &lt;one&gt;" in data["driver_sheet_html"]
    assert (
        "<svg" in data["driver_sheet_html"] and "Opens in Google Maps" in data["driver_sheet_html"]
    )
    assert "optimality unproven" in data["driver_sheet_html"]
    assert data["geometry"]["type"] == "FeatureCollection"
    assert data["total_seconds"] == max(r["total_seconds"] for r in routes)


def test_single_vehicle_capacity_and_defaults_preserve_exact_solver(client):
    original = client.post("/api/optimize", json=payload()).json()
    assert original["optimal"] and original["order"] == ["d", "a", "b", "d"]
    assert original["vehicle_count"] == 1 and original["vehicle_routes"][0]["load"] == 2
    p = payload()
    p["vehicles"] = [{"id": "v", "name": "Van", "capacity": 1}]
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 422 and "capacity" in response.json()["detail"]


@pytest.mark.parametrize(
    "vehicles",
    [
        [],
        [{"id": "v", "name": "V"}] * 2,
        [{"id": str(i), "name": "V"} for i in range(5)],
        [{"id": "v", "name": "V", "capacity": -1}],
        [{"id": "v", "name": "V", "capacity": 1.5}],
    ],
)
def test_vehicle_validation(client, vehicles):
    p = payload()
    p["vehicles"] = vehicles
    assert client.post("/api/optimize", json=p).status_code == 422


def test_fleet_api_unknown_is_503(client, monkeypatch):
    def unknown(*args, **kwargs):
        raise SolverTimeout("Feasibility is unknown")

    monkeypatch.setattr("app.main.solve_fleet", unknown)
    p = payload()
    p["vehicles"] = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 503 and "unknown" in response.json()["detail"]


def test_fleet_api_outage_has_no_route(client):
    app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    )
    p = payload()
    p["vehicles"] = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 502 and "vehicle_routes" not in response.json()


def test_zero_demand_zero_capacity_and_zero_driving():
    result = solve_fleet(
        [[0] * 3 for _ in range(3)], [0, 0], [0, 0, 0], [None] * 3, time_limit_seconds=1
    )
    assert sum(r["stop_count"] for r in result["routes"]) == 2
    assert all(r["load"] == 0 and r["drive_seconds"] == 0 for r in result["routes"])


def test_fleet_proof_label_only_for_optimal_status(monkeypatch):
    monkeypatch.setattr(
        pywrapcp.RoutingModel,
        "status",
        lambda *a: routing_enums_pb2.RoutingSearchStatus.ROUTING_OPTIMAL,
    )
    result = solve_fleet(MATRIX, [1, 1], [0, 1, 1], [None] * 3, time_limit_seconds=1)
    assert result["optimal"]


@pytest.mark.parametrize(
    "durations,caps,demands,windows",
    [
        ([[0, 1]], [1, 1], [0], [None]),
        ([[0, float("nan")], [1, 0]], [1, 1], [0, 1], [None, None]),
        (MATRIX, [-1, 1], [0, 1, 1], [None] * 3),
    ],
)
def test_bad_fleet_inputs_fail_explicitly(durations, caps, demands, windows):
    with pytest.raises(ValueError):
        solve_fleet(durations, caps, demands, windows)
