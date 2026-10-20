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


def test_25_stop_api_exports_and_road_request_size(client):
    calls = []

    def roads(request):
        kind = "table" if "/table/" in request.url.path else "route"
        calls.append(kind)
        n = len(request.url.path.rsplit("/", 1)[-1].split(";"))
        if kind == "table":
            assert n == 26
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
    response = client.post("/api/optimize", json=plan())
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["remaining_stop_ids"]) == 25
    assert len(data["legs"]) == 26
    assert data["vehicle_routes"][0]["stop_count"] == 25
    assert len(data["exports"]["google_maps"]) > 1
    assert all(f"Stop {i}" in data["exports"]["csv"] for i in range(25))
    assert calls == ["table", "route"]
