#!/usr/bin/env python3
"""Measure ten-stop API latency with deterministic mocked roads (not a road savings claim)."""

import argparse
import asyncio
import cProfile
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, cast

import httpx
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app, cache
from app.security import limiter
from scripts.benchmark import CHICAGO


def ten_stop_plan():
    points = [
        dict(id=str(i), name=f"Point {i}", lat=lat, lng=lng) for i, (lat, lng) in enumerate(CHICAGO)
    ]
    return {"depot": points[0], "stops": points[1:], "service_minutes": 3}


def measure(iterations=10, road_delay=0.02, lean=False, profiler=None):
    calls = {"table": 0, "route": 0}
    durations = [[0 if i == j else 60 + ((j - i) % 11) * 10 for j in range(11)] for i in range(11)]

    async def roads(request):
        kind = "table" if "/table/" in request.url.path else "route"
        calls[kind] += 1
        await asyncio.sleep(road_delay)
        data: dict[str, Any] = {"code": "Ok", "durations": durations, "distances": durations}
        if kind == "route":
            data = {
                "code": "Ok",
                "routes": [
                    {
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-87.65 + i / 100000, 41.88] for i in range(500)],
                        }
                    }
                ],
            }
        return httpx.Response(200, json=data)

    timings: dict[str, list[float]] = {"cold": [], "warm": []}
    sizes: list[int] = []
    route = cast(
        APIRoute,
        next(route for route in app.routes if getattr(route, "path", "") == "/api/optimize"),
    )
    original = route.dependant.call
    assert original is not None

    async def profiled(**kwargs):
        if profiler:
            profiler.enable()
        try:
            return await original(**kwargs)
        finally:
            if profiler:
                profiler.disable()

    route.dependant.call = profiled
    with TestClient(app) as client:
        mock = httpx.AsyncClient(transport=httpx.MockTransport(roads))
        app.state.client = mock
        try:
            for mode in timings:
                cache.clear()
                for _ in range(iterations):
                    if mode == "cold":
                        cache.clear()
                    limiter.clients.clear()
                    start = time.perf_counter()
                    response = client.post(
                        "/api/optimize" + ("?include_exports=false" if lean else ""),
                        json=ten_stop_plan(),
                    )
                    response.raise_for_status()
                    timings[mode].append((time.perf_counter() - start) * 1000)
                    sizes.append(len(response.content))
        finally:
            assert client.portal is not None
            client.portal.call(mock.aclose)
            route.dependant.call = original
    return {
        "iterations": iterations,
        "road_delay_ms": road_delay * 1000,
        "lean": lean,
        "cold_median_ms": round(statistics.median(timings["cold"]), 2),
        "warm_median_ms": round(statistics.median(timings["warm"]), 2),
        "response_bytes": round(statistics.median(sizes)),
        "provider_calls": calls,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--lean", action="store_true")
    parser.add_argument("--profile")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error("iterations must be positive")
    profiler = cProfile.Profile()
    result = measure(args.iterations, lean=args.lean, profiler=profiler if args.profile else None)
    if args.profile:
        profiler.dump_stats(args.profile)
    text = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
