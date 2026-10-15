import csv
import io

import pytest
from test_api import payload

from app.files import import_csv
from app.solver import schedule_route, solve_route


def test_address_only_csv_requires_explicit_review_and_preserves_order(client):
    text = "customer,address,delivery_notes,service_minutes\nShop,123 Main St Chicago,Gate 1234,7\nCafe,456 State St Chicago,Call on arrival,0"
    result = client.post("/api/import/csv", json={"csv": text})
    assert result.status_code == 200
    data = result.json()
    assert not data["stops"] and len(data["unresolved"]) == 2
    assert [e["row"] for e in data["entries"]] == [2, 3]
    assert all("lat" not in e["stop"] and "lng" not in e["stop"] for e in data["entries"])
    assert data["entries"][0]["stop"]["delivery_notes"] == "Gate 1234"
    assert data["entries"][1]["stop"]["service_minutes"] == 0


@pytest.mark.parametrize(
    "text",
    [
        "name,address,lat,lng\nA,Chicago,41,",
        "name,address\nA,",
        "name,address\nA,xx",
        "name,address,service_minutes\nA,Chicago,1.5",
        "name,address,service_minutes\nA,Chicago,-1",
        "name,customer,address\nA,B,Chicago",
        "name,address,lat\nA,Chicago,41",
        "name,address,delivery_notes\nA,Chicago," + "x" * 1001,
    ],
)
def test_address_csv_invalid_rows_remain_atomic(text):
    data = import_csv(text)
    assert data["errors"] and not data["stops"] and not data.get("unresolved")


def test_mixed_coordinate_and_address_rows_do_not_invent_pins():
    result = import_csv("name,address,lat,lng\nA,Chicago,,\nB,,41,-87")
    assert not result["errors"] and len(result["stops"]) == 1
    assert result["entries"][0]["row"] == 2 and "lat" not in result["entries"][0]["stop"]
    assert result["entries"][1]["stop"]["lat"] == 41


def test_per_stop_service_changes_window_feasibility_and_exports(client):
    p = payload()
    p["stops"][0].update(service_minutes=7, delivery_notes="<gate & code>")
    p["stops"][1]["service_minutes"] = 0
    data = client.post("/api/optimize", json=p).json()
    assert data["total_seconds"] == data["drive_seconds"] + 420
    rows = list(csv.DictReader(io.StringIO(data["exports"]["csv"].lstrip("\ufeff"))))
    assert rows[1]["Service minutes"] == "7" and rows[2]["Service minutes"] == "0"
    assert rows[1]["Delivery notes"] == "<gate & code>"
    assert "&lt;gate &amp; code&gt;" in data["driver_sheet_html"]
    matrix = [[0, 1, 2], [1, 0, 1], [1, 1, 0]]
    solved = solve_route(matrix, windows=[None, None, (0, 3)], service_seconds=[0, 60, 0])
    assert solved["order"][1] == 2
    schedule = schedule_route(solved["order"], matrix, [None, None, (0, 3)], [0, 60, 0])
    assert schedule["feasible"] and schedule["legs"][1]["service_seconds"] == 60


def test_offline_shell_route_version_and_assets_are_public_but_never_cache_api(client, monkeypatch):
    monkeypatch.setenv("DISPATCH_API_KEY", "secret")
    worker = client.get("/sw.js")
    assert worker.status_code == 200 and worker.headers["service-worker-allowed"] == "/"
    assert worker.headers["cache-control"] == "no-cache"
    assert "__ASSET_VERSION__" not in worker.text
    assert "url.pathname.startsWith('/api/')" in worker.text
    assert "url.pathname==='/app'" in worker.text
    manifest = client.get("/static/manifest.webmanifest").json()
    assert manifest["start_url"] == "/app?driver=1"
    page = client.get("/app").text
    for name in ["driver-btn", "library-btn", "objective", "delivery-notes", "stop-service"]:
        assert f'id="{name}"' in page
    assert client.get("/api/optimize").status_code == 401
