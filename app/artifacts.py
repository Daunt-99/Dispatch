"""Bounded ephemeral snapshots for lazy exports; no client-supplied solver results."""

import copy
import re
import secrets
import time
from collections import OrderedDict
from html import escape
from typing import Any

from fastapi import HTTPException

from .demo import demo_data
from .exports import route_exports
from .models import OptimizeRequest
from .printing import driver_sheet

artifacts: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()


def export_artifact(snapshot):
    payload, response = snapshot["payload"], snapshot["result"]
    points = [payload.current_position or payload.depot, *payload.stops]
    if payload.current_position:
        points.append(payload.depot)
    points.extend(v.start_location for v in payload.vehicles if v.start_location)
    note = (
        ("Cached Chicago sample — not a live result. Captured " + response["captured_at"] + ".")
        if response.get("cached_sample")
        else None
    )
    if "exports" not in response["vehicle_routes"][0]:
        for route in response["vehicle_routes"]:
            route["exports"] = route_exports(
                points, route, payload.start_time, payload.service_minutes, note
            )
    return {
        "vehicles": [
            {"vehicle_id": r["vehicle_id"], "exports": r["exports"]}
            for r in response["vehicle_routes"]
        ],
        "cached_sample": bool(response.get("cached_sample")),
    }


def print_artifact(snapshot):
    payload, result = snapshot["payload"], snapshot["result"]
    export_artifact(snapshot)
    points = [payload.depot, *payload.stops] + (
        [payload.current_position] if payload.current_position else []
    )
    points.extend(v.start_location for v in payload.vehicles if v.start_location)
    html = driver_sheet(
        points,
        result["vehicle_routes"],
        payload.start_time,
        payload.service_minutes,
        result["optimal"],
    )
    if result.get("cached_sample"):
        html = html.replace(
            "<body>",
            "<body><p><strong>Cached Chicago sample — previously optimized; not a live result.</strong> Captured "
            + escape(result["captured_at"])
            + ".</p>",
        )
    return {"driver_sheet_html": html, "cached_sample": bool(result.get("cached_sample"))}


def finish_result(points, response, payload, include_exports):
    if include_exports:
        snapshot = {"payload": payload, "result": response}
        export_artifact(snapshot)
        if response["vehicle_count"] == 1:
            response["exports"] = response["vehicle_routes"][0]["exports"]
        response["driver_sheet_html"] = print_artifact(snapshot)["driver_sheet_html"]
    else:
        token = secrets.token_urlsafe(24)
        now = time.monotonic()
        while artifacts and (
            len(artifacts) >= 64 or now - next(iter(artifacts.values()))[0] >= 600
        ):
            artifacts.popitem(last=False)
        artifacts[token] = (
            now,
            {"payload": payload.model_copy(deep=True), "result": copy.deepcopy(response)},
        )
        # The planner uses the aggregate matrix/geometry. Keep complete snapshots for exports.
        for route in response["vehicle_routes"]:
            for field in ("matrix", "geometry", "snapped_locations"):
                route.pop(field, None)
        response["artifact_id"] = token
    return response


def get_artifact(token):
    if token == "sample":
        sample = demo_data()
        return {
            "payload": OptimizeRequest.model_validate(sample["plan"]),
            "result": sample["result"],
        }
    item = artifacts.get(token) if re.fullmatch(r"[A-Za-z0-9_-]{32}", token) else None
    if not item or time.monotonic() - item[0] >= 600:
        artifacts.pop(token, None)
        raise HTTPException(
            404, "This route's export session has expired. Optimize again to generate exports."
        )
    return item[1]
