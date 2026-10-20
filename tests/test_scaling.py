"""The supported boundary must survive solving, files, continuations and exports."""

import httpx
import pytest
from test_api import payload

from app.files import import_csv
from app.main import app
from app.models import OptimizeRequest
from app.solver import solve_route


def plan(count=25):
    p = payload()
    p["stops"] = [
        dict(id=f"s{i}", name=f"Stop {i}", lat=41.88 + i / 1000, lng=-87.65) for i in range(count)
    ]
    return p


def matrix(n):
    return [[0 if i == j else 60 + ((j - i) % n) * 10 for j in range(n)] for i in range(n)]


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("continuation", [True, False])
def test_25_stop_solver_and_distinct_return(continuation, closed):
    end = 26 if continuation and closed else 0
    result = solve_route(matrix(27 if end else 26), closed, end_index=end)
    assert sorted(i for i in result["order"][1:] if i not in (0, end)) == list(range(1, 26))
    assert result["order"][0] == 0
    assert result["order"][-1] == end if closed else result["order"][-1] != 0
    assert result["solver_seconds"] < 12


def test_26_stops_rejected_by_solver_and_api_before_roads(client):
    with pytest.raises(ValueError, match="25 delivery"):
        solve_route(matrix(27))
    p = plan(26)
    assert client.post("/api/optimize", json=p).status_code == 422
    assert client.post("/api/plan/validate", json={"version": 1, "plan": p}).status_code == 422


def test_25_stop_csv_coordinate_and_address_boundaries():
    for header, row in [("name,lat,lng", "Stop,41,-87"), ("name,address", "Stop,Chicago Illinois")]:
        accepted = import_csv(header + "\n" + (row + "\n") * 25)
        assert not accepted["errors"] and len(accepted["entries"]) == 25
        rejected = import_csv(header + "\n" + (row + "\n") * 26)
        assert rejected["errors"] and not rejected["entries"]


def test_25_stop_plan_file_and_completed_ids_round_trip(client):
    p = plan()
    p.update(
        current_position=dict(id="c", name="Current", lat=41.9, lng=-87.6),
        completed_stop_ids=[s["id"] for s in p["stops"][:-1]],
    )
    response = client.post("/api/plan/validate", json={"version": 1, "plan": p})
    assert response.status_code == 200
    assert len(response.json()["plan"]["completed_stop_ids"]) == 24
    assert len(OptimizeRequest.model_validate(p).stops) == 25


@pytest.mark.parametrize("separate_fleet", [False, True])
def test_25_stop_api_exports_and_road_request_size(client, separate_fleet):
    calls = []

    def roads(request):
        kind = "table" if "/table/" in request.url.path else "route"
        calls.append(kind)
        n = len(request.url.path.rsplit("/", 1)[-1].split(";"))
        if kind == "table":
            assert n == (30 if separate_fleet else 26)
            return httpx.Response(
                200, json=dict(code="Ok", durations=matrix(n), distances=matrix(n))
            )
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-87.65, 41.88], [-87.6, 41.9]],
                        }
                    }
                ],
            },
        )

    app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(roads))
    p = plan()
    if separate_fleet:
        p["vehicles"] = [
            dict(
                id=f"v{i}",
                name=f"Van {i}",
                capacity=7,
                start_location=dict(id=f"start{i}", name=f"Start {i}", lat=41, lng=-87),
            )
            for i in range(4)
        ]
        for i, stop in enumerate(p["stops"]):
            stop["locked_vehicle_id"] = f"v{i % 4}"
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["remaining_stop_ids"]) == 25
    assert sum(r["stop_count"] for r in data["vehicle_routes"]) == 25
    assert sum(len(r["legs"]) for r in data["vehicle_routes"]) == (29 if separate_fleet else 26)
    assert all(route["exports"]["google_maps"] for route in data["vehicle_routes"])
    csv = "\n".join(route["exports"]["csv"] for route in data["vehicle_routes"])
    assert all(f"Stop {i}" in csv for i in range(25))
    if separate_fleet:
        owners = {
            id: r["vehicle_id"] for r in data["vehicle_routes"] for id in r["remaining_stop_ids"]
        }
        assert all(owners[s["id"]] == s["locked_vehicle_id"] for s in p["stops"])
    else:
        assert len(data["exports"]["google_maps"]) > 1
    assert calls == ["table"] + ["route"] * (4 if separate_fleet else 1)


def test_scale_benchmark_cli_reports_proof_and_unknown_honestly(monkeypatch, capsys):
    from app.solver import SolverTimeout
    from scripts import scale_benchmark

    assert scale_benchmark.measure(2)["visited"] == 2
    assert scale_benchmark.measure(2, fleet=True)["visited"] == 2
    with pytest.raises(ValueError, match="25"):
        scale_benchmark.measure(26)
    with pytest.raises(SystemExit):
        scale_benchmark.main(["--stops", "26"])

    def timeout(*args, **kwargs):
        raise SolverTimeout("Unknown")

    monkeypatch.setattr(scale_benchmark, "solve_route", timeout)
    assert scale_benchmark.measure(2)["status"] == "503: feasibility unknown"
    monkeypatch.setattr(
        scale_benchmark,
        "measure",
        lambda count, fleet: dict(
            stops=count,
            mode="Test",
            seconds=0.1,
            visited=count,
            status="Feasible; optimality unproven",
        ),
    )
    assert scale_benchmark.main(["--stops", "2"]) == 0
    assert "optimality unproven" in capsys.readouterr().out


def test_scale_benchmark_refuses_incomplete_assignment(monkeypatch):
    from scripts import scale_benchmark

    monkeypatch.setattr(
        scale_benchmark, "solve_route", lambda *args: {"order": [0, 1, 0], "optimal": False}
    )
    with pytest.raises(ValueError, match="omitted or repeated"):
        scale_benchmark.measure(2)
