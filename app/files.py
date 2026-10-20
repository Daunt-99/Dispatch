"""Atomic CSV imports and versioned plan files with the API's shared validators."""

import csv
import io
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .models import MAX_STOPS, Location, OptimizeRequest


class CsvImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(max_length=100_000)


class PlanFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, le=1, strict=True)
    plan: OptimizeRequest


def import_csv(text: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    allowed = {
        "name",
        "customer",
        "lat",
        "lng",
        "id",
        "address",
        "demand",
        "opens",
        "closes",
        "delivery_notes",
        "service_minutes",
        "locked_vehicle_id",
    }
    try:
        headers = reader.fieldnames or []
    except csv.Error as exc:
        return {
            "stops": [],
            "errors": [{"row": 1, "field": "headers", "message": f"Malformed CSV header: {exc}"}],
        }
    if (
        not ("name" in headers or "customer" in headers)
        or ("name" in headers and "customer" in headers)
        or not ("address" in headers or {"lat", "lng"}.issubset(headers))
        or (("lat" in headers) != ("lng" in headers))
        or len(set(headers)) != len(headers)
        or set(headers) - allowed
    ):
        return {
            "stops": [],
            "errors": [
                {
                    "row": 1,
                    "field": "headers",
                    "message": "Use name (or customer) and address or both lat,lng. Optional id,demand,opens,closes,delivery_notes,service_minutes,locked_vehicle_id. Headers must be unique.",
                }
            ],
        }
    stops, errors, ids, entries, unresolved = [], [], set(), [], []
    try:
        for number, row in enumerate(reader, 2):
            if number > 101:
                errors.append(
                    {
                        "row": number,
                        "field": "rows",
                        "message": "CSV has more than 100 rows; a plan supports at most 25 stops.",
                    }
                )
                break
            if None in row or any(v is None for v in row.values()):
                errors.append(
                    {
                        "row": number,
                        "field": "columns",
                        "message": "Row has a different number of columns than the header.",
                    }
                )
                continue
            row = {k: v.strip() for k, v in row.items()}
            if not any(row.values()):
                continue
            needs_search = not row.get("lat") and not row.get("lng") and bool(row.get("address"))
            values: dict[str, Any] = {
                "id": row.get("id") or f"import-{number}",
                "name": row.get("name", row.get("customer", "")),
                "lat": 0 if needs_search else row.get("lat", ""),
                "lng": 0 if needs_search else row.get("lng", ""),
                "address": row.get("address", ""),
                "locked_vehicle_id": row.get("locked_vehicle_id") or None,
                "delivery_notes": row.get("delivery_notes", ""),
            }
            try:
                values["demand"] = int(row.get("demand") or "1")
                if row.get("service_minutes"):
                    values["service_minutes"] = int(row["service_minutes"])
            except ValueError:
                errors.append(
                    {
                        "row": number,
                        "field": "demand"
                        if not (row.get("demand") or "1").lstrip("-").isdigit()
                        else "service_minutes",
                        "message": "Demand and service minutes must be integers.",
                    }
                )
                continue
            if row.get("opens") or row.get("closes"):
                values["time_window"] = {
                    "opens": row.get("opens", ""),
                    "closes": row.get("closes", ""),
                }
            try:
                p = Location.model_validate(values)
                if not p.name.strip():
                    raise ValueError("Stop name cannot be blank.")
                if p.id in ids:
                    raise ValueError("Duplicate stop ID.")
                ids.add(p.id)
                stop = p.model_dump()
                if needs_search:
                    if len(p.address) < 3:
                        raise ValueError("Address needs at least three characters to search.")
                    stop.pop("lat")
                    stop.pop("lng")
                    unresolved.append({"row": number, "stop": stop})
                else:
                    stops.append(stop)
                entries.append({"row": number, "stop": stop})
            except ValidationError as exc:
                errors.extend(
                    {"row": number, "field": ".".join(map(str, e["loc"])), "message": e["msg"]}
                    for e in exc.errors()
                )
            except ValueError as exc:
                errors.append({"row": number, "field": "id/name", "message": str(exc)})
    except csv.Error as exc:
        errors.append({"row": reader.line_num, "field": "csv", "message": f"Malformed CSV: {exc}"})
    if len(entries) > MAX_STOPS or (not entries and not errors):
        errors.append(
            {
                "row": 0,
                "field": "count",
                "message": "Import 1–25 stops (normal planning needs at least 2).",
            }
        )
    return {
        "stops": stops if not errors else [],
        "errors": errors,
        "unresolved": unresolved if not errors else [],
        "entries": entries if not errors else [],
    }
