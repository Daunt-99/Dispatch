import asyncio
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .solver import solve_route
from .geocoding import search_places

STATIC = Path(__file__).parent / "static"
OSRM_URL = os.getenv("OSRM_URL", "https://router.project-osrm.org").rstrip("/")
cache = OrderedDict()
gate = asyncio.Semaphore(4)


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=25, headers={"User-Agent": "DispatchRoutePlanner/1.0"}) as client:
        app.state.client = client
        yield


app = FastAPI(title="Dispatch route optimizer", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Location(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str = Field(default="", max_length=300)


class OptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depot: Location
    stops: list[Location] = Field(min_length=2, max_length=10)
    return_to_depot: bool = True
    service_minutes: int = Field(default=3, ge=0, le=60)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [self.depot.id] + [s.id for s in self.stops]
        if len(ids) != len(set(ids)):
            raise ValueError("Each location needs a unique ID.")
        return self


async def osrm(service, coordinates, **params):
    key = (service, coordinates, tuple(sorted(params.items())))
    cached = cache.get(key)
    if cached and time.monotonic() - cached[0] < 120:
        cache.move_to_end(key)
        return cached[1]
    for attempt in range(2):
        try:
            response = await app.state.client.get(f"{OSRM_URL}/{service}/v1/driving/{coordinates}", params=params)
            response.raise_for_status()
            data = response.json()
            if data.get("code") != "Ok":
                raise HTTPException(422, "These locations cannot be connected by road. Move the pins closer to drivable roads.")
            cache[key] = (time.monotonic(), data)
            cache.move_to_end(key)
            while len(cache) > 64:
                cache.popitem(last=False)
            return data
        except (httpx.HTTPError, ValueError):
            if attempt:
                raise HTTPException(502, "The road-routing service is unavailable. Please try again shortly.")
            await asyncio.sleep(0.4)


def coordinates(locations):
    return ";".join(f"{p.lng:.6f},{p.lat:.6f}" for p in locations)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "solver": "Google OR-Tools CP-SAT", "routing": "OSRM"}


@app.get("/api/places")
async def places(q: str = Query(min_length=3, max_length=200)):
    return await search_places(app.state.client, q)


@app.post("/api/optimize")
async def optimize(payload: OptimizeRequest):
    async with gate:
        points = [payload.depot, *payload.stops]
        table = await osrm("table", coordinates(points), annotations="duration,distance")
        durations = table.get("durations")
        distances = table.get("distances")
        if not durations or not distances:
            raise HTTPException(502, "The routing service returned incomplete road data.")
        if any(v is None for row in durations for v in row) or any(v is None for row in distances for v in row):
            raise HTTPException(422, "A stop is on a disconnected road network. Move that pin to a reachable road.")
        snaps = table.get("sources", [])
        if any(p.get("distance", 0) > 5000 for p in snaps):
            raise HTTPException(422, "A pin is more than 5 km from a drivable road. Move it closer to a road.")
        try:
            result = await run_in_threadpool(solve_route, durations, payload.return_to_depot)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        order = result["order"]
        original = list(range(len(points))) + ([0] if payload.return_to_depot else [])
        route = await osrm("route", coordinates([points[i] for i in order]), overview="full", geometries="geojson", steps="false", continue_straight="false")
        road = route["routes"][0]
        baseline = sum(durations[a][b] for a, b in zip(original, original[1:]))
        drive = sum(durations[a][b] for a, b in zip(order, order[1:]))
        legs = []
        elapsed = 0
        for a, b in zip(order, order[1:]):
            elapsed += durations[a][b]
            legs.append({"from_id": points[a].id, "to_id": points[b].id,
                         "duration_seconds": durations[a][b], "distance_meters": distances[a][b],
                         "arrival_seconds": elapsed, "is_return": b == 0})
            if b != 0:
                elapsed += payload.service_minutes * 60
        return {**result, "order": [points[i].id for i in order], "legs": legs,
                "geometry": road["geometry"], "drive_seconds": drive,
                "distance_meters": sum(distances[a][b] for a, b in zip(order, order[1:])),
                "total_seconds": elapsed, "baseline_seconds": baseline,
                "saved_seconds": max(0, baseline - drive),
                "saved_percent": round(100 * max(0, baseline - drive) / baseline, 1) if baseline else 0,
                "source": "OSRM driving · OpenStreetMap", "live_traffic": False,
                "snapped_locations": [{"id": p.id, "lat": snap["location"][1], "lng": snap["location"][0],
                                       "distance_meters": snap.get("distance", 0)} for p, snap in zip(points, snaps)]}
