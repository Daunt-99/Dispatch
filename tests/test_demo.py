import asyncio
import copy
import json
import time

import httpx
import pytest
from fastapi import HTTPException
from test_api import payload, road_response

from app import demo, main
from app.artifacts import artifacts, finish_result
from app.models import OptimizeRequest
from scripts.performance import measure


@pytest.mark.parametrize(
    "path,title", [("/", "Up to 25 stops."), ("/app", "Plan your deliveries"), ("/about", "CP-SAT")]
)
def test_pages_and_asset_references(client, path, title):
    response = client.get(path)
    assert response.status_code == 200 and title in response.text
    assert response.headers["cache-control"] == "no-cache"
    assert "__SAMPLE_DATA__" not in response.text
    if path == "/app":
        assert '"cached_sample": true' in response.text
        assert '<dialog id="export-dialog"' not in response.text
        assert "/static/built/app." in response.text
        assert "/static/built/tools." in response.text


@pytest.mark.parametrize("path", ["/app/", "/planner", "/planner/", "/index.html"])
def test_legacy_planner_redirect(client, path):
    response = client.get(path, follow_redirects=False)
    assert response.status_code == 308 and response.headers["location"] == "/app"


def test_legacy_static_link_and_missing_routes(client):
    assert client.get("/static/index.html", follow_redirects=False).headers["location"] == "/app"
    assert client.get("/does-not-exist").status_code == 404
    assert client.get("/app/nope").status_code == 404


def test_dynamic_benchmark_and_honest_missing_data(client, tmp_path, monkeypatch):
    source = tmp_path / "benchmark.md"
    monkeypatch.setattr(demo, "BENCHMARK", source)
    source.write_text("| Chicago round trip | 100 | 75 | 25% | 105 | Proven optimal |\n")
    assert ">25%</strong>" in client.get("/").text
    for text in ["", "| Chicago round trip | 0 | 2 | 101% |"]:
        source.write_text(text)
        assert "Unavailable" in client.get("/").text
    source.unlink()
    assert "No savings estimate is invented" in client.get("/").text


def test_landing_walkthrough_assets_and_recorded_provenance(client):
    page = client.get("/").text
    assert "Watch a delivery plan become a route." in page
    assert "edited timing, recorded road estimates, no live traffic" in page
    assert 'aria-label="Dispatch walkthrough:' in page
    assert "controls autoplay muted loop playsinline" in page
    assert "prefers-reduced-motion: reduce" in page and "video.pause()" in page
    video = client.get("/static/demo-route.mp4?v=walkthrough-2")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert video.content[4:8] == b"ftyp"
    assert client.get("/static/demo-walkthrough-poster.jpg").content[:2] == b"\xff\xd8"
    captions = client.get("/static/demo-route.vtt")
    assert captions.status_code == 200 and captions.text.startswith("WEBVTT")
    assert 'kind="captions"' in page and 'srclang="en"' in page
    for chapter in ["Plan:", "Optimize:", "Compare:", "Go:"]:
        assert chapter in captions.text
    assert "not guaranteed savings or live traffic" in captions.text
    assert "Navigation apps recalculate" in captions.text


def test_cached_sample_available_during_provider_outage_and_isolated(client):
    app_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    main.app.state.client = app_client
    sample = client.get("/api/demo").json()
    assert sample["result"]["cached_sample"] and sample["result"]["optimal"]
    assert len(sample["plan"]["stops"]) == 10
    assert sample["result"]["saved_percent"] == 49.9
    assert len(sample["result"]["geometry"]["coordinates"]) > 100
    sample["result"]["order"].clear()
    assert client.get("/api/demo").json()["result"]["order"]
    # The optimize endpoint must fail, including for the identical demo plan.
    response = client.post("/api/optimize?include_exports=false", json=sample["plan"])
    assert response.status_code == 502 and "cached_sample" not in response.json()
    assert client.get("/api/demo/exports").json()["cached_sample"]
    sheet = client.get("/api/demo/driver-sheet").json()
    assert "not a live result" in sheet["driver_sheet_html"] and sheet["cached_sample"]


def test_lean_results_and_lazy_exports_keep_legacy_contract(client):
    lean = client.post("/api/optimize?include_exports=false", json=payload()).json()
    assert "exports" not in lean and "driver_sheet_html" not in lean
    assert "exports" not in lean["vehicle_routes"][0]
    root = "/api/results/" + lean["artifact_id"]
    main.cache.clear()
    # Exports use server snapshots, not road calls or newly submitted points.
    main.app.state.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(503))
    )
    export = client.get(root + "/exports").json()
    assert not export["cached_sample"] and "<gpx" in export["vehicles"][0]["exports"]["gpx"]
    sheet = client.get(root + "/driver-sheet").json()
    assert "<svg" in sheet["driver_sheet_html"]
    assert client.get(root + "/exports").json() == export
    main.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(road_response))
    full = client.post("/api/optimize", json=payload()).json()
    assert "driver_sheet_html" in full and "exports" in full
    assert full["exports"] == full["vehicle_routes"][0]["exports"]


def test_artifact_expiration_invalid_tokens_and_bounds(client, monkeypatch):
    token = client.post("/api/optimize?include_exports=false", json=payload()).json()["artifact_id"]
    captured, snapshot = artifacts[token]
    monkeypatch.setattr("app.artifacts.time.monotonic", lambda: captured + 601)
    assert client.get(f"/api/results/{token}/exports").status_code == 404
    assert token not in artifacts
    for invalid in ["unknown", "!", "x" * 33]:
        assert client.get(f"/api/results/{invalid}/driver-sheet").status_code == 404
    artifacts.clear()
    result = demo.demo_data()["result"]
    plan = OptimizeRequest.model_validate(demo.demo_data()["plan"])
    for _ in range(66):
        finish_result([], copy.deepcopy(result), plan, False)
    assert len(artifacts) == 64
    artifacts.clear()


def test_api_key_protects_lazy_exports_but_not_health(client, monkeypatch):
    monkeypatch.setenv("DISPATCH_API_KEY", "test-secret")
    assert client.get("/api/demo/exports").status_code == 401
    assert client.get("/api/demo/exports", headers={"X-API-Key": "test-secret"}).status_code == 200
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/app").status_code == 200


def test_immutable_assets_gzip_and_unknown_assets(client):
    manifest = json.loads((demo.STATIC / "built/manifest.json").read_text())
    response = client.get("/static/built/" + manifest["app.js"])
    assert response.status_code == 200 and "immutable" in response.headers["cache-control"]
    assert response.headers["content-encoding"] == "gzip"
    assert len(response.content) < (demo.STATIC / "app.js").stat().st_size
    assert "31536000" in client.get("/static/vendor/leaflet.js").headers["cache-control"]
    assert "immutable" not in client.get("/static/built/missing.js").headers["cache-control"]
    assert client.get("/api/demo").headers["cache-control"] == "no-store"


def test_provider_throttling_and_malformed_payload_do_not_cache(client):
    for body, status in [({}, 429), ([], 200), ({"code": "InvalidQuery"}, 200)]:
        main.cache.clear()
        main.app.state.client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(status, json=body))
        )
        response = client.post("/api/optimize", json=payload())
        assert response.status_code == 502
        assert not main.cache
        if status == 429:
            assert "throttling" in response.json()["detail"]


def test_osrm_singleflight_cancellation_failure_expiration_provider_keys(client, monkeypatch):
    async def exercise():
        calls = []

        async def roads(req):
            calls.append(req.url)
            await asyncio.sleep(0.015)
            return road_response(req)

        mock = httpx.AsyncClient(transport=httpx.MockTransport(roads))
        old = main.app.state.client
        main.app.state.client = mock
        try:
            first = asyncio.create_task(main.osrm("table", "test", annotations="duration,distance"))
            second = asyncio.create_task(
                main.osrm("table", "test", annotations="duration,distance")
            )
            await asyncio.sleep(0.002)
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            await second
            assert len(calls) == 1 and not main.pending
            await main.osrm("table", "test", annotations="duration,distance")
            assert len(calls) == 1
            key = next(iter(main.cache))
            stamp, data = main.cache[key]
            main.cache[key] = (stamp - 121, data)
            await main.osrm("table", "test", annotations="duration,distance")
            assert len(calls) == 2
            monkeypatch.setattr(main, "OSRM_URL", "https://other.invalid")
            await main.osrm("table", "test", annotations="duration,distance")
            assert len(calls) == 3
            for i in range(66):
                await main.osrm("table", str(i))
            assert len(main.cache) == 64
        finally:
            await mock.aclose()
            main.app.state.client = old

    client.portal.call(exercise)


def test_fleet_route_requests_overlap_and_lazy_export(client, monkeypatch):
    from app.fleet import COLORS

    active, peak = 0, 0

    async def roads(req):
        nonlocal active, peak
        if "/route/" in req.url.path:
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.015)
            active -= 1
        return road_response(req)

    main.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(roads))
    p = payload()
    p["vehicles"] = [
        {"id": "v1", "name": "One", "capacity": 1},
        {"id": "v2", "name": "Two", "capacity": 1},
    ]
    data = client.post("/api/optimize?include_exports=false", json=p).json()
    assert peak == 2 and [r["color"] for r in data["vehicle_routes"]] == COLORS[:2]
    assert "driver_sheet_html" not in data
    exported = client.get("/api/results/" + data["artifact_id"] + "/exports").json()
    assert len(exported["vehicles"]) == 2


def test_lightweight_latency_benchmark_uses_mocked_roads():
    data = measure(iterations=2, road_delay=0, lean=True)
    assert data["provider_calls"] == {"table": 3, "route": 3}
    assert data["warm_median_ms"] < 1500
    assert data["response_bytes"] < 50000


def test_recorded_objective_matches_directed_matrix_and_has_proof():
    sample = demo.demo_data()
    result = sample["result"]
    matrix = result["matrix"]
    indices = {id: i for i, id in enumerate(matrix["ids"])}
    cost = sum(
        matrix["durations"][indices[a]][indices[b]]
        for a, b in zip(result["order"], result["order"][1:])
    )
    assert cost == pytest.approx(result["objective_seconds"])
    assert result["objective_seconds"] == result["lower_bound_seconds"]
    assert result["cached_sample"] and result["captured_at"]
    assert (demo.STATIC / "demo-route.mp4").read_bytes()[4:8] == b"ftyp"
    assert (demo.STATIC / "demo-poster.png").is_file()


def test_performance_cli_profile_output_and_invalid_iterations(tmp_path, monkeypatch, capsys):
    from scripts import performance

    output = tmp_path / "measured.json"
    profile = tmp_path / "optimize.prof"
    monkeypatch.setattr(
        "sys.argv",
        [
            "performance",
            "--iterations",
            "1",
            "--lean",
            "--output",
            str(output),
            "--profile",
            str(profile),
        ],
    )
    performance.main()
    assert json.loads(output.read_text())["lean"]
    assert profile.stat().st_size > 0 and "warm_median_ms" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["performance", "--iterations", "0"])
    with pytest.raises(SystemExit):
        performance.main()


@pytest.mark.parametrize("routes", [[None], [{"geometry": None}], {}, "invalid"])
def test_malformed_road_geometry_is_explicit(routes):
    with pytest.raises(HTTPException) as error:
        main.checked_geometry({"routes": routes})
    assert error.value.status_code == 502


def test_expired_snapshot_is_evicted_on_insert():
    sample = demo.demo_data()
    plan = OptimizeRequest.model_validate(sample["plan"])
    artifacts.clear()
    artifacts["expired"] = (time.monotonic() - 601, {})
    finish_result([], sample["result"], plan, False)
    assert "expired" not in artifacts
    artifacts.clear()


def test_repeated_qr_url_is_cached_but_changed_url_is_encoded(monkeypatch):
    from app import printing

    printing.qr_svg.cache_clear()
    targets = []
    real = printing.segno.make

    def encode(url, **kwargs):
        targets.append(url)
        return real(url, **kwargs)

    monkeypatch.setattr(printing.segno, "make", encode)
    first = printing.qr_svg("https://maps.google.com/?a=1")
    assert printing.qr_svg("https://maps.google.com/?a=1") == first
    assert printing.qr_svg("https://maps.google.com/?a=2") != first
    assert len(targets) == 2


def test_sample_csv_and_gpx_carry_cached_provenance(client):
    import csv
    import io
    from xml.etree import ElementTree as ET

    exports = client.get("/api/demo/exports").json()["vehicles"][0]["exports"]
    rows = list(csv.DictReader(io.StringIO(exports["csv"].lstrip("\ufeff"))))
    assert rows and all("not a live result" in row["Source"] for row in rows)
    root = ET.fromstring(exports["gpx"])
    desc = root.find(
        "{http://www.topografix.com/GPX/1/1}metadata/{http://www.topografix.com/GPX/1/1}desc"
    )
    assert desc is not None and "Cached Chicago sample" in desc.text


@pytest.mark.parametrize(
    "sources",
    [
        None,
        [None],
        [{"location": [-87, 91]}],
        [{"location": [-87, 41], "distance": "far"}],
        [{"location": [False, 41]}],
    ],
)
def test_malformed_snap_data_fails_explicitly_without_cache(client, sources):
    def roads(req):
        response = road_response(req).json()
        response["sources"] = sources
        return httpx.Response(200, json=response)

    main.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(roads))
    assert client.post("/api/optimize", json=payload()).status_code == 502
    assert not main.cache


def test_boolean_road_cost_and_out_of_range_geometry_are_invalid(client):
    def roads(req):
        data = road_response(req).json()
        if "/table/" in req.url.path:
            data["durations"][0][1] = True
        return httpx.Response(200, json=data)

    main.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(roads))
    assert client.post("/api/optimize", json=payload()).status_code == 502
    with pytest.raises(HTTPException):
        main.checked_geometry(
            {"routes": [{"geometry": {"type": "LineString", "coordinates": [[180.1, 41], [0, 0]]}}]}
        )
