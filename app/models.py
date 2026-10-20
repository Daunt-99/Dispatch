"""Shared API, CSV, and plan-file validation contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_STOPS = 25


class TimeWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opens: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closes: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def same_day(self):
        if self.opens > self.closes:
            raise ValueError(
                "Time windows must open before they close on the same day; overnight windows are unsupported."
            )
        return self


def seconds(clock):
    h, m = map(int, clock.split(":"))
    return h * 3600 + m * 60


class Location(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str = Field(default="", max_length=300)
    delivery_notes: str = Field(default="", max_length=1000)
    service_minutes: int | None = Field(default=None, ge=0, le=60, strict=True)
    locked_vehicle_id: str | None = Field(
        default=None, min_length=1, max_length=80, exclude_if=lambda value: value is None
    )
    time_window: TimeWindow | None = None
    demand: int = Field(default=1, ge=0, le=1_000_000, strict=True)


class DriverBreak(TimeWindow):
    duration_minutes: int = Field(ge=1, le=120, strict=True)

    @model_validator(mode="after")
    def fits_window(self):
        if seconds(self.closes) - seconds(self.opens) < self.duration_minutes * 60:
            raise ValueError("The entire break must fit inside its opening/closing window.")
        return self


class Vehicle(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    capacity: int | None = Field(default=None, ge=0, le=1_000_000, strict=True)
    start_location: Location | None = Field(default=None, exclude_if=lambda value: value is None)
    driver_break: DriverBreak | None = Field(default=None, exclude_if=lambda value: value is None)


class OptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depot: Location
    stops: list[Location] = Field(min_length=1, max_length=MAX_STOPS)
    return_to_depot: bool = True
    service_minutes: int = Field(default=3, ge=0, le=60)
    start_time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    current_position: Location | None = None
    vehicles: list[Vehicle] = Field(
        default_factory=lambda: [Vehicle(id="v1", name="Vehicle 1")], min_length=1, max_length=4
    )
    completed_stop_ids: list[str] = Field(default_factory=list, max_length=MAX_STOPS)
    objective: Literal["total_driving", "earliest_finish", "balanced_workload"] = "total_driving"

    @model_validator(mode="after")
    def unique_ids(self):
        if len({v.id for v in self.vehicles}) != len(self.vehicles):
            raise ValueError("Each vehicle needs a unique ID.")
        ids = (
            [self.depot.id]
            + [s.id for s in self.stops]
            + ([self.current_position.id] if self.current_position else [])
            + [v.start_location.id for v in self.vehicles if v.start_location]
        )
        if len(ids) != len(set(ids)):
            raise ValueError("Each location needs a unique ID.")
        if self.depot.time_window or (self.current_position and self.current_position.time_window):
            raise ValueError("Time windows apply to delivery stops only.")
        if any(v.start_location and v.start_location.time_window for v in self.vehicles):
            raise ValueError("Time windows apply to delivery stops, not vehicle starts.")
        if self.current_position and any(v.start_location for v in self.vehicles):
            raise ValueError(
                "Choose a shared current position or separate vehicle starts, not both."
            )
        if (
            not self.current_position
            and not any(v.start_location for v in self.vehicles)
            and (len(self.stops) < 2 or self.completed_stop_ids)
        ):
            raise ValueError(
                "Plan 2–25 stops, or set a current position to reoptimize remaining deliveries."
            )
        vehicle_ids = {v.id for v in self.vehicles}
        for stop in self.stops:
            if stop.locked_vehicle_id is not None and stop.locked_vehicle_id not in vehicle_ids:
                raise ValueError(
                    f'{stop.name} is locked to unknown vehicle "{stop.locked_vehicle_id}". '
                    "Choose an existing vehicle or explicitly unlock this stop."
                )
        endpoints = [self.depot, self.current_position] + [v.start_location for v in self.vehicles]
        if any(p and p.locked_vehicle_id is not None for p in endpoints):
            raise ValueError("Vehicle assignment locks apply to delivery stops only.")
        completed = set(self.completed_stop_ids)
        if len(completed) != len(self.completed_stop_ids) or not completed.issubset(
            {s.id for s in self.stops}
        ):
            raise ValueError("Completed stop IDs must be unique delivery IDs.")
        if len(completed) == len(self.stops):
            raise ValueError(
                "All deliveries are completed. There are no remaining stops to optimize."
            )
        return self
