"""Local repair workflow and durable HTTP integration with the M1 process."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.common.auth.domain import Principal, ServiceError
from app.common.auth.m3_adapter import M3TicketAudit
from app.modules.m2_approval.clients import HttpM1Gateway, Outcome, RemoteUnavailable
from app.modules.m3_repair.contracts import TicketError
from app.modules.m3_repair.router import get_ticket_session
from app.modules.m3_repair.tables import ticket_escalations, ticket_events, ticket_workflow, tickets

Action = Literal["cancel", "transfer", "complete", "accept", "return", "rate", "retry-release"]


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_version: int = Field(ge=0, strict=True)
    note: str = Field(default="", max_length=2000)
    rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    assignee_id: UUID | None = None


def has(principal: Principal, permission: str, room_id: int) -> bool:
    return permission in principal.permissions and principal.covers(str(room_id))


def _row(session, ticket_id, *, lock=False):
    query = select(tickets).where(tickets.c.id == ticket_id)
    if lock:
        query = query.with_for_update()
    row = session.execute(query).mappings().one_or_none()
    if row is None:
        raise TicketError(404, "ticket_not_found", "工单不存在")
    return row


def _facts(session, row, principal):
    ticket_id = row["id"]
    stored = (
        session.execute(select(ticket_workflow).where(ticket_workflow.c.ticket_id == ticket_id))
        .mappings()
        .one_or_none()
        or {}
    )
    escalation = (
        session.execute(
            select(ticket_escalations.c.stage, ticket_escalations.c.occurred_at)
            .where(ticket_escalations.c.ticket_id == ticket_id)
            .order_by(ticket_escalations.c.occurred_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    previously_repaired = None
    if row["status"] == "AWAITING_ACCEPTANCE" and has(principal, "m3.accept", row["room_id"]):
        previously_repaired = session.scalar(
            select(ticket_events.c.id)
            .where(
                ticket_events.c.ticket_id == ticket_id,
                ticket_events.c.actor_id == str(principal.subject_id),
                ticket_events.c.action.in_(("start", "complete")),
            )
            .limit(1)
        )
    return {
        **stored,
        "escalation": dict(escalation) if escalation else None,
        "previously_repaired": bool(previously_repaired),
    }


def _save(session, ticket_id, **changes):
    session.execute(
        insert(ticket_workflow)
        .values(ticket_id=ticket_id, **changes)
        .on_conflict_do_update(index_elements=[ticket_workflow.c.ticket_id], set_=changes)
    )


class RepairBridge:
    def __init__(
        self, engine: Callable, gateway: HttpM1Gateway, principal: Principal | None = None
    ):
        self.engine, self.gateway, self.principal = engine, gateway, principal

    @staticmethod
    def _payload(ticket_id, room_id, starts_at, kind):
        return {
            "operation_id": str(uuid5(NAMESPACE_URL, f"campus:m3:{ticket_id}:{kind}")),
            "source": "M3",
            "source_id": ticket_id,
            "room_id": str(room_id),
            "starts_at": starts_at.isoformat(),
            "ends_at": None,
            "generation": 1 if kind == "APPLY" else 2,
            "kind": kind,
        }

    def require_active(self, ticket_id: str, room_id: int) -> None:
        assert self.principal is not None
        with Session(self.engine()) as session, session.begin():
            row = _row(session, ticket_id, lock=True)
            if (
                row["status"] != "ASSIGNED"
                or row["assignee_id"] != str(self.principal.subject_id)
                or not has(self.principal, "m3.start", room_id)
            ):
                raise TicketError(403, "forbidden", "只有被指派的维修人可以开工")
            starts_at = _facts(session, row, self.principal).get("restriction_started_at")
            if starts_at is None:
                starts_at = datetime.now(UTC)
                _save(session, ticket_id, restriction_started_at=starts_at)
        payload = self._payload(ticket_id, room_id, starts_at, "APPLY")
        try:
            if self.gateway.execute(payload) == Outcome.APPLIED:
                return
        except RemoteUnavailable:
            pass
        raise TicketError(503, "restriction_unconfirmed", "下架待确认，请重试开工")

    def deliver_releases(self):
        now = datetime.now(UTC)
        with Session(self.engine()) as session:
            pending = (
                session.execute(
                    select(ticket_workflow, tickets.c.room_id)
                    .join(tickets)
                    .where(
                        ticket_workflow.c.release_state == "PENDING",
                        ticket_workflow.c.release_due <= now,
                    )
                    .order_by(ticket_workflow.c.release_due, ticket_workflow.c.ticket_id)
                    .limit(20)
                )
                .mappings()
                .all()
            )
        for row in pending:
            payload = self._payload(
                row["ticket_id"], row["room_id"], row["restriction_started_at"], "RELEASE"
            )
            try:
                confirmed = self.gateway.execute(payload) == Outcome.RELEASED
            except RemoteUnavailable:
                confirmed = False
            attempts = row["release_attempts"] + 1
            delays = (1, 5, 15)
            state = (
                "RELEASED" if confirmed else "ATTENTION" if attempts > len(delays) else "PENDING"
            )
            due = now + timedelta(minutes=delays[attempts - 1]) if state == "PENDING" else None
            with Session(self.engine()) as session, session.begin():
                session.execute(
                    update(ticket_workflow)
                    .where(
                        ticket_workflow.c.ticket_id == row["ticket_id"],
                        ticket_workflow.c.release_attempts == row["release_attempts"],
                        ticket_workflow.c.release_state == "PENDING",
                    )
                    .values(release_state=state, release_attempts=attempts, release_due=due)
                )


def _actions(row, facts, principal, now):
    room = row["room_id"]
    status = row["status"]
    owner = row["reporter_id"] == str(principal.subject_id)
    worker = row["assignee_id"] == str(principal.subject_id) and has(principal, "m3.start", room)
    dispatcher = has(principal, "m3.assign", room)
    actions = []
    if status == "REPORTED":
        if owner and "m3.create" in principal.permissions:
            actions.append("cancel")
        if dispatcher:
            actions.append("assign")
    if status == "ASSIGNED" and worker:
        actions.append("start")
    if dispatcher and (
        status == "REPAIRING" or (status == "ASSIGNED" and not facts.get("restriction_started_at"))
    ):
        actions.append("transfer")
    if status == "REPAIRING" and worker:
        actions.append("complete")
    if (
        status == "AWAITING_ACCEPTANCE"
        and has(principal, "m3.accept", room)
        and not worker
        and not facts["previously_repaired"]
    ):
        actions.extend(("accept", "return"))
    if (
        status == "ACCEPTED"
        and owner
        and facts.get("rating") is None
        and now < facts["accepted_at"] + timedelta(days=7)
    ):
        actions.append("rate")
    if facts.get("release_state") == "ATTENTION" and has(principal, "m3.accept", room):
        actions.append("retry-release")
    return actions


def _view(row, facts, principal):
    return {
        "id": row["id"],
        "room_id": str(row["room_id"]),
        "description": row["description"],
        "status": row["status"],
        "assignee_id": row["assignee_id"],
        "version": row["version"],
        "created_at": row["created_at"],
        "release_state": facts.get("release_state"),
        "down_pending": row["status"] == "ASSIGNED" and bool(facts.get("restriction_started_at")),
        "rating": facts.get("rating"),
        "work_note": facts.get("work_note"),
        "review_note": facts.get("review_note"),
        "escalation": facts.get("escalation"),
        "allowed_actions": _actions(row, facts, principal, datetime.now(UTC)),
    }


def create_workflow_router(current, auth, audit, resources):
    router = APIRouter(prefix="/api/v1/m3", tags=["m3 workflow"])
    Actor = Annotated[Principal, Depends(current)]
    Db = Annotated[Session, Depends(get_ticket_session)]

    def accessible(row, principal):
        sid, room = str(principal.subject_id), row["room_id"]
        return (
            (row["reporter_id"] == sid and "m3.read_own" in principal.permissions)
            or (row["assignee_id"] == sid and has(principal, "m3.start", room))
            or any(has(principal, permission, room) for permission in ("m3.assign", "m3.accept"))
        )

    @router.get("/workflow/tickets")
    def work_queue(principal: Actor, session: Db, offset: int = 0):
        if offset < 0:
            raise TicketError(422, "invalid_offset", "分页参数不正确")
        sid = str(principal.subject_id)
        scope = (
            True
            if principal.all_rooms
            else tickets.c.room_id.in_(
                [int(value) for value in principal.room_ids if value.isdecimal()]
            )
        )
        eligible = or_(
            and_(tickets.c.reporter_id == sid, "m3.read_own" in principal.permissions),
            and_(tickets.c.assignee_id == sid, scope, "m3.start" in principal.permissions),
            and_(scope, bool({"m3.assign", "m3.accept"} & principal.permissions)),
        )
        rows = session.execute(
            select(tickets)
            .where(eligible)
            .order_by(tickets.c.created_at.desc(), tickets.c.id)
            .limit(50)
            .offset(offset)
        ).mappings()
        return {
            "items": [_view(row, _facts(session, row, principal), principal) for row in rows],
            "offset": offset,
            "limit": 50,
        }

    @router.get("/workflow/tickets/{ticket_id}")
    def ticket(ticket_id: UUID, principal: Actor, session: Db):
        row = _row(session, str(ticket_id))
        if not accessible(row, principal):
            raise TicketError(404, "ticket_not_found", "工单不存在")
        result = _view(row, _facts(session, row, principal), principal)
        try:
            result["room_name"] = resources.get_room(result["room_id"]).name
        except ServiceError:
            result["room_name"] = None
        return result

    @router.get("/workflow/tickets/{ticket_id}/technicians")
    def technicians(ticket_id: UUID, principal: Actor, session: Db):
        row = _row(session, str(ticket_id))
        if not has(principal, "m3.assign", row["room_id"]):
            raise TicketError(403, "forbidden", "无权派单")
        return auth.staff_for_room("m3.start", str(row["room_id"]))

    @router.post("/workflow/tickets/{ticket_id}/{action}")
    def transition(
        ticket_id: UUID,
        action: Action,
        data: Transition,
        principal: Actor,
        session: Db,
        operation: Annotated[UUID, Header(alias="Operation-Id")],
    ):
        ticket_id_str = str(ticket_id)
        now = datetime.now(UTC)
        row = _row(session, ticket_id_str, lock=True)
        if not accessible(row, principal):
            raise TicketError(404, "ticket_not_found", "工单不存在")
        fingerprint = sha256(data.model_dump_json().encode()).hexdigest()
        existing = (
            session.execute(
                select(ticket_events).where(
                    ticket_events.c.ticket_id == ticket_id_str,
                    ticket_events.c.operation_id == str(operation),
                )
            )
            .mappings()
            .one_or_none()
        )
        facts = _facts(session, row, principal)
        if existing:
            if (existing["action"], existing["actor_id"], existing["request_fingerprint"]) != (
                action,
                str(principal.subject_id),
                fingerprint,
            ):
                raise TicketError(409, "idempotency_conflict", "操作标识与原操作不同")
            return _view(row, facts, principal)
        if data.expected_version != row["version"]:
            raise TicketError(409, "ticket_changed", "工单已更新，请重新加载")
        if (
            action in ("accept", "return")
            and row["status"] == "AWAITING_ACCEPTANCE"
            and has(principal, "m3.accept", row["room_id"])
            and facts["previously_repaired"]
        ):
            raise TicketError(403, "self_acceptance", "参与该单维修的人员不能验收")
        if action not in _actions(row, facts, principal, now):
            raise TicketError(403, "action_forbidden", "当前状态或权限不允许该操作")
        if action in ("complete", "return", "transfer") and not data.note:
            raise TicketError(422, "note_required", "请填写说明")
        before = row["status"]
        after = {
            "cancel": "CANCELLED",
            "complete": "AWAITING_ACCEPTANCE",
            "return": "REPAIRING",
            "accept": "ACCEPTED",
        }.get(action, before)
        assignee = row["assignee_id"]
        if action == "transfer":
            assignee = str(data.assignee_id)
            if not any(
                user["id"] == assignee
                for user in auth.staff_for_room("m3.start", str(row["room_id"]))
            ):
                raise TicketError(422, "invalid_assignee", "维修人员不符合教室范围或权限")
        if action == "complete":
            _save(session, ticket_id_str, work_note=data.note)
        elif action == "return":
            _save(session, ticket_id_str, review_note=data.note)
        elif action == "accept":
            _save(
                session,
                ticket_id_str,
                review_note=data.note,
                accepted_at=now,
                release_state="PENDING",
                release_attempts=0,
                release_due=now,
            )
        elif action == "rate":
            if data.rating is None:
                raise TicketError(422, "rating_required", "请选择评分")
            _save(session, ticket_id_str, rating=data.rating, rating_comment=data.note)
        elif action == "retry-release":
            _save(
                session, ticket_id_str, release_state="PENDING", release_attempts=0, release_due=now
            )
        new = (
            session.execute(
                update(tickets)
                .where(tickets.c.id == ticket_id_str)
                .values(
                    status=after, assignee_id=assignee, version=row["version"] + 1, updated_at=now
                )
                .returning(tickets)
            )
            .mappings()
            .one()
        )
        session.execute(
            insert(ticket_events).values(
                id=str(uuid4()),
                ticket_id=ticket_id_str,
                operation_id=str(operation),
                action=action,
                actor_id=str(principal.subject_id),
                assignee_id=assignee or str(principal.subject_id),
                request_fingerprint=fingerprint,
                before_status=before,
                after_status=after,
                version=new["version"],
                occurred_at=now,
            )
        )
        M3TicketAudit(audit, principal.subject_id).record_transition(
            session,
            action=action,
            room_id=str(row["room_id"]),
            ticket_id=ticket_id_str,
            operation_id=str(operation),
            before_status=before,
            after_status=after,
            now=now,
        )
        result = _view(new, _facts(session, new, principal), principal)
        session.commit()
        return result

    return router
