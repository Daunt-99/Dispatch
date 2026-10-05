import asyncio
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from math import isfinite

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .solver import solve_route, schedule_route, SolverTimeout
from .exports import route_exports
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


class TimeWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opens: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closes: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def same_day(self):
        if self.opens > self.closes:
            raise ValueError("Time windows must open before they close on the same day; overnight windows are unsupported.")
        return self


def seconds(clock):
    h, m = map(int, clock.split(":"))
    return h * 3600 + m * 60


class Location(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str = Field(default="", max_length=300)
    time_window: TimeWindow | None = None


class OptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depot: Location
    stops: list[Location] = Field(min_length=1, max_length=10)
    return_to_depot: bool = True
    service_minutes: int = Field(default=3, ge=0, le=60)
    start_time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    current_position: Location | None = None
    completed_stop_ids: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [self.depot.id] + [s.id for s in self.stops] + ([self.current_position.id] if self.current_position else [])
        if len(ids) != len(set(ids)):
            raise ValueError("Each location needs a unique ID.")
        if self.depot.time_window or (self.current_position and self.current_position.time_window):
            raise ValueError("Time windows apply to delivery stops only.")
        if not self.current_position and (len(self.stops) < 2 or self.completed_stop_ids):
            raise ValueError("Plan 2–10 stops, or set a current position to reoptimize remaining deliveries.")
        completed = set(self.completed_stop_ids)
        if len(completed) != len(self.completed_stop_ids) or not completed.issubset({s.id for s in self.stops}):
            raise ValueError("Completed stop IDs must be unique delivery IDs.")
        if len(completed) == len(self.stops):
            raise ValueError("All deliveries are completed. There are no remaining stops to optimize.")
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
        remaining = [s for s in payload.stops if s.id not in payload.completed_stop_ids]
        points = [payload.current_position or payload.depot, *remaining]
        end_index = 0
        if payload.current_position and payload.return_to_depot:
            end_index = len(points)
            points.append(payload.depot)
        windows = [((seconds(p.time_window.opens) - seconds(payload.start_time)),
                    (seconds(p.time_window.closes) - seconds(payload.start_time)))
                   if p.time_window else None for p in points]
        table = await osrm("table", coordinates(points), annotations="duration,distance")
        durations = table.get("durations")
        distances = table.get("distances")
        n = len(points)
        if any(not isinstance(matrix, list) or len(matrix) != n
               or any(not isinstance(row, list) or len(row) != n for row in matrix)
               for matrix in (durations, distances)):
            raise HTTPException(502, "The routing service returned incomplete road data.")
        if any(v is None for row in durations for v in row) or any(v is None for row in distances for v in row):
            raise HTTPException(422, "A stop is on a disconnected road network. Move that pin to a reachable road.")
        if any(not isinstance(v, (int, float)) or not isfinite(v) or v < 0
               for matrix in (durations, distances) for row in matrix for v in row):
            raise HTTPException(502, "The routing service returned invalid road durations or distances.")
        snaps = table.get("sources", [])
        if any(p.get("distance", 0) > 5000 for p in snaps):
            raise HTTPException(422, "A pin is more than 5 km from a drivable road. Move it closer to a road.")
        try:
            result = await run_in_threadpool(solve_route, durations, payload.return_to_depot,
                                            windows, payload.service_minutes * 60, end_index,
                                            bool(payload.current_position))
        except SolverTimeout as exc:
            raise HTTPException(503, str(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        order = result["order"]
        original = [0, *range(1, 1 + len(remaining))] + ([end_index] if payload.return_to_depot else [])
        route = await osrm("route", coordinates([points[i] for i in order]), overview="full", geometries="geojson", steps="false", continue_straight="false")
        roads = route.get("routes", [])
        geometry = roads[0].get("geometry", {}) if roads else {}
        coords = geometry.get("coordinates")
        if (geometry.get("type") != "LineString" or not isinstance(coords, list) or len(coords) < 2
                or any(not isinstance(p, list) or len(p) < 2
                       or any(not isinstance(v, (int, float)) or not isfinite(v) for v in p[:2])
                       for p in coords)):
            raise HTTPException(502, "The routing service returned incomplete road geometry.")
        road = roads[0]
        baseline = sum(durations[a][b] for a, b in zip(original, original[1:]))
        drive = sum(durations[a][b] for a, b in zip(order, order[1:]))
        legs = []
        schedule = schedule_route(order, durations, windows, payload.service_minutes * 60, end_index)
        for scheduled in schedule["legs"]:
            a, b = scheduled["from_index"], scheduled["to_index"]
            legs.append({**scheduled, "from_id": points[a].id, "to_id": points[b].id,
                         "duration_seconds": durations[a][b], "distance_meters": distances[a][b],
                         "is_return": payload.return_to_depot and b == end_index})
        baseline_schedule = schedule_route(original, durations, windows, payload.service_minutes * 60, end_index)
        savings = baseline - drive if result["baseline_feasible"] else None
        response = {**result, "order": [points[i].id for i in order], "legs": legs,
                "geometry": road["geometry"], "drive_seconds": drive,
                "distance_meters": sum(distances[a][b] for a, b in zip(order, order[1:])),
                "total_seconds": schedule["total_seconds"], "baseline_seconds": baseline,
                "baseline_total_seconds": baseline_schedule["total_seconds"],
                "waiting_seconds": sum(leg["waiting_seconds"] for leg in legs),
                "saved_seconds": savings,
                "saved_percent": round(100 * savings / baseline, 1) if savings is not None and baseline else (0 if savings is not None else None),
                "matrix": {"ids": [p.id for p in points], "durations": durations},
                "remaining_stop_ids": [p.id for p in remaining], "start_time": payload.start_time,
                "current_position_mode": bool(payload.current_position),
                "source": "OSRM driving · OpenStreetMap", "live_traffic": False,
                "snapped_locations": [{"id": p.id, "lat": snap["location"][1], "lng": snap["location"][0],
                                       "distance_meters": snap.get("distance", 0)} for p, snap in zip(points, snaps)]}
        response["exports"] = route_exports(points, response, payload.start_time, payload.service_minutes)
        return response
