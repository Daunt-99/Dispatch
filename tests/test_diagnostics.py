"""Explanations are proofs, not guessed causes, even with nonmetric directed roads."""

from copy import deepcopy

import pytest
from test_api import payload

from app.diagnostics import constraint_issues
from app.models import OptimizeRequest
from app.solver import InfeasibleRoute, SolverTimeout


def issues(p, matrix=None):
    model = OptimizeRequest.model_validate(p)
    remaining = [s for s in model.stops if s.id not in model.completed_stop_ids]
    points = [model.current_position or model.depot, *remaining]
    points.extend(v.start_location for v in model.vehicles if v.start_location)
    return constraint_issues(model, points, matrix)


def test_capacity_shortage_has_numbers_names_and_no_mutation(client):
    p = payload()
    p["vehicles"] = [dict(id="v1", name="Small van", capacity=1)]
    original = deepcopy(p)
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 422
    data = response.json()
    assert isinstance(data["detail"], str) and data["proven_infeasible"]
    issue = data["issues"][0]
    assert issue["code"] == "capacity_total" and "short by 1 units" in issue["message"]
    assert issue["vehicle_ids"] == ["v1"] and issue["suggestions"]
    assert "vehicle_routes" not in data and p == original


def test_locked_shortage_and_indivisible_unlocked_demand():
    p = payload()
    p["vehicles"] = [
        dict(id="v1", name="Red van", capacity=1),
        dict(id="v2", name="Blue van", capacity=10),
    ]
    p["stops"][0].update(locked_vehicle_id="v1", demand=3)
    result = issues(p)
    assert any(
        i["code"] == "capacity_locked"
        and "Red van" in i["message"]
        and "short by 2" in i["message"]
        for i in result
    )
    p["vehicles"][0]["capacity"] = 4
    p["vehicles"][1]["capacity"] = 2
    p["stops"][1]["demand"] = 3
    result = issues(p)
    assert not any(i["code"] == "capacity_total" for i in result)
    assert any(i["code"] == "capacity_stop" and i["stop_ids"] == ["b"] for i in result)


def test_departure_window_and_break_explanations_name_affected_constraints(client):
    p = payload()
    p["start_time"] = "12:55"
    p["stops"][0]["time_window"] = dict(opens="09:00", closes="10:00")
    p["vehicles"] = [
        dict(
            id="v1",
            name="Morning van",
            driver_break=dict(opens="12:00", closes="13:00", duration_minutes=10),
        )
    ]
    data = client.post("/api/optimize", json=p).json()
    assert {i["code"] for i in data["issues"]} == {"window_departure", "break_window"}
    assert any("Morning van" in i["message"] for i in data["issues"])
    assert any(i["stop_ids"] == ["a"] and "10:00" in i["message"] for i in data["issues"])


def test_road_time_bound_respects_direction_locks_and_separate_starts():
    p = payload()
    p["stops"][0]["time_window"] = dict(opens="09:00", closes="09:01")
    # A direct arc is deliberately much slower than a path via B. No false proof.
    m = [[0, 600, 10], [10, 0, 10], [10, 10, 0]]
    assert issues(p, m) == []
    p["vehicles"] = [
        dict(id="v1", name="Far"),
        dict(
            id="v2", name="Near", start_location=dict(id="near", name="Near start", lat=41, lng=-87)
        ),
    ]
    m = [[0, 600, 600, 600], [600, 0, 600, 600], [600, 600, 0, 600], [600, 10, 10, 0]]
    assert issues(p, m) == []
    p["stops"][0]["locked_vehicle_id"] = "v1"
    result = issues(p, m)
    assert result[0]["code"] == "window_travel" and result[0]["vehicle_ids"] == ["v1"]


def test_pair_conflict_uses_service_and_only_when_forced_to_same_vehicle():
    p = payload()
    for s in p["stops"]:
        s["time_window"] = dict(opens="09:00", closes="09:01")
        s["service_minutes"] = 2
    m = [[0, 10, 10], [10, 0, 10], [10, 10, 0]]
    result = issues(p, m)
    assert result[0]["code"] == "window_pair" and result[0]["stop_ids"] == ["a", "b"]
    p["vehicles"] = [dict(id="red", name="Red"), dict(id="blue", name="Blue")]
    assert issues(p, m) == []
    for s in p["stops"]:
        s["locked_vehicle_id"] = "blue"
    assert issues(p, m)[0]["vehicle_ids"] == ["blue"]
    p["stops"][0]["service_minutes"] = 0
    assert issues(p, m) == []


def test_completed_stops_and_zero_demands_are_not_false_conflicts():
    p = payload()
    p["current_position"] = dict(id="c", name="Current", lat=41, lng=-87)
    p["completed_stop_ids"] = ["a"]
    p["stops"][0].update(demand=100, time_window=dict(opens="00:00", closes="00:01"))
    p["stops"][1]["demand"] = 0
    p["vehicles"] = [dict(id="v1", name="Zero", capacity=0)]
    assert issues(p) == []


def test_inclusive_window_boundary_is_feasible():
    p = payload()
    p["stops"][0]["time_window"] = dict(opens="09:00", closes="09:01")
    m = [[0, 60, 600], [600, 0, 600], [600, 600, 0]]
    assert issues(p, m) == []
    m[0][1] = 60.001
    assert issues(p, m)[0]["code"] == "window_travel"


@pytest.mark.parametrize("fleet", [True, False])
def test_unknown_search_stays_503_without_proven_issues(client, monkeypatch, fleet):
    def timeout(*args, **kwargs):
        raise SolverTimeout("Feasibility is unknown; search limit reached.")

    p = payload()
    if fleet:
        p["vehicles"] = [dict(id="v1", name="A"), dict(id="v2", name="B")]
    monkeypatch.setattr("app.main.solve_fleet" if fleet else "app.main.solve_route", timeout)
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 503 and "unknown" in response.json()["detail"]
    assert "issues" not in response.json() and "proven_infeasible" not in response.json()


@pytest.mark.parametrize("fleet", [True, False])
def test_solver_proof_without_isolated_cause_does_not_invent_one(client, monkeypatch, fleet):
    def infeasible(*args, **kwargs):
        raise InfeasibleRoute("No feasible route meets these constraints.")

    p = payload()
    if fleet:
        p["vehicles"] = [dict(id="v1", name="A"), dict(id="v2", name="B")]
    monkeypatch.setattr("app.main.solve_fleet" if fleet else "app.main.solve_route", infeasible)
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 422
    issue = response.json()["issues"][0]
    assert issue["code"] == "combined_constraints" and not issue["stop_ids"]
    assert "no individual cause was isolated" in issue["message"]
