"""Durable receipts for the trusted whole-room integration API."""

from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.m1_reservation import restrictions
from app.modules.m1_reservation.errors import M1Error
from app.modules.m1_reservation.identity import CurrentUser
from app.modules.m1_reservation.models import RestrictionReceipt

SOURCES = {"M2": "m2_approval", "M3": "m3_repair"}


class RestrictionOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    source: Literal["M2", "M3"]
    source_id: UUID
    room_id: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None
    generation: int = Field(ge=1)
    kind: Literal["APPLY", "RELEASE"]

    applicant_department: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("room_id")
    @classmethod
    def bigint(cls, value: str) -> str:
        if int(value) > 2**63 - 1:
            raise ValueError("Room identifier exceeds BIGINT range")
        return value

    @model_validator(mode="after")
    def whole_room_interval(self):
        if self.source == "M2" and (self.ends_at is None or self.ends_at <= self.starts_at):
            raise ValueError("M2 requires a bounded interval")
        if self.source == "M3" and self.ends_at is not None:
            raise ValueError("Repair restrictions are open ended")
        return self


def _authorized(user: CurrentUser, source: str) -> bool:
    return user.has(restrictions.PERMISSIONS[SOURCES[source]])


def query(session: Session, user: CurrentUser, operation_id: UUID) -> str:
    if not any(_authorized(user, source) for source in SOURCES):
        raise M1Error(403, "forbidden", "无权查询跨模块操作")
    receipt = session.get(RestrictionReceipt, str(operation_id))
    return receipt.result if receipt and _authorized(user, receipt.source) else "NOT_FOUND"


def execute(
    session: Session, user: CurrentUser, data: RestrictionOperation, now: datetime, tz: ZoneInfo
) -> str:
    if not _authorized(user, data.source):
        raise M1Error(403, "forbidden", "无权写入该来源的座位限制")
    operation_id, source_id = str(data.operation_id), str(data.source_id)
    # Preserve the original fingerprint for existing receipts, including M3 ends_at=null.
    excluded = {"applicant_department"} if data.applicant_department is None else set()
    fingerprint = sha256(data.model_dump_json(exclude=excluded).encode()).hexdigest()
    for lock_key in (f"operation:{operation_id}", f"{data.source}:{source_id}"):
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 7105))))
    existing = session.get(RestrictionReceipt, operation_id)
    if existing:
        if existing.fingerprint != fingerprint:
            raise M1Error(409, "idempotency_conflict", "操作标识已用于不同内容")
        return existing.result

    source = SOURCES[data.source]
    if data.kind == "APPLY":
        terminated = session.scalar(
            select(RestrictionReceipt.operation_id)
            .where(
                RestrictionReceipt.source == data.source,
                RestrictionReceipt.source_id == source_id,
                RestrictionReceipt.result == "RELEASED",
            )
            .limit(1)
        )
        result = "CONFLICT"
        if not terminated:
            try:
                restrictions.apply(
                    session,
                    user,
                    source,
                    source_id,
                    room_id=int(data.room_id),
                    seat_id=None,
                    start_at=data.starts_at,
                    end_at=data.ends_at,
                    note="",
                    now=now,
                    tz=tz,
                    integration=True,
                    applicant_department=data.applicant_department,
                )
                result = "APPLIED"
            except M1Error as error:
                if error.status_code not in (404, 409):
                    raise
    else:
        try:
            restrictions.release(
                session,
                user,
                source,
                source_id,
                reason="accepted" if data.source == "M3" else "revoked",
                now=now,
                commit=False,
            )
        except M1Error as error:
            if error.status_code != 404:
                raise
        result = "RELEASED"

    session.add(
        RestrictionReceipt(
            operation_id=operation_id,
            source=data.source,
            source_id=source_id,
            fingerprint=fingerprint,
            result=result,
        )
    )
    session.commit()
    return result
