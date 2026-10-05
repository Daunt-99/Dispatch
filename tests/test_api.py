import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app, cache


def payload():
    return {
        "depot": {"id": "d", "name": "Depot", "lat": 41.88, "lng": -87.65},
        "stops": [
            {"id": "a", "name": "A", "lat": 41.9, "lng": -87.64},
            {"id": "b", "name": "B", "lat": 41.91, "lng": -87.63},
        ],
        "service_minutes": 3,
        "return_to_depot": True,
    }


def road_response(request):
    if "/table/" in request.url.path:
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "durations": [[0, 120, 600], [600, 0, 120], [120, 600, 0]],
                "distances": [[0, 1000, 2000], [2000, 0, 1000], [1000, 2000, 0]],
                "sources": [{"location": [-87.65, 41.88], "distance": 12}] * 3,
            },
        )
    return httpx.Response(
        200,
        json={
            "code": "Ok",
            "routes": [
                {
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[-87.65, 41.88], [-87.64, 41.9], [-87.63, 41.91]],
                    }
                }
            ],
        },
    )


@pytest.fixture
def client():
    cache.clear()
    with TestClient(app) as client:
        mock = httpx.AsyncClient(transport=httpx.MockTransport(road_response))
        app.state.client = mock
        try:
            yield client
        finally:
            client.portal.call(mock.aclose)
            if app.state.client is not mock:
                client.portal.call(app.state.client.aclose)


def test_round_trip_and_stop_time_accounting(client):
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 200
    data = response.json()
    assert data["order"] == ["d", "a", "b", "d"]
    assert data["drive_seconds"] == 360
    assert data["total_seconds"] == 720
    assert [leg["arrival_seconds"] for leg in data["legs"]] == [120, 420, 720]
    assert data["distance_meters"] == 3000
    assert data["optimal"]


def test_open_route_has_no_return_leg(client):
    p = payload()
    p["return_to_depot"] = False
    data = client.post("/api/optimize", json=p).json()
    assert data["order"] == ["d", "a", "b"]
    assert data["total_seconds"] == 600
    assert len(data["legs"]) == 2
    assert not any(leg["is_return"] for leg in data["legs"])


def test_bad_coordinates_and_duplicate_ids(client):
    p = payload()
    p["depot"]["lat"] = 100
    assert client.post("/api/optimize", json=p).status_code == 422
    p = payload()
    p["stops"][0]["id"] = "d"
    assert client.post("/api/optimize", json=p).status_code == 422
    p = payload()
    p["stops"] = p["stops"] * 6
    assert client.post("/api/optimize", json=p).status_code == 422


def test_disconnected_roads_are_not_replaced_with_straight_lines(client):
    def disconnected(request):
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "durations": [[0, None, 1], [1, 0, 1], [1, 1, 0]],
                "distances": [[0, None, 1], [1, 0, 1], [1, 1, 0]],
            },
        )

    app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(disconnected))
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 422
    assert "disconnected" in response.json()["detail"]


def test_upstream_outage_has_actionable_error(client):
    app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    )
    response = client.post("/api/optimize", json=payload())
    assert response.status_code == 502
    assert "unavailable" in response.json()["detail"]
