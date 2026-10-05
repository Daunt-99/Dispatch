"""Atomic CSV imports and versioned plan files with the API's shared validators."""

import csv
import io
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .models import Location, OptimizeRequest


class CsvImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(max_length=100_000)


class PlanFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, le=1, strict=True)
    plan: OptimizeRequest


def import_csv(text: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    required = {"name", "lat", "lng"}
    allowed = required | {"id", "address", "demand", "opens", "closes"}
    try:
        headers = reader.fieldnames or []
    except csv.Error as exc:
        return {
            "stops": [],
            "errors": [{"row": 1, "field": "headers", "message": f"Malformed CSV header: {exc}"}],
        }
    if (
        not required.issubset(headers)
        or len(set(headers)) != len(headers)
        or set(headers) - allowed
    ):
        return {
            "stops": [],
            "errors": [
                {
                    "row": 1,
                    "field": "headers",
                    "message": "Use unique headers: name,lat,lng; optional id,address,demand,opens,closes.",
                }
            ],
        }
    stops, errors, ids = [], [], set()
    try:
        for number, row in enumerate(reader, 2):
            if number > 101:
                errors.append(
                    {
                        "row": number,
                        "field": "rows",
                        "message": "CSV has more than 100 rows; a plan supports at most 10 stops.",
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
            values: dict[str, Any] = {
                "id": row.get("id") or f"import-{number}",
                "name": row["name"],
                "lat": row["lat"],
                "lng": row["lng"],
                "address": row.get("address", ""),
            }
            try:
                values["demand"] = int(row.get("demand") or "1")
            except ValueError:
                errors.append(
                    {
                        "row": number,
                        "field": "demand",
                        "message": "Demand must be a nonnegative integer.",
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
                stops.append(p.model_dump())
            except ValidationError as exc:
                errors.extend(
                    {"row": number, "field": ".".join(map(str, e["loc"])), "message": e["msg"]}
                    for e in exc.errors()
                )
            except ValueError as exc:
                errors.append({"row": number, "field": "id/name", "message": str(exc)})
    except csv.Error as exc:
        errors.append({"row": reader.line_num, "field": "csv", "message": f"Malformed CSV: {exc}"})
    if len(stops) > 10 or (not stops and not errors):
        errors.append(
            {
                "row": 0,
                "field": "count",
                "message": "Import 1–10 stops (normal planning needs at least 2).",
            }
        )
    return {"stops": stops if not errors else [], "errors": errors}
