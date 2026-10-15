import httpx
import pytest
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from test_api import payload, road_response

from app.advanced import fixed_schedule, solve_advanced
from app.main import app
from app.solver import InfeasibleRoute, SolverTimeout


def solve(objective="total_driving", breaks=None, closed=True):
    m = [[0, 10, 20, 30], [10, 0, 10, 20], [20, 10, 0, 10], [30, 20, 10, 0]]
    return solve_advanced(
        m,
        [2, 2],
        [0, 1, 1, 0],
        [None] * 4,
        [0, 60, 180, 0],
        [0, 3],
        0,
        [1, 2],
        closed,
        breaks,
        objective,
        time_limit_seconds=1,
    )


@pytest.mark.parametrize("objective", ["total_driving", "earliest_finish", "balanced_workload"])
@pytest.mark.parametrize("closed", [True, False])
def test_objectives_separate_starts_and_mandatory_break(objective, closed):
    data = solve(objective, [(0, 600, 120), None], closed)
    routes = data["routes"]
    assert routes[0]["order"][0] == 0 and routes[1]["order"][0] == 3
    assert sorted(i for r in routes for i in r["order"][1:] if i in (1, 2)) == [1, 2]
    assert not data["optimal"]
    assert routes[0]["breaks"][0]["duration_seconds"] == 120
    for route in routes:
        assert route["schedule"]["total_seconds"] >= sum(
            leg["service_seconds"] for leg in route["schedule"]["legs"]
        )
        for rest in route["breaks"]:
            assert (
                0
                <= rest["start_seconds"]
                < rest["end_seconds"]
                <= route["schedule"]["total_seconds"]
            )
            assert all(
                not (
                    leg["service_start_seconds"] < rest["end_seconds"]
                    and rest["start_seconds"] < leg["departure_seconds"]
                )
                for leg in route["schedule"]["legs"]
            )
        if route["stop_count"] and closed:
            assert route["order"][-1] == 0


def test_balance_and_finish_choose_less_uneven_work_than_total_driving():
    drive = solve()
    balanced = solve("balanced_workload")
    finish = solve("earliest_finish")
    span = lambda data: max(
        r["drive_seconds"] + sum(leg["service_seconds"] for leg in r["schedule"]["legs"])
        for r in data["routes"]
    )
    assert span(balanced) <= span(drive)
    assert max(r["schedule"]["total_seconds"] for r in finish["routes"]) <= max(
        r["schedule"]["total_seconds"] for r in drive["routes"]
    )


def test_break_and_capacity_lower_bounds_are_proven_errors():
    with pytest.raises(InfeasibleRoute, match="break"):
        solve(breaks=[(-500, -100, 120), None])
    with pytest.raises(InfeasibleRoute, match="capacity"):
        solve_advanced([[0, 1], [1, 0]], [0], [0, 1], [None] * 2, [0, 0], [0], 0, [1])


def test_fixed_break_baseline_never_overlaps_service():
    schedule = fixed_schedule(
        [0, 1, 2, 0],
        [[0, 10, 10], [10, 0, 10], [10, 10, 0]],
        [None, (0, 500), None],
        [0, 60, 0],
        0,
        [{"start_seconds": 20, "end_seconds": 50}],
    )
    assert schedule["legs"][0]["service_start_seconds"] == 50
    assert schedule["feasible"]


def test_advanced_timeout_and_proof_only_status(monkeypatch):
    monkeypatch.setattr(pywrapcp.RoutingModel, "SolveWithParameters", lambda *a: None)
    monkeypatch.setattr(
        pywrapcp.RoutingModel,
        "status",
        lambda *a: routing_enums_pb2.RoutingSearchStatus.ROUTING_FAIL_TIMEOUT,
    )
    with pytest.raises(SolverTimeout, match="unknown"):
        solve()
    monkeypatch.setattr(
        pywrapcp.RoutingModel,
        "status",
        lambda *a: routing_enums_pb2.RoutingSearchStatus.ROUTING_INFEASIBLE,
    )
    with pytest.raises(InfeasibleRoute):
        solve()


def advanced_provider(request):
    if "/table/" not in request.url.path:
        return road_response(request)
    coords = request.url.path.split("/driving/")[1].split(";")
    n = len(coords)
    return httpx.Response(
        200,
        json={
            "code": "Ok",
            "durations": [
                [0 if i == j else abs(i - j) * 20 + 10 for j in range(n)] for i in range(n)
            ],
            "distances": [[abs(i - j) * 100 for j in range(n)] for i in range(n)],
        },
    )


def test_advanced_api_exports_lazy_provenance_and_remaining_stops(client):
    app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(advanced_provider))
    p = payload()
    p["objective"] = "earliest_finish"
    p["vehicles"] = [
        {
            "id": "v1",
            "name": "Van",
            "capacity": 2,
            "start_location": {
                "id": "v1-start",
                "name": "Driver position",
                "lat": 41.9,
                "lng": -87.6,
            },
            "driver_break": {"opens": "09:00", "closes": "09:30", "duration_minutes": 5},
        }
    ]
    response = client.post("/api/optimize?include_exports=false", json=p)
    assert response.status_code == 200, response.text
    data = response.json()
    route = data["vehicle_routes"][0]
    assert data["order"][0] == "v1-start" and data["remaining_stop_ids"] == ["a", "b"]
    assert route["breaks"][0]["duration_seconds"] == 300
    assert (
        data["objective"] == "earliest_finish"
        and "driving verified" not in data["optimality_label"]
    )
    token = data["artifact_id"]
    export = client.get(f"/api/results/{token}/exports").json()
    assert "Driver position" in export["vehicles"][0]["exports"]["google_maps"][0]["label"]
    assert (
        "Driver position"
        in client.get(f"/api/results/{token}/driver-sheet").json()["driver_sheet_html"]
    )
    p["completed_stop_ids"] = ["a"]
    assert client.post("/api/optimize", json=p).json()["remaining_stop_ids"] == ["b"]


@pytest.mark.parametrize(
    "patch",
    [
        {"objective": "cheapest_magic"},
        {
            "vehicles": [
                {
                    "id": "v1",
                    "name": "V",
                    "driver_break": {"opens": "10:00", "closes": "10:10", "duration_minutes": 20},
                }
            ]
        },
        {
            "vehicles": [
                {
                    "id": "v1",
                    "name": "V",
                    "start_location": {"id": "a", "name": "Conflict", "lat": 41, "lng": -87},
                }
            ]
        },
    ],
)
def test_advanced_model_validation(client, patch):
    assert client.post("/api/optimize", json={**payload(), **patch}).status_code == 422
