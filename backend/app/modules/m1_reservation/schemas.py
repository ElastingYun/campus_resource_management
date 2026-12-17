"""Request/response models of the M1 public HTTP API.

Contract: docs/architecture/a-m1-api-v1.md
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

PublicId = str | int
MAX_RESOURCE_ID = 9223372036854775807


class SearchRoomOut(BaseModel):
    id: PublicId
    code: str
    name: str
    access_scope: Literal["campus", "department"]
    department_id: str | None


class SeatAvailabilityOut(BaseModel):
    seat_id: PublicId
    seat_code: str
    room_id: PublicId
    room_code: str
    room_name: str
    room_access_scope: Literal["campus", "department"]
    room_department_id: str | None
    outlet_type: str
    available: bool
    # e.g. {"code": "reserved"}; restriction reasons also carry source_type/source_id.
    reasons: list[dict[str, str]]


class AvailabilityOut(BaseModel):
    start_at: datetime
    end_at: datetime
    hours: int
    seats: list[SeatAvailabilityOut]


class SettingsOut(BaseModel):
    max_hours: int
    booking_horizon_days: int
    remind_before_minutes: int
    late_remind_minutes: int
    no_show_minutes: int
    checkin_open_before_minutes: int


class ReservationCreate(BaseModel):
    seat_id: int = Field(ge=1, le=MAX_RESOURCE_ID)
    # Naive values are business-local time; offsets are honoured.
    start_at: datetime
    hours: int


class ReservationOut(BaseModel):
    """What a student may see about their own reservation. Never includes check-in codes."""

    id: PublicId
    seat_id: PublicId
    seat_code: str
    room_id: PublicId
    room_code: str
    room_name: str
    start_at: datetime
    end_at: datetime
    status: str
    checked_in_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_at: datetime


class ReservationList(BaseModel):
    items: list[ReservationOut]
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class CheckInRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class RoomCodeOut(BaseModel):
    room_id: PublicId
    date: str
    code: str
    valid_until: datetime


class ViolationOut(BaseModel):
    id: PublicId
    reservation_id: PublicId
    reason: str
    occurred_at: datetime
    corrected: bool = False


class ViolationCorrectionRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class RestrictionApply(BaseModel):
    room_id: int
    seat_id: int | None = None  # must be omitted/null; service rejects seat-level scope
    start_at: datetime
    end_at: datetime | None = None  # required for M2; must be omitted/null for M3
    note: str = Field(default="", max_length=200)


class RestrictionRelease(BaseModel):
    reason: str = Field(min_length=1, max_length=64)


class RestrictionOut(BaseModel):
    source_type: str
    source_id: str
    room_id: int
    seat_id: int | None
    start_at: datetime
    end_at: datetime | None
    status: str
    note: str
    created_at: datetime
    released_at: datetime | None
    release_reason: str | None
    # Active personal reservations overlapping this restriction (apply responses only).
    affected_reservation_ids: list[int] | None = None


class SettingsUpdate(BaseModel):
    """Partial update; unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")

    max_hours: int | None = None
    booking_horizon_days: int | None = None
    remind_before_minutes: int | None = None
    late_remind_minutes: int | None = None
    no_show_minutes: int | None = None
    checkin_open_before_minutes: int | None = None


class RoomUsageOut(BaseModel):
    room_id: PublicId
    room_code: str
    room_name: str
    seat_count: int
    reservations: dict[str, int]
    checked_in_seat_hours: float
    capacity_seat_hours: float
    utilization: float


class UsageOut(BaseModel):
    date: str
    rooms: list[RoomUsageOut]


class OperationsRoomOption(BaseModel):
    id: PublicId
    name: str


class OperationsSeatOption(BaseModel):
    id: PublicId
    code: str


class SeatEventOut(BaseModel):
    occurred_at: datetime
    source_type: str
    source_id: str
    action: str
    room_id: PublicId
    seat_id: PublicId | None
    start_at: datetime
    end_at: datetime | None
    actor_id: str | None
