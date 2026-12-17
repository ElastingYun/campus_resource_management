"""Independent M1 process for the local campus system."""

import hmac
import os
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import Depends, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.main import create_app as create_base_app
from app.modules.m1_reservation.errors import M1Error
from app.modules.m1_reservation.identity import CurrentUser, get_current_user
from app.modules.m1_reservation.models import NotificationOutbox
from app.modules.m1_reservation.restrictions import PERMISSIONS


def create_app():
    application = create_base_app()
    application.state.local_campus = True
    origin = os.environ["CAMPUS_LOCAL_HUB_URL"]
    service_tokens = {
        "m2_approval": os.environ["CAMPUS_M1_SERVICE_TOKEN"],
        "m3_repair": os.environ["CAMPUS_M3_SERVICE_TOKEN"],
    }
    if len(set(service_tokens.values())) != 2 or not all(service_tokens.values()):
        raise ValueError("M1 service credentials must be nonempty and distinct")

    def current_user(request: Request) -> CurrentUser:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token or not token.isascii():
            raise M1Error(401, "unauthenticated", "请先登录")
        if request.url.path.startswith("/api/v1/m1/operations/"):
            for source, expected in service_tokens.items():
                if hmac.compare_digest(token, expected):
                    return CurrentUser(
                        f"service:{source}", None, frozenset({PERMISSIONS[source]})
                    )
            raise M1Error(403, "forbidden", "需要对应模块的服务身份")
        try:
            response = httpx.get(
                f"{origin}/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
                timeout=2,
                trust_env=False,
            )
            if response.status_code == 401:
                raise M1Error(401, "unauthenticated", "会话已失效，请重新登录")
            response.raise_for_status()
            identity = response.json()
            scopes = identity["data_scopes"]
            return CurrentUser(
                identity["subject_id"],
                identity["department_id"],
                frozenset(identity["permissions"]) - frozenset(PERMISSIONS.values()),
                None
                if scopes["all_rooms"]
                else frozenset(map(int, scopes["room_ids"])),
            )
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            raise M1Error(503, "identity_unavailable", "身份服务暂不可用") from error

    application.dependency_overrides[get_current_user] = current_user

    def job_identity(request: Request):
        supplied = request.headers.get("Authorization", "").encode()
        expected = f"Bearer {os.environ['CAMPUS_LOCAL_JOB_TOKEN']}".encode()
        if not hmac.compare_digest(supplied, expected):
            raise M1Error(403, "forbidden", "需要本地任务身份")

    @application.get(
        "/api/v1/local/notification-outbox", dependencies=[Depends(job_identity)]
    )
    def pending_notifications(after_id: int = 0):
        with Session(application.state.engine) as session:
            rows = session.scalars(
                select(NotificationOutbox)
                .where(NotificationOutbox.dispatched_at.is_(None))
                .where(NotificationOutbox.id > after_id)
                .order_by(NotificationOutbox.id)
                .limit(100)
            )
            return [
                {
                    "id": row.id,
                    "kind": row.kind,
                    "user_id": row.user_id,
                    "reservation_id": row.reservation_id,
                }
                for row in rows
            ]

    @application.post(
        "/api/v1/local/notification-outbox/ack", dependencies=[Depends(job_identity)]
    )
    def acknowledge_notifications(ids: Annotated[list[int], Field(max_length=100)]):
        with Session(application.state.engine) as session, session.begin():
            session.execute(
                update(NotificationOutbox)
                .where(
                    NotificationOutbox.id.in_(ids),
                    NotificationOutbox.dispatched_at.is_(None),
                )
                .values(dispatched_at=datetime.now(UTC))
            )
        return {"status": "ok"}

    return application
