"""Adapt module-owned events to the local email queue."""

import os
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.common.notifications.local import (
    M1_SUBJECTS,
    M2_SUBJECTS,
    M3_SUBJECTS,
    deliver,
    enqueue,
)
from app.modules.m3_repair.tables import (
    ticket_escalations,
    ticket_events,
    ticket_workflow,
    tickets,
)

REPAIR_DEADLINES = {
    "REPORTED": ("ASSIGN", 8, "m3.assign"),
    "ASSIGNED": ("START", 24, "m3.start"),
    "REPAIRING": ("COMPLETE", 72, "m3.start"),
    "AWAITING_ACCEPTANCE": ("ACCEPT", 24, "m3.accept"),
}


def _m1_events(session, recipients, now, client):
    pending = client.get("/api/v1/local/notification-outbox")
    pending.raise_for_status()
    acknowledged = []
    for row in pending.json():
        if row["kind"] in M1_SUBJECTS and row["user_id"] in recipients:
            enqueue(
                session,
                f"m1:{row['id']}",
                recipients[row["user_id"]],
                M1_SUBJECTS[row["kind"]],
                row["reservation_id"],
                now,
            )
        acknowledged.append(row["id"])
    return acknowledged


def _c_events(runtime, session, recipients, now):
    with runtime.database.transaction() as conn:
        events = conn.execute(
            """SELECT e.id, e.type, e.application_id, a.applicant_id
               FROM c_business_events e JOIN c_applications a ON a.id=e.application_id
               WHERE e.type=ANY(%s)""",
            (list(M2_SUBJECTS),),
        ).fetchall()
    for row in events:
        enqueue(
            session,
            f"c:{row['id']}",
            recipients.get(str(row["applicant_id"])),
            M2_SUBJECTS[row["type"]],
            row["application_id"],
            now,
        )


def _repair_events(runtime, session, recipients, now):
    rows = session.execute(select(tickets)).mappings().all()
    histories = session.execute(
        select(ticket_events).order_by(ticket_events.c.version)
    ).mappings()
    stages = {}
    assignees = {}
    for event in histories:
        ticket_id = event["ticket_id"]
        if event["assignee_id"] and event["action"] in ("assign", "transfer"):
            assignees[event["id"]] = event["assignee_id"]
        if event["before_status"] == event["after_status"]:
            continue
        stages[ticket_id] = event

    for row in rows:
        ticket_id = row["id"]
        enqueue(
            session,
            f"m3:{ticket_id}:reported",
            recipients.get(row["reporter_id"]),
            M3_SUBJECTS["REPORTED"],
            ticket_id,
            now,
        )
        stage = stages.get(ticket_id)
        entered_at = row["created_at"] if stage is None else stage["occurred_at"]
        stage_id = ticket_id if stage is None else stage["id"]
        status = row["status"]
        if status not in REPAIR_DEADLINES:
            continue
        key, default, permission = REPAIR_DEADLINES[status]
        hours = int(os.environ.get(f"CAMPUS_LOCAL_REPAIR_{key}_HOURS", default))
        if now < entered_at + timedelta(hours=hours):
            continue
        inserted = session.scalar(
            insert(ticket_escalations)
            .values(
                stage_id=stage_id,
                ticket_id=ticket_id,
                stage=status,
                occurred_at=now,
            )
            .on_conflict_do_nothing()
            .returning(ticket_escalations.c.stage_id)
        )
        if inserted is None:
            continue
        staff = runtime.auth.staff_for_room(permission, str(row["room_id"]))
        managers = runtime.auth.staff_for_room("m3.supervise", str(row["room_id"]))
        owners = (
            [row["assignee_id"]]
            if status in ("ASSIGNED", "REPAIRING")
            else [str(user["id"]) for user in staff]
        )
        for owner in set(owners + [str(user["id"]) for user in managers]):
            enqueue(
                session,
                f"m3:{stage_id}:escalation",
                recipients.get(owner),
                f"报修已超时 · {M3_SUBJECTS[status]}",
                ticket_id,
                now,
            )

    for event in session.execute(
        select(ticket_events, tickets.c.reporter_id).join(tickets)
    ).mappings():
        state = event["after_status"]
        if state in M3_SUBJECTS and (
            event["before_status"] != state or event["id"] in assignees
        ):
            for owner in {event["reporter_id"], assignees.get(event["id"])}:
                enqueue(
                    session,
                    f"m3:{event['id']}",
                    recipients.get(owner),
                    M3_SUBJECTS[state],
                    event["ticket_id"],
                    now,
                )


def _notify_affected_approvals(runtime, session, recipients, now):
    repairs = session.execute(
        select(tickets.c.id, tickets.c.room_id)
        .join(ticket_workflow)
        .where(
            tickets.c.status.in_(("REPAIRING", "AWAITING_ACCEPTANCE")),
            ticket_workflow.c.restriction_started_at.is_not(None),
        )
    ).mappings()
    with runtime.database.transaction() as conn:
        for repair in repairs:
            applications = conn.execute(
                """SELECT id,applicant_id FROM c_applications WHERE room_id=%s
                   AND integration_status='APPLIED' AND NOT revoked AND ends_at>%s""",
                (str(repair["room_id"]), now),
            ).fetchall()
            for app in applications:
                enqueue(
                    session,
                    f"m2:{app['id']}:repair:{repair['id']}",
                    recipients.get(str(app["applicant_id"])),
                    "整室申请所用教室正在维修",
                    app["id"],
                    now,
                )


def tick(engine, runtime, client):
    now = datetime.now(UTC)
    with runtime.database.transaction() as conn:
        recipients = {
            str(row["id"]): row["username"]
            for row in conn.execute(
                "SELECT id,username FROM c_users WHERE enabled"
            ).fetchall()
        }
    acknowledged = []
    with Session(engine) as session, session.begin():
        _c_events(runtime, session, recipients, now)
        _repair_events(runtime, session, recipients, now)
        _notify_affected_approvals(runtime, session, recipients, now)
        try:
            acknowledged = _m1_events(session, recipients, now, client)
        except httpx.HTTPError:
            pass  # Leave the source facts pending for the next tick.
    if acknowledged:
        try:
            client.post(
                "/api/v1/local/notification-outbox/ack", json=acknowledged
            ).raise_for_status()
        except httpx.HTTPError:
            pass  # Enqueueing a fact again after a lost acknowledgement is idempotent.
    deliver(engine, port=int(os.environ.get("CAMPUS_LOCAL_SMTP_PORT", "1025")))
