"""Durable local email delivery shared by the three campus modules."""

import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from hashlib import sha256

from sqlalchemy import Column, DateTime, Index, Integer, String, Table, Text, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.database import Base

mail_queue = Table(
    "campus_mail_queue",
    Base.metadata,
    Column("event", String(128), primary_key=True),
    Column("recipient", String(254), primary_key=True),
    Column("subject", String(160), nullable=False),
    Column("body", Text, nullable=False),
    Column("due_at", DateTime(timezone=True), nullable=False),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("sent_at", DateTime(timezone=True)),
    Index("ix_campus_mail_due", "sent_at", "due_at"),
)

M1_SUBJECTS = {
    "reminder_before_start": "自习预约即将开始",
    "reminder_not_checked_in": "请尽快完成签到",
    "no_show_cancelled": "自习预约因未签到取消",
    "cancelled_restricted": "自习预约因维修取消",
    "maintenance_notice": "预约教室进入维修",
    "maintenance_ended": "本次自习因维修提前结束",
}
M2_SUBJECTS = {
    "application.reject": "整室申请已驳回",
    "application.timed_out": "整室审批已超时",
    "application.revoked": "整室申请已撤销",
    "application.occupancy_confirmed": "整室占用已确认",
    "application.occupancy_conflict": "整室申请遇到时段冲突",
    "application.occupancy_released": "整室占用已释放",
}
M3_SUBJECTS = {
    "REPORTED": "报修工单已上报",
    "ASSIGNED": "报修工单已派单",
    "REPAIRING": "教室维修已开始",
    "AWAITING_ACCEPTANCE": "维修已完工，等待验收",
    "ACCEPTED": "维修已验收",
    "CANCELLED": "报修工单已取消",
}


def enqueue(session, event, username, subject, reference, now):
    if username is None:
        return
    recipient = username + "@campus.test"
    session.execute(
        pg_insert(mail_queue)
        .values(
            event=event,
            recipient=recipient,
            subject=subject,
            body=f"业务编号 {reference}。请在校园资源平台查看详情。",
            due_at=now,
        )
        .on_conflict_do_nothing()
    )


def deliver(engine, *, port=1025, limit=20):
    """A stable Message-ID lets the local receiver deduplicate uncertain deliveries."""
    for _ in range(limit):
        now = datetime.now(UTC)
        with Session(engine) as session, session.begin():
            row = (
                session.execute(
                    select(mail_queue)
                    .where(mail_queue.c.sent_at.is_(None), mail_queue.c.due_at <= now)
                    .order_by(mail_queue.c.due_at, mail_queue.c.event)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                .mappings()
                .first()
            )
            if row is None:
                break
            message = EmailMessage()
            message["From"] = "campus-system@campus.test"
            message["To"] = row["recipient"]
            message["Subject"] = row["subject"]
            identity = sha256(f"{row['event']}:{row['recipient']}".encode()).hexdigest()
            message["Message-ID"] = f"<{identity}@campus.test>"
            message.set_content(row["body"])
            amounts = {"attempts": row["attempts"] + 1}
            try:
                with smtplib.SMTP("127.0.0.1", port, timeout=2) as smtp:
                    smtp.send_message(message)
                amounts["sent_at"] = now
            except (OSError, smtplib.SMTPException):
                amounts["due_at"] = now + timedelta(minutes=min(60, 2 ** min(row["attempts"], 6)))
            session.execute(
                update(mail_queue)
                .where(
                    mail_queue.c.event == row["event"], mail_queue.c.recipient == row["recipient"]
                )
                .values(**amounts)
            )


def enqueue_m1_events(session, recipients, now, client):
    """Acknowledge one deliverable batch, keeping unresolved rows for later scans."""
    after_id = 0
    while True:
        pending = client.get("/api/v1/local/notification-outbox", params={"after_id": after_id})
        pending.raise_for_status()
        rows = pending.json()
        acknowledged = []
        for row in rows:
            recipient = recipients.get(row["user_id"])
            subject = M1_SUBJECTS.get(row["kind"])
            if not recipient or not subject:
                continue
            enqueue(session, f"m1:{row['id']}", recipient, subject, row["reservation_id"], now)
            acknowledged.append(row["id"])
        if acknowledged or len(rows) < 100 or rows[-1]["id"] <= after_id:
            return acknowledged
        after_id = rows[-1]["id"]
