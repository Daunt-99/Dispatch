"""Shared API, CSV, and plan-file validation contracts."""

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    time_window: TimeWindow | None = None
    demand: int = Field(default=1, ge=0, le=1_000_000, strict=True)


class Vehicle(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    capacity: int | None = Field(default=None, ge=0, le=1_000_000, strict=True)


class OptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    depot: Location
    stops: list[Location] = Field(min_length=1, max_length=10)
    return_to_depot: bool = True
    service_minutes: int = Field(default=3, ge=0, le=60)
    start_time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    current_position: Location | None = None
    vehicles: list[Vehicle] = Field(
        default_factory=lambda: [Vehicle(id="v1", name="Vehicle 1")], min_length=1, max_length=4
    )
    completed_stop_ids: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({v.id for v in self.vehicles}) != len(self.vehicles):
            raise ValueError("Each vehicle needs a unique ID.")
        ids = (
            [self.depot.id]
            + [s.id for s in self.stops]
            + ([self.current_position.id] if self.current_position else [])
        )
        if len(ids) != len(set(ids)):
            raise ValueError("Each location needs a unique ID.")
        if self.depot.time_window or (self.current_position and self.current_position.time_window):
            raise ValueError("Time windows apply to delivery stops only.")
        if not self.current_position and (len(self.stops) < 2 or self.completed_stop_ids):
            raise ValueError(
                "Plan 2–10 stops, or set a current position to reoptimize remaining deliveries."
            )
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
