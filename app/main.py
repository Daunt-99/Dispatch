import asyncio
import hashlib
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from math import isfinite
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware

from .advanced import fixed_schedule, solve_advanced
from .artifacts import artifacts, export_artifact, finish_result, get_artifact, print_artifact
from .demo import demo_data, page
from .diagnostics import constraint_issues
from .files import CsvImport, PlanFile, import_csv
from .fleet import COLORS, solve_fleet
from .geocoding import search_places
from .models import Location as Location
from .models import OptimizeRequest, seconds
from .security import protect_api
from .solver import InfeasibleRoute, SolverTimeout, schedule_route, solve_route

STATIC = Path(__file__).parent / "static"
OSRM_URL = os.getenv("OSRM_URL", "https://router.project-osrm.org").rstrip("/")
cache: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
gate = asyncio.Semaphore(4)
pending: dict[tuple, asyncio.Task] = {}


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(
        timeout=25, headers={"User-Agent": "DispatchRoutePlanner/1.0"}
    ) as client:
        app.state.client = client
        pending.clear()
        artifacts.clear()
        try:
            yield
        finally:
            for task in pending.values():
                task.cancel()
            await asyncio.gather(*pending.values(), return_exceptions=True)
            pending.clear()


app = FastAPI(title="Dispatch route optimizer", lifespan=lifespan)
app.middleware("http")(protect_api)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def cache_headers(request, call_next):
    if request.url.path == "/static/index.html":
        return RedirectResponse("/app", status_code=308)
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/vendor/") or (
        path.startswith("/static/built/") and response.status_code == 200
    ):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else "no-cache"
    return response


class PlanInfeasible(HTTPException):
    def __init__(self, issues):
        self.issues = issues
        super().__init__(422, "No feasible plan: " + " ".join(issue["message"] for issue in issues))


@app.exception_handler(PlanInfeasible)
async def plan_infeasible_handler(request, exc):
    return JSONResponse(
        status_code=422,
        content={"detail": exc.detail, "issues": exc.issues, "proven_infeasible": True},
    )


app.mount("/static", StaticFiles(directory=STATIC), name="static")


async def osrm(service, coordinates, **params):
    key = (OSRM_URL, service, coordinates, tuple(sorted(params.items())))
    cached = cache.get(key)
    if cached and time.monotonic() - cached[0] < 120:
        cache.move_to_end(key)
        return cached[1]
    if key not in pending:
        pending[key] = asyncio.create_task(fetch_osrm(key, service, coordinates, params))
    # One browser cancelling must not cancel the shared provider request.
    return await asyncio.shield(pending[key])


async def fetch_osrm(key, service, coordinates, params):
    try:
        for attempt in range(2):
            try:
                response = await app.state.client.get(
                    f"{OSRM_URL}/{service}/v1/driving/{coordinates}", params=params
                )
                if response.status_code == 429:
                    raise HTTPException(
                        502,
                        "OSRM's road-routing demo is throttling requests. Wait and try again, or use a self-hosted provider. No route was substituted.",
                    )
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError("Invalid road response")
                if data.get("code") in ("NoRoute", "NoTable", "NoSegment"):
                    raise HTTPException(
                        422,
                        "These locations cannot be connected by road. Move the pins closer to drivable roads.",
                    )
                if data.get("code") != "Ok":
                    raise ValueError("Invalid road response")
                if service == "route":
                    checked_geometry(data)
                else:
                    for field in ("durations", "distances"):
                        matrix = data.get(field)
                        if (
                            not isinstance(matrix, list)
                            or not matrix
                            or any(
                                not isinstance(row, list) or len(row) != len(matrix)
                                for row in matrix
                            )
                        ):
                            raise ValueError("Incomplete road matrix")
                        if any(
                            v is not None
                            and (
                                isinstance(v, bool)
                                or not isinstance(v, (int, float))
                                or not isfinite(v)
                                or v < 0
                            )
                            for row in matrix
                            for v in row
                        ):
                            raise ValueError("Invalid road matrix")
                    snaps = data.get("sources", [])
                    if not isinstance(snaps, list) or any(not valid_snap(snap) for snap in snaps):
                        raise ValueError("Invalid snapped-road location")
                cache[key] = (time.monotonic(), data)
                cache.move_to_end(key)
                while len(cache) > 64:
                    cache.popitem(last=False)
                return data
            except (httpx.HTTPError, ValueError):
                if attempt:
                    raise HTTPException(
                        502,
                        "OSRM's road-routing service is unavailable or returned invalid road data. Please try again shortly. No route was substituted.",
                    )
                await asyncio.sleep(0.4)
    finally:
        pending.pop(key, None)


def valid_snap(snap):
    if not isinstance(snap, dict):
        return False
    location, distance = snap.get("location"), snap.get("distance", 0)
    return (
        isinstance(location, list)
        and len(location) == 2
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v)
            for v in location
        )
        and -180 <= location[0] <= 180
        and -90 <= location[1] <= 90
        and isinstance(distance, (int, float))
        and not isinstance(distance, bool)
        and isfinite(distance)
        and distance >= 0
    )


def service_times(payload, points):
    return [
        60 * (p.service_minutes if p.service_minutes is not None else payload.service_minutes)
        for p in points
    ]


def coordinates(locations):
    return ";".join(f"{p.lng:.6f},{p.lat:.6f}" for p in locations)


@app.get("/", response_class=HTMLResponse)
def index():
    return page("landing.html")


@app.get("/app", response_class=HTMLResponse)
def planner():
    return page("planner.html")


@app.get("/about", response_class=HTMLResponse)
def about():
    return page("about.html")


@app.get("/app/")
@app.get("/planner")
@app.get("/planner/")
@app.get("/index.html")
def old_planner():
    return RedirectResponse("/app", status_code=308)


@app.get("/api/demo")
def sample():
    return demo_data()


@app.get("/api/demo/exports")
def sample_exports():
    return export_artifact(get_artifact("sample"))


@app.get("/api/demo/driver-sheet")
async def sample_print():
    return await run_in_threadpool(print_artifact, get_artifact("sample"))


@app.get("/api/results/{token}/exports")
def result_exports(token: str):
    return export_artifact(get_artifact(token))


@app.get("/api/results/{token}/driver-sheet")
async def result_print(token: str):
    return await run_in_threadpool(print_artifact, get_artifact(token))


@app.get("/sw.js")
def service_worker():
    version = hashlib.sha256((STATIC / "built" / "manifest.json").read_bytes()).hexdigest()[:16]
    return Response(
        (STATIC / "service-worker.js").read_text().replace("__ASSET_VERSION__", version),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


@app.get("/api/health")
def health():
    return {"status": "ok", "solver": "Google OR-Tools CP-SAT / RoutingModel", "routing": "OSRM"}


@app.get("/api/places")
async def places(q: str = Query(min_length=3, max_length=200)):
    return await search_places(app.state.client, q)


@app.post("/api/optimize")
async def optimize(payload: OptimizeRequest, include_exports: bool = True):
    async with gate:
        remaining = [s for s in payload.stops if s.id not in payload.completed_stop_ids]
        points = [payload.current_position or payload.depot, *remaining]
        end_index = 0
        if payload.current_position and payload.return_to_depot:
            end_index = len(points)
            points.append(payload.depot)
        points.extend(v.start_location for v in payload.vehicles if v.start_location)
        windows = [
            (
                (seconds(p.time_window.opens) - seconds(payload.start_time)),
                (seconds(p.time_window.closes) - seconds(payload.start_time)),
            )
            if p.time_window
            else None
            for p in points
        ]
        issues = constraint_issues(payload, points)
        if issues:
            raise PlanInfeasible(issues)
        table = await osrm("table", coordinates(points), annotations="duration,distance")
        durations = table.get("durations")
        distances = table.get("distances")
        n = len(points)
        if any(
            not isinstance(matrix, list)
            or len(matrix) != n
            or any(not isinstance(row, list) or len(row) != n for row in matrix)
            for matrix in (durations, distances)
        ):
            raise HTTPException(502, "The routing service returned incomplete road data.")
        if any(v is None for row in durations for v in row) or any(
            v is None for row in distances for v in row
        ):
            raise HTTPException(
                422, "A stop is on a disconnected road network. Move that pin to a reachable road."
            )
        if any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0
            for matrix in (durations, distances)
            for row in matrix
            for v in row
        ):
            raise HTTPException(
                502, "The routing service returned invalid road durations or distances."
            )
        snaps = table.get("sources", [])
        if snaps and len(snaps) != n:
            raise HTTPException(
                502, "The routing service returned incomplete snapped-road locations."
            )
        if any(p.get("distance", 0) > 5000 for p in snaps):
            raise HTTPException(
                422, "A pin is more than 5 km from a drivable road. Move it closer to a road."
            )
        issues = constraint_issues(payload, points, durations)
        if issues:
            raise PlanInfeasible(issues)
        if len(payload.vehicles) > 1 or advanced_request(payload):
            return await optimize_fleet(
                payload, points, durations, distances, windows, end_index, snaps, include_exports
            )
        capacity = payload.vehicles[0].capacity
        if capacity is not None and sum(p.demand for p in remaining) > capacity:
            raise HTTPException(422, "No feasible route: delivery demand exceeds vehicle capacity.")
        try:
            result = await run_in_threadpool(
                solve_route,
                durations,
                payload.return_to_depot,
                windows,
                service_times(payload, points),
                end_index,
                bool(payload.current_position),
            )
        except SolverTimeout as exc:
            raise HTTPException(503, str(exc))
        except InfeasibleRoute as exc:
            raise PlanInfeasible([combined_issue(str(exc))])
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        order = result["order"]
        original = [0, *range(1, 1 + len(remaining))] + (
            [end_index] if payload.return_to_depot else []
        )
        route = await osrm(
            "route",
            coordinates([points[i] for i in order]),
            overview="full",
            geometries="geojson",
            steps="false",
            continue_straight="false",
        )
        road = {"geometry": checked_geometry(route)}
        baseline = sum(durations[a][b] for a, b in zip(original, original[1:]))
        drive = sum(durations[a][b] for a, b in zip(order, order[1:]))
        legs = []
        schedule = schedule_route(
            order, durations, windows, service_times(payload, points), end_index
        )
        for scheduled in schedule["legs"]:
            a, b = scheduled["from_index"], scheduled["to_index"]
            legs.append(
                {
                    **scheduled,
                    "from_id": points[a].id,
                    "to_id": points[b].id,
                    "duration_seconds": durations[a][b],
                    "distance_meters": distances[a][b],
                    "is_return": payload.return_to_depot and b == end_index,
                }
            )
        baseline_schedule = schedule_route(
            original, durations, windows, service_times(payload, points), end_index
        )
        savings = baseline - drive if result["baseline_feasible"] else None
        response = {
            **result,
            "order": [points[i].id for i in order],
            "legs": legs,
            "geometry": road["geometry"],
            "drive_seconds": drive,
            "distance_meters": sum(distances[a][b] for a, b in zip(order, order[1:])),
            "total_seconds": schedule["total_seconds"],
            "baseline_seconds": baseline,
            "baseline_total_seconds": baseline_schedule["total_seconds"],
            "waiting_seconds": sum(leg["waiting_seconds"] for leg in legs),
            "saved_seconds": savings,
            "saved_percent": round(100 * savings / baseline, 1)
            if savings is not None and baseline
            else (0 if savings is not None else None),
            "matrix": {"ids": [p.id for p in points], "durations": durations},
            "remaining_stop_ids": [p.id for p in remaining],
            "start_time": payload.start_time,
            "current_position_mode": bool(payload.current_position),
            "source": "OSRM driving · OpenStreetMap",
            "live_traffic": False,
            "snapped_locations": [
                {
                    "id": p.id,
                    "lat": snap["location"][1],
                    "lng": snap["location"][0],
                    "distance_meters": snap.get("distance", 0),
                }
                for p, snap in zip(points, snaps)
            ],
        }
        vehicle = payload.vehicles[0]
        vehicle_route = {
            **response,
            "vehicle_id": vehicle.id,
            "vehicle_name": vehicle.name,
            "color": COLORS[0],
            "load": sum(p.demand for p in remaining),
            "capacity": vehicle.capacity,
            "stop_count": len(remaining),
        }
        response["vehicle_routes"] = [vehicle_route]
        response["vehicle_count"] = 1
        return await run_in_threadpool(finish_result, points, response, payload, include_exports)


def combined_issue(message):
    return {
        "code": "combined_constraints",
        "message": message
        + " The solver proved a conflict among the full constraints; no individual cause was isolated.",
        "stop_ids": [],
        "vehicle_ids": [],
        "suggestions": [
            "Review time windows, service durations, vehicle locks, capacities and breaks. Change only constraints that are accurate, then optimize again. Nothing was relaxed automatically."
        ],
    }


def advanced_request(payload):
    return payload.objective != "total_driving" or any(
        v.start_location or v.driver_break for v in payload.vehicles
    )


async def optimize_fleet(
    payload, points, durations, distances, windows, end_index, snaps, include_exports=True
):
    vehicle_indices = {v.id: i for i, v in enumerate(payload.vehicles)}
    locks = {
        i: vehicle_indices[p.locked_vehicle_id]
        for i, p in enumerate(points)
        if p.locked_vehicle_id is not None
    }
    try:
        if advanced_request(payload):
            indices = {p.id: i for i, p in enumerate(points)}
            departure = seconds(payload.start_time)
            solution = await run_in_threadpool(
                solve_advanced,
                durations,
                [v.capacity for v in payload.vehicles],
                [p.demand for p in points],
                windows,
                service_times(payload, points),
                [indices[v.start_location.id] if v.start_location else 0 for v in payload.vehicles],
                end_index,
                [indices[p.id] for p in payload.stops if p.id not in payload.completed_stop_ids],
                payload.return_to_depot,
                [
                    (
                        seconds(v.driver_break.opens) - departure,
                        seconds(v.driver_break.closes) - departure,
                        v.driver_break.duration_minutes * 60,
                    )
                    if v.driver_break
                    else None
                    for v in payload.vehicles
                ],
                payload.objective,
                locked_vehicles=locks,
            )
        else:
            solution = await run_in_threadpool(
                solve_fleet,
                durations,
                [v.capacity for v in payload.vehicles],
                [p.demand for p in points],
                windows,
                service_times(payload, points),
                payload.return_to_depot,
                end_index,
                locked_vehicles=locks,
            )
    except SolverTimeout as exc:
        raise HTTPException(503, str(exc))
    except InfeasibleRoute as exc:
        raise PlanInfeasible([combined_issue(str(exc))])
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    async def road_for(solved):
        order = solved["order"]
        if len(order) < 2 or all(i == end_index for i in order):
            return {"type": "LineString", "coordinates": []}
        road = await osrm(
            "route",
            coordinates([points[i] for i in order]),
            overview="full",
            geometries="geojson",
            steps="false",
            continue_straight="false",
        )
        return checked_geometry(road)

    geometries = await asyncio.gather(*(road_for(solved) for solved in solution["routes"]))
    routes = []
    for vehicle, solved, color, geometry in zip(
        payload.vehicles, solution["routes"], COLORS, geometries
    ):
        order = solved["order"]
        schedule = solved.get("schedule") or schedule_route(
            order, durations, windows, service_times(payload, points), end_index
        )
        legs = [
            {
                **leg,
                "from_id": points[leg["from_index"]].id,
                "to_id": points[leg["to_index"]].id,
                "duration_seconds": durations[leg["from_index"]][leg["to_index"]],
                "distance_meters": distances[leg["from_index"]][leg["to_index"]],
                "is_return": payload.return_to_depot and leg["to_index"] == end_index,
            }
            for leg in schedule["legs"]
        ]
        stop_ids = [points[i].id for i in order[1:] if i != end_index]
        original = [order[0], *[i for i, p in enumerate(points) if p.id in stop_ids]] + (
            [end_index] if payload.return_to_depot and stop_ids else []
        )
        baseline = sum(durations[a][b] for a, b in zip(original, original[1:]))
        baseline_schedule = fixed_schedule(
            original,
            durations,
            windows,
            service_times(payload, points),
            end_index,
            solved.get("breaks", []),
        )
        route = {
            **solved,
            "order": [points[i].id for i in order],
            "legs": legs,
            "geometry": geometry,
            "vehicle_id": vehicle.id,
            "vehicle_name": vehicle.name,
            "objective": payload.objective,
            "end_id": payload.depot.id if payload.return_to_depot else None,
            "breaks": solved.get("breaks", []),
            "break_seconds": sum(rest["duration_seconds"] for rest in solved.get("breaks", [])),
            "color": color,
            "total_seconds": schedule["total_seconds"],
            "waiting_seconds": sum(leg["waiting_seconds"] for leg in legs),
            "distance_meters": sum(leg["distance_meters"] for leg in legs),
            "baseline_seconds": baseline,
            "baseline_feasible": baseline_schedule["feasible"],
            "remaining_stop_ids": stop_ids,
            "matrix": {"ids": [p.id for p in points], "durations": durations},
        }
        route.pop("schedule", None)
        routes.append(route)
    baseline = sum(r["baseline_seconds"] for r in routes)
    drive = sum(r["drive_seconds"] for r in routes)
    feasible = all(r["baseline_feasible"] for r in routes)
    savings = baseline - drive if feasible else None
    response = {
        "vehicle_routes": routes,
        "vehicle_count": len(routes),
        "optimal": solution["optimal"],
        "solver_seconds": solution["solver_seconds"],
        "solver_status": solution["solver_status"],
        "drive_seconds": drive,
        "total_seconds": max(r["total_seconds"] for r in routes),
        "distance_meters": sum(r["distance_meters"] for r in routes),
        "waiting_seconds": sum(r["waiting_seconds"] for r in routes),
        "break_seconds": sum(r["break_seconds"] for r in routes),
        "baseline_seconds": baseline,
        "baseline_feasible": feasible,
        "saved_seconds": savings,
        "saved_percent": 100 * savings / baseline
        if savings is not None and baseline
        else (0 if savings is not None else None),
        "matrix": {"ids": [p.id for p in points], "durations": durations},
        "remaining_stop_ids": [
            p.id for p in payload.stops if p.id not in payload.completed_stop_ids
        ],
        "order": routes[0]["order"]
        if len(routes) == 1
        else [points[0].id] + [id for r in routes for id in r["remaining_stop_ids"]],
        "objective": payload.objective,
        "optimality_label": {
            "total_driving": "Minimum driving verified",
            "earliest_finish": "Earliest fleet finish verified",
            "balanced_workload": "Workload objective minimum verified",
        }[payload.objective]
        if solution["optimal"]
        else "Feasible · optimality unproven",
        "geometry": {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": r["geometry"], "properties": {"color": r["color"]}}
                for r in routes
                if r["legs"]
            ],
        },
        "start_time": payload.start_time,
        "current_position_mode": bool(payload.current_position),
        "source": "OSRM driving · OpenStreetMap",
        "live_traffic": False,
        "snapped_locations": [
            {
                "id": p.id,
                "lat": snap["location"][1],
                "lng": snap["location"][0],
                "distance_meters": snap.get("distance", 0),
            }
            for p, snap in zip(points, snaps)
        ],
    }
    return await run_in_threadpool(finish_result, points, response, payload, include_exports)


def checked_geometry(road):
    routes = road.get("routes", [])
    geometry = (
        routes[0].get("geometry", {})
        if isinstance(routes, list) and routes and isinstance(routes[0], dict)
        else {}
    )
    if not isinstance(geometry, dict):
        geometry = {}
    coords = geometry.get("coordinates")
    if (
        geometry.get("type") != "LineString"
        or not isinstance(coords, list)
        or len(coords) < 2
        or any(
            not isinstance(p, list)
            or len(p) < 2
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
                for v in p[:2]
            )
            or not -180 <= p[0] <= 180
            or not -90 <= p[1] <= 90
            for p in coords
        )
    ):
        raise HTTPException(502, "The routing service returned incomplete road geometry.")
    return geometry


@app.post("/api/import/csv")
def import_stops(payload: CsvImport):
    result = import_csv(payload.csv)
    if result["errors"]:
        raise HTTPException(
            422,
            {"message": "CSV import rejected; no stops were changed.", "rows": result["errors"]},
        )
    return result


@app.post("/api/plan/validate")
def validate_plan(payload: PlanFile):
    return payload.model_dump()
