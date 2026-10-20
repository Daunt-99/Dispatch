import csv
import io
from itertools import permutations
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree as ET

import httpx
import pytest
from test_api import payload, road_response

from app.exports import route_exports
from app.main import Location, app
from app.solver import InfeasibleRoute, SolverTimeout, schedule_route, solve_route
from scripts.benchmark import fetch_matrix, main, savings_table


def test_windows_match_exhaustive_feasible_search():
    matrix = [[0, 1, 4, 5], [4, 0, 1, 3], [1, 5, 0, 2], [3, 1, 4, 0]]
    windows = [None, (8, 14), (2, 7), (0, 20)]
    feasible = []
    for p in permutations(range(1, 4)):
        route = [0, *p, 0]
        if schedule_route(route, matrix, windows, 2)["feasible"]:
            feasible.append(sum(matrix[a][b] for a, b in zip(route, route[1:])))
    result = solve_route(matrix, windows=windows, service_seconds=2)
    assert result["optimal"]
    assert result["objective_seconds"] == min(feasible)
    assert schedule_route(result["order"], matrix, windows, 2)["feasible"]


def test_infeasible_baseline_is_never_used_as_fallback():
    matrix = [[0, 1, 5], [5, 0, 1], [1, 1, 0]]
    windows = [None, None, (0, 5)]
    result = solve_route(matrix, windows=windows, service_seconds=10)
    assert result["order"] == [0, 2, 1, 0]
    assert not result["baseline_feasible"]
    assert result["objective_seconds"] == 11  # baseline is cheaper but infeasible


def test_waiting_and_service_finish_after_window_close():
    matrix = [[0, 120, 600], [600, 0, 120], [120, 600, 0]]
    windows = [None, (600, 600), None]
    result = solve_route(matrix, windows=windows, service_seconds=180)
    schedule = schedule_route(result["order"], matrix, windows, 180)
    first = schedule["legs"][0]
    assert first["arrival_seconds"] == 120
    assert first["service_start_seconds"] == 600
    assert first["waiting_seconds"] == 480
    assert first["departure_seconds"] == 780
    assert schedule["total_seconds"] == 1200


def test_proven_infeasible_and_unknown_are_distinct(monkeypatch):
    from ortools.sat.python import cp_model

    matrix = [[0, 100, 100], [100, 0, 100], [100, 100, 0]]
    with pytest.raises(InfeasibleRoute, match="No feasible route"):
        solve_route(matrix, windows=[None, (0, 1), None])
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda *args: cp_model.UNKNOWN)
    with pytest.raises(SolverTimeout, match="Feasibility is unknown"):
        solve_route(matrix)


def test_feasible_solver_outcome_is_not_labeled_optimal(monkeypatch):
    from ortools.sat.python import cp_model

    original = cp_model.CpSolver.solve

    def feasible(self, *args, **kwargs):
        original(self, *args, **kwargs)
        return cp_model.FEASIBLE

    monkeypatch.setattr(cp_model.CpSolver, "solve", feasible)
    assert not solve_route([[0, 1, 5], [5, 0, 1], [1, 5, 0]])["optimal"]


def test_window_api_waiting_and_exports(client):
    p = payload()
    p["stops"][0]["time_window"] = {"opens": "09:10", "closes": "09:10"}
    data = client.post("/api/optimize", json=p).json()
    assert data["total_seconds"] == 1200
    assert data["waiting_seconds"] == 480
    assert data["legs"][0]["service_start_seconds"] == 600
    assert data["baseline_feasible"]
    assert data["matrix"]["ids"] == ["d", "a", "b"]
    rows = list(csv.reader(io.StringIO(data["exports"]["csv"].lstrip("\ufeff"))))
    assert rows[1][4] == "09:00"
    assert rows[2][4:7] == ["09:02", "09:10", "8.0"]
    assert rows[2][-2:] == ["09:10", "09:10"]


@pytest.mark.parametrize(
    "window",
    [
        {"opens": "10:00", "closes": "09:00"},
        {"opens": "25:00", "closes": "26:00"},
        {"opens": "9:00", "closes": "10:00"},
    ],
)
def test_window_validation(client, window):
    p = payload()
    p["stops"][0]["time_window"] = window
    assert client.post("/api/optimize", json=p).status_code == 422


def test_infeasible_api_is_explicit(client):
    p = payload()
    p["stops"][0]["time_window"] = {"opens": "08:00", "closes": "08:30"}
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 422
    assert "No feasible plan" in response.json()["detail"]
    assert response.json()["issues"][0]["code"] == "window_departure"
    assert "geometry" not in response.json()


def test_infeasible_baseline_api_does_not_claim_savings(client):
    p = payload()
    p["stops"][1]["time_window"] = {"opens": "09:00", "closes": "09:10"}
    p["service_minutes"] = 10
    data = client.post("/api/optimize", json=p).json()
    assert data["order"] == ["d", "b", "a", "d"]
    assert not data["baseline_feasible"]
    assert data["saved_seconds"] is None and data["saved_percent"] is None


def test_timeout_api_is_not_reported_as_infeasible(client, monkeypatch):
    def timeout(*args):
        raise SolverTimeout("Feasibility is unknown")

    monkeypatch.setattr("app.main.solve_route", timeout)
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 503
    assert "unknown" in response.json()["detail"]


@pytest.mark.parametrize("closed", [True, False])
def test_current_position_excludes_completed_and_preserves_original_depot(client, closed):
    seen = []

    def roads(request):
        seen.append(str(request.url))
        if "/table/" in request.url.path:
            n = len(request.url.path.split("/driving/")[1].split(";"))
            matrix = [[0 if i == j else (i + 1) * 60 + j * 10 for j in range(n)] for i in range(n)]
            return httpx.Response(
                200, json={"code": "Ok", "durations": matrix, "distances": matrix}
            )
        return road_response(request)

    app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(roads))
    p = payload()
    p["current_position"] = {"id": "c", "name": "Current", "lat": 41.92, "lng": -87.62}
    p["completed_stop_ids"] = ["a"]
    p["return_to_depot"] = closed
    response = client.post("/api/optimize", json=p)
    assert response.status_code == 200
    data = response.json()
    assert data["order"] == (["c", "b", "d"] if closed else ["c", "b"])
    assert data["remaining_stop_ids"] == ["b"]
    assert data["matrix"]["ids"] == (["c", "b", "d"] if closed else ["c", "b"])
    assert "-87.640000,41.900000" not in seen[0]  # completed A never sent to OSRM
    assert data["legs"][-1]["is_return"] == closed
    assert data["total_seconds"] == data["drive_seconds"] + 180
    assert data["current_position_mode"]


@pytest.mark.parametrize(
    "change",
    [
        {"completed_stop_ids": ["a"]},
        {
            "completed_stop_ids": ["missing"],
            "current_position": {"id": "c", "name": "C", "lat": 41, "lng": -87},
        },
        {
            "completed_stop_ids": ["a", "b"],
            "current_position": {"id": "c", "name": "C", "lat": 41, "lng": -87},
        },
        {"current_position": {"id": "d", "name": "C", "lat": 41, "lng": -87}},
    ],
)
def test_invalid_current_position_requests(client, change):
    p = payload()
    p.update(change)
    assert client.post("/api/optimize", json=p).status_code == 422


def test_exports_preserve_order_and_road_geometry_and_escape_content():
    points = [
        Location(
            id=str(i),
            name=(" =SUM(A1)" if i == 1 else f"A & <{i}>"),
            lat=40 + i / 100,
            lng=-80 - i / 100,
        )
        for i in range(11)
    ]
    order = ["0", *map(str, range(10, 0, -1)), "0"]
    result = {
        "order": order,
        "geometry": {"coordinates": [[-80, 40], [-80.123, 40.456]]},
        "legs": [
            {
                "to_id": b,
                "arrival_seconds": i * 60,
                "service_start_seconds": i * 60,
                "waiting_seconds": 0,
                "duration_seconds": 60,
                "distance_meters": 123,
                "is_return": b == "0",
            }
            for i, b in enumerate(order[1:], 1)
        ],
    }
    exports = route_exports(points, result, "23:55", 3)
    flattened = []
    for i, link in enumerate(exports["google_maps"]):
        params = parse_qs(urlparse(link["url"]).query)
        section = [
            params["origin"][0],
            *params.get("waypoints", [""])[0].split("|"),
            params["destination"][0],
        ]
        section = [p for p in section if p]
        assert len(section) <= 5 and len(link["url"]) < 2048
        flattened.extend(section if i == 0 else section[1:])
    assert flattened == [f"{points[int(i)].lat:.6f},{points[int(i)].lng:.6f}" for i in order]
    assert len(exports["apple_maps"]) == 11 == len(exports["google_maps_legs"])
    for a, b, link in zip(order, order[1:], exports["apple_maps"]):
        params = parse_qs(urlparse(link["url"]).query)
        assert params["saddr"] == [f"{points[int(a)].lat:.6f},{points[int(a)].lng:.6f}"]
        assert params["daddr"] == [f"{points[int(b)].lat:.6f},{points[int(b)].lng:.6f}"]
    root = ET.fromstring(exports["gpx"])
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    assert root.attrib["version"] == "1.1"
    assert [p.find("g:name", ns).text for p in root.findall("g:rte/g:rtept", ns)] == [
        points[int(i)].name for i in order
    ]
    assert [
        (float(p.attrib["lon"]), float(p.attrib["lat"]))
        for p in root.findall("g:trk/g:trkseg/g:trkpt", ns)
    ] == [(-80, 40), (-80.123, 40.456)]
    rows = list(csv.reader(io.StringIO(exports["csv"].lstrip("\ufeff"))))
    assert rows[-1][4] == "00:06 (+1d)"
    assert rows[-2][1].startswith("'")


def test_benchmark_table_and_explicit_network_failure(monkeypatch, capsys):
    matrix = [[0, 120, 600], [600, 0, 120], [120, 600, 0]]
    table = savings_table(matrix)
    assert "Chicago round trip" in table and "Chicago open route" in table
    assert "Proven optimal" in table and "| Chicago round trip | 6.0 | 6.0 | 0.0% | 12.0 |" in table

    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", fail)
    assert main([]) == 1
    assert "No estimated or straight-line fallback" in capsys.readouterr().err


def test_benchmark_rejects_incomplete_road_data(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: httpx.Response(
            200,
            json={"code": "Ok", "durations": [[0]]},
            request=httpx.Request("GET", "https://example.com"),
        ),
    )
    with pytest.raises(ValueError, match="incomplete"):
        fetch_matrix("https://example.com")


@pytest.mark.parametrize(
    "bad",
    [
        {"durations": [[0]], "distances": [[0]]},
        {
            "durations": [[0, 1, 2], [1, 0, 2], [1, 2, 0]],
            "distances": [[0, -1, 2], [1, 0, 2], [1, 2, 0]],
        },
        {
            "durations": [[0, "unknown", 2], [1, 0, 2], [1, 2, 0]],
            "distances": [[0, 1, 2], [1, 0, 2], [1, 2, 0]],
        },
        {"durations": [0, 1, 2], "distances": [0, 1, 2]},
    ],
)
def test_malformed_road_matrix_has_explicit_error(client, bad):
    app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"code": "Ok", **bad})
        )
    )
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 502
    assert "road" in response.json()["detail"]
    assert "geometry" not in response.json()


def test_missing_geometry_has_explicit_error(client):
    def malformed(request):
        return (
            road_response(request)
            if "/table/" in request.url.path
            else httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [{"geometry": {"type": "LineString", "coordinates": [[1, 2]]}}],
                },
            )
        )

    app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(malformed))
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 502
    assert "incomplete road geometry" in response.json()["detail"]


def test_benchmark_infeasible_baseline_is_labeled():
    matrix = [[0, 120, 120, 120], [120, 0, 6000, 120], [120, 120, 0, 120], [120, 120, 120, 0]]
    assert "N/A (entered order infeasible)" in savings_table(matrix)


def test_google_section_endpoint_labels_and_cue(client):
    data = client.post("/api/optimize", json=payload()).json()
    section = data["exports"]["google_maps"][0]
    assert section["label"] == "Depot → Depot (2 stops)"
    assert section["cue"] == "Opens in Google Maps"
    assert not section["label"].startswith("Stops 0")
