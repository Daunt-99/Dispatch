"""Assignment locks are hard constraints, including files and continuation."""

import pytest
from pydantic import ValidationError
from test_api import payload

from app.advanced import solve_advanced
from app.files import import_csv
from app.fleet import solve_fleet
from app.models import OptimizeRequest
from app.solver import InfeasibleRoute

M = [[0, 1, 20, 20], [20, 0, 1, 20], [1, 20, 0, 1], [1, 20, 20, 0]]


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("advanced", [True, False])
def test_solver_respects_expensive_vehicle_lock_and_keeps_all_visits(advanced, closed):
    args = dict(return_to_depot=closed, time_limit_seconds=1, locked_vehicles={1: 0, 2: 1, 3: 0})
    if advanced:
        result = solve_advanced(
            M, [2, 2], [0, 1, 1, 1], [None] * 4, [0] * 4, [0, 0], 0, [1, 2, 3], **args
        )
    else:
        result = solve_fleet(M, [2, 2], [0, 1, 1, 1], [None] * 4, **args)
    owners = {i: r["vehicle_index"] for r in result["routes"] for i in r["order"][1:] if i}
    assert owners == {1: 0, 2: 1, 3: 0}
    assert all(r["load"] <= 2 for r in result["routes"])


@pytest.mark.parametrize("objective", ["earliest_finish", "balanced_workload"])
def test_locks_with_separate_starts_and_breaks(objective):
    result = solve_advanced(
        M,
        [None, None],
        [0, 0, 1, 1],
        [None] * 4,
        [0] * 4,
        [0, 1],
        0,
        [2, 3],
        breaks=[(0, 60, 10), None],
        objective=objective,
        time_limit_seconds=1,
        locked_vehicles={2: 0, 3: 1},
    )
    assert 2 in result["routes"][0]["order"] and 3 in result["routes"][1]["order"]
    assert result["routes"][0]["breaks"]


@pytest.mark.parametrize("advanced", [True, False])
def test_locked_capacity_conflict_is_proven_and_invalid_indices_rejected(advanced):
    def run(caps, locks):
        if advanced:
            return solve_advanced(
                M,
                caps,
                [0, 1, 1, 1],
                [None] * 4,
                [0] * 4,
                [0, 0],
                0,
                [1, 2, 3],
                locked_vehicles=locks,
            )
        return solve_fleet(M, caps, [0, 1, 1, 1], [None] * 4, locked_vehicles=locks)

    with pytest.raises(InfeasibleRoute, match="Locked delivery demand"):
        run([1, 10], {1: 0, 2: 0})
    for locks in [{0: 0}, {4: 0}, {1: 2}, {1: True}]:
        with pytest.raises(ValueError, match="locks"):
            run([10, 10], locks)


def test_lock_validation_unknown_vehicle_and_endpoints():
    p = payload()
    p["stops"][0]["locked_vehicle_id"] = "missing"
    with pytest.raises(ValidationError, match="unknown vehicle"):
        OptimizeRequest.model_validate(p)
    p["stops"][0]["locked_vehicle_id"] = "v1"
    p["depot"]["locked_vehicle_id"] = "v1"
    with pytest.raises(ValidationError, match="delivery stops only"):
        OptimizeRequest.model_validate(p)


def test_plan_csv_and_api_locks_survive_roundtrip(client):
    p = payload()
    p["vehicles"] = [dict(id="red", name="Red"), dict(id="blue", name="Blue")]
    p["stops"][0]["locked_vehicle_id"] = "red"
    p["stops"][1]["locked_vehicle_id"] = "blue"
    response = client.post("/api/plan/validate", json={"version": 1, "plan": p})
    assert response.status_code == 200
    assert response.json()["plan"]["stops"][0]["locked_vehicle_id"] == "red"
    data = client.post("/api/optimize?include_exports=false", json=p).json()
    assert data["vehicle_routes"][0]["remaining_stop_ids"] == ["a"]
    assert data["vehicle_routes"][1]["remaining_stop_ids"] == ["b"]
    imported = import_csv("name,lat,lng,locked_vehicle_id\nA,41,-87,red\nB,42,-88,blue")
    assert not imported["errors"] and imported["stops"][0]["locked_vehicle_id"] == "red"


def test_single_vehicle_lock_does_not_change_exact_solver(client):
    p = payload()
    p["stops"][0]["locked_vehicle_id"] = "v1"
    response = client.post("/api/optimize?include_exports=false", json=p)
    assert response.status_code == 200 and response.json()["optimal"]
    assert response.json()["order"] == ["d", "a", "b", "d"]


def test_completed_locked_stop_is_excluded_without_freeing_remaining_lock(client):
    p = payload()
    p["current_position"] = dict(id="c", name="Current", lat=41.88, lng=-87.65)
    p["vehicles"] = [
        dict(id="red", name="Red", capacity=0),
        dict(id="blue", name="Blue", capacity=1),
    ]
    p["stops"][0].update(locked_vehicle_id="red", demand=100)
    p["stops"][1]["locked_vehicle_id"] = "blue"
    p["completed_stop_ids"] = ["a"]
    data = client.post("/api/optimize?include_exports=false", json=p).json()
    assert data["vehicle_routes"][0]["stop_count"] == 0
    assert data["vehicle_routes"][1]["remaining_stop_ids"] == ["b"]
