import httpx
import pytest
from fastapi.testclient import TestClient

from app.geocoding import search_cache
from app.main import app


def feature(osm_id, name, lng=-95.545, lat=29.736, kind="shop"):
    return {
        "geometry": {"type": "Point", "coordinates": [lng, lat]},
        "properties": {
            "osm_id": osm_id,
            "osm_type": "W",
            "name": name,
            "osm_key": kind,
            "housenumber": "9919",
            "street": "Westheimer Road",
            "city": "Houston",
            "state": "Texas",
            "postcode": "77042",
            "country": "United States",
        },
    }


@pytest.fixture
def search_client():
    search_cache.clear()
    with TestClient(app) as client:
        mocks = []

        def install(handler):
            mock = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            mocks.append(mock)
            app.state.client = mock

        yield client, install
        for mock in mocks:
            client.portal.call(mock.aclose)


def test_store_branches_have_addresses_and_coordinates_and_are_cached(search_client):
    client, install = search_client
    requests = []

    def upstream(request):
        requests.append(request)
        assert request.url.params["dedupe"] == "0"
        return httpx.Response(
            200,
            json={
                "features": [feature(1, "Kroger"), feature(2, "Kroger", lng=-96.745, lat=32.908)]
            },
        )

    install(upstream)
    data = client.get("/api/places", params={"q": "Kroger Texas"}).json()
    assert len(data["places"]) == 2
    assert data["places"][0]["lat"] == 29.736
    assert data["places"][0]["lng"] == -95.545
    assert "9919 Westheimer Road, Houston, Texas" in data["places"][0]["address"]
    assert client.get("/api/places", params={"q": "Kroger Texas"}).json() == data
    assert len(requests) == 2


def test_addresses_remain_searchable_and_bad_results_are_skipped(search_client):
    client, install = search_client

    def upstream(request):
        features = (
            []
            if "osm_tag" in request.url.params
            else [feature(3, "123 Main Street", kind="building"), feature(4, "Bad", lat=100), {}]
        )
        return httpx.Response(200, json={"features": features})

    install(upstream)
    response = client.get("/api/places", params={"q": "123 Main Street"})
    assert response.status_code == 200
    assert [p["name"] for p in response.json()["places"]] == ["123 Main Street"]


def test_search_errors_and_short_queries(search_client):
    client, install = search_client
    install(lambda request: httpx.Response(503))
    assert client.get("/api/places", params={"q": "Kroger Texas"}).status_code == 502
    assert client.get("/api/places", params={"q": "ab"}).status_code == 422
    assert client.get("/api/places", params={"q": "   "}).status_code == 422


def test_empty_results_are_not_invented(search_client):
    client, install = search_client
    install(lambda request: httpx.Response(200, json={"features": []}))
    assert client.get("/api/places", params={"q": "No such place"}).json()["places"] == []
