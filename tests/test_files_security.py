import pytest
from test_api import payload

from app.files import import_csv
from app.printing import qr_svg
from app.security import RateLimiter


def test_csv_bom_quotes_zero_demand_and_window():
    result = import_csv(
        '\ufeffname,lat,lng,demand,opens,closes\n"Store, A",41,-87,0,09:00,10:00\nB,42,-88,2,,\n'
    )
    assert not result["errors"]
    assert result["stops"][0]["name"] == "Store, A" and result["stops"][0]["demand"] == 0
    assert result["stops"][0]["time_window"] == {"opens": "09:00", "closes": "10:00"}
    assert result["stops"][1]["demand"] == 2


@pytest.mark.parametrize(
    "text,field",
    [
        ("name,lat,lng\nA,NaN,-87\nB,100,-87", "lat"),
        ("name,lat,lng,demand\nA,41,-87,1.5", "demand"),
        ("name,lat,lng,demand\nA,41,-87,-1", "demand"),
        ("name,lat,lng,opens,closes\nA,41,-87,10:00,09:00", "time_window"),
        ("name,lat,lng,opens,closes\nA,41,-87,10:00,", "time_window.closes"),
        ("name,lat,lng\nA,41,-87,extra", "columns"),
        ("name,lat,lng\nA,41", "columns"),
        ('name,lat,lng\n"unterminated,41,-87', "csv"),
        ("name,lat,lng\n,41,-87", "name"),
        ("name,lat,lng,name\nA,41,-87,A", "headers"),
        ("name,lat,lng,unknown\nA,41,-87,X", "headers"),
        ('"unterminated header', "headers"),
    ],
)
def test_csv_errors_are_row_specific_and_atomic(text, field):
    result = import_csv(text)
    assert result["stops"] == []
    assert any(e["field"] == field and e["row"] >= 1 for e in result["errors"])


def test_csv_duplicates_and_count():
    assert any(
        "Duplicate" in e["message"]
        for e in import_csv("id,name,lat,lng\nx,A,41,-87\nx,B,42,-88")["errors"]
    )
    assert import_csv("name,lat,lng")["errors"]
    assert import_csv("name,lat,lng\n" + "A,41,-87\n" * 11)["errors"]
    assert any(
        e["field"] == "rows" for e in import_csv("name,lat,lng\n" + "A,41,-87\n" * 101)["errors"]
    )


def test_csv_api_error_rows_and_valid_import(client):
    response = client.post("/api/import/csv", json={"csv": "name,lat,lng\nA,100,-87\nB,41,-88"})
    assert response.status_code == 422
    assert response.json()["detail"]["rows"][0]["row"] == 2
    good = client.post("/api/import/csv", json={"csv": "name,lat,lng\nA,41,-87\nB,42,-88"})
    assert good.status_code == 200 and len(good.json()["stops"]) == 2
    assert client.post("/api/import/csv", json={"csv": "x" * 100001}).status_code == 422


def test_whole_plan_file_round_trip_and_invalid_versions(client):
    p = payload()
    p.update(
        current_position={"id": "c", "name": "Current", "lat": 42, "lng": -88},
        completed_stop_ids=["a"],
        start_time="11:00",
        vehicles=[
            {"id": "v1", "name": "A", "capacity": 3},
            {"id": "v2", "name": "B", "capacity": 0},
        ],
    )
    p["stops"][1]["demand"] = 3
    p["stops"][1]["time_window"] = {"opens": "11:00", "closes": "12:00"}
    response = client.post("/api/plan/validate", json={"version": 1, "plan": p})
    assert response.status_code == 200
    file = response.json()
    assert file["plan"]["vehicles"] == p["vehicles"]
    assert file["plan"]["completed_stop_ids"] == ["a"]
    assert file["plan"]["stops"][1]["time_window"] == p["stops"][1]["time_window"]
    assert file["plan"]["stops"][1]["demand"] == 3
    assert client.post("/api/plan/validate", json=file).json() == file
    assert client.post("/api/plan/validate", json={**file, "version": 2}).status_code == 422
    assert client.post("/api/plan/validate", json={**file, "api_key": "secret"}).status_code == 422
    assert client.post("/api/plan/validate", json={"version": 1, "plan": {}}).status_code == 422
    assert (
        client.post(
            "/api/plan/validate", content="not json", headers={"Content-Type": "application/json"}
        ).status_code
        == 422
    )


def test_plan_single_delivery_continuation_and_strict_units(client):
    p = payload()
    p["stops"] = p["stops"][:1]
    p["current_position"] = {"id": "c", "name": "Current", "lat": 41.89, "lng": -87.63}
    p["service_minutes"] = 7
    assert client.post("/api/plan/validate", json={"version": 1, "plan": p}).status_code == 200
    for value in [-1, 1.5, True, 1_000_001]:
        p["stops"][0]["demand"] = value
        assert client.post("/api/plan/validate", json={"version": 1, "plan": p}).status_code == 422


def test_api_key_all_api_routes_and_health_exception(client, monkeypatch):
    monkeypatch.setenv("DISPATCH_API_KEY", "test-only-key")
    for path, body in [
        ("/api/optimize", payload()),
        ("/api/import/csv", {"csv": "name,lat,lng\nA,41,-87"}),
        ("/api/plan/validate", {"version": 1, "plan": payload()}),
    ]:
        assert client.post(path, json=body).status_code == 401
        assert client.post(path, json=body, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/places?q=Chicago").status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    assert (
        client.post(
            "/api/plan/validate",
            json={"version": 1, "plan": payload()},
            headers={"X-API-Key": "test-only-key"},
        ).status_code
        == 200
    )


def test_rate_limit_retry_after_recovery_and_bound():
    limiter = RateLimiter(max_clients=2)
    assert limiter.check(("a", "api"), 2, 0) == 0
    assert limiter.check(("a", "api"), 2, 1) == 0
    assert limiter.check(("a", "api"), 2, 2) == 58
    assert limiter.check(("a", "api"), 2, 60) == 0
    assert limiter.check(("b", "api"), 2, 60) == 0
    assert limiter.check(("c", "api"), 2, 60) == 0
    assert len(limiter.clients) == 2
    assert limiter.check(("a", "api"), 0, 60) == 0


def test_rate_limits_return_json_and_header_and_ignore_spoofed_ip(client, monkeypatch):
    monkeypatch.setenv("DISPATCH_RATE_LIMIT", "2")
    for i in range(2):
        assert (
            client.post("/api/plan/validate", json={"version": 1, "plan": payload()}).status_code
            == 200
        )
    response = client.post(
        "/api/plan/validate",
        json={"version": 1, "plan": payload()},
        headers={"X-Forwarded-For": "another-client"},
    )
    assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
    assert "Wait" in response.json()["detail"]
    assert client.get("/api/health").status_code == 200


def test_optimize_specific_limit_and_body_size(client, monkeypatch):
    monkeypatch.setenv("DISPATCH_OPTIMIZE_LIMIT", "1")
    assert client.post("/api/optimize", json=payload()).status_code == 200
    assert client.post("/api/optimize", json=payload()).status_code == 429
    assert client.post("/api/plan/validate", content="x" * 200001).status_code == 413


def test_print_qr_is_offline_svg_with_quiet_zone():
    svg = qr_svg(
        "https://www.google.com/maps/dir/?api=1&origin=41,-87&destination=42,-88&travelmode=driving"
    )
    assert "<svg" in svg and "<path" in svg and "viewBox" in svg
    assert "http://www.w3.org/2000/svg" in svg
    assert "<script" not in svg


def test_body_limit_without_length_and_invalid_configuration(client, monkeypatch):
    assert (
        client.post("/api/plan/validate", content=iter([b"x" * 100001, b"y" * 100001])).status_code
        == 413
    )
    for length in ["invalid", "-1"]:
        assert (
            client.post(
                "/api/plan/validate", content=b"{}", headers={"Content-Length": length}
            ).status_code
            == 400
        )
    monkeypatch.setenv("DISPATCH_RATE_LIMIT", "invalid")
    response = client.post("/api/plan/validate", json={"version": 1, "plan": payload()})
    assert response.status_code == 503 and "configuration" in response.json()["detail"]


def test_driver_qrs_encode_each_vehicle_section_and_escape_names(client, monkeypatch):
    from app import printing

    targets = []
    real = printing.segno.make

    def record(target, **options):
        targets.append(target)
        return real(target, **options)

    monkeypatch.setattr(printing.segno, "make", record)
    p = payload()
    p["stops"][0]["name"] = '<script>alert("x")</script>'
    p["vehicles"] = [{"id": "v1", "name": "Active"}, {"id": "v2", "name": "Idle", "capacity": 0}]
    result = client.post("/api/optimize", json=p).json()
    assert targets == [
        link["url"]
        for route in result["vehicle_routes"]
        for link in route["exports"]["google_maps"]
    ]
    assert result["driver_sheet_html"].count("<svg") == len(targets)
    assert "No deliveries assigned" in result["driver_sheet_html"]
    assert "<script" not in result["driver_sheet_html"]
    assert "&lt;script&gt;" in result["driver_sheet_html"]
