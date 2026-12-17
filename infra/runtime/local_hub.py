"""Local C, B and M3 host. M1 writes travel to a separate HTTP process."""

import hmac
import os
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from local_identity import identity_router
from local_notifications import tick as notification_tick
from m2_resources import create_app as create_resource_host
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.common.auth.domain import Principal, ServiceError
from app.common.auth.m3_adapter import M3Permissions, install_m3_identity
from app.modules.m2_approval.clients import HttpM1Gateway
from app.modules.m3_repair.contracts import TicketError
from app.modules.m3_repair.local_workflow import RepairBridge, create_workflow_router
from app.modules.m3_repair.tables import ticket_workflow, tickets


class RepairPolicy:
    def __init__(self, principal, runtime):
        self.principal, self.runtime = principal, runtime

    def require_reportable(self, room_id, actor):
        room = self.runtime.resources.get_room(str(room_id))
        if "m3.assign" in self.principal.permissions and self.principal.covers(
            str(room_id)
        ):
            return
        if not room.enabled or not (
            room.access_scope == "campus"
            or room.department_id == self.principal.department_id
        ):
            raise TicketError(403, "room_denied", "教室不在报修范围内")

    def require_assignable(self, room_id, actor, assignee_id):
        if "m3.assign" not in self.principal.permissions or not self.principal.covers(
            str(room_id)
        ):
            raise TicketError(403, "room_denied", "教室不在派单范围内")
        if not any(
            user["id"] == assignee_id
            for user in self.runtime.auth.staff_for_room("m3.start", str(room_id))
        ):
            raise TicketError(422, "invalid_assignee", "维修人员不符合教室范围或权限")


def create_app():
    application = create_resource_host()
    runtime = application.state.c_runtime
    if runtime is None:
        raise RuntimeError(
            "Local hub requires the C policy and resource host configuration"
        )
    remote = os.environ["CAMPUS_LOCAL_M1_URL"]
    client = httpx.Client(base_url=remote, trust_env=False)
    gateway = HttpM1Gateway(
        client,
        apply_path="/api/v1/m1/operations/apply",
        release_path="/api/v1/m1/operations/release",
        query_path="/api/v1/m1/operations/{operation_id}",
        service_token=os.environ["CAMPUS_M3_SERVICE_TOKEN"],
        timeout_seconds=2,
    )

    def engine():
        return application.state.engine

    def policy(principal):
        return RepairPolicy(principal, runtime)

    install_m3_identity(
        application,
        auth=runtime.auth,
        audit=runtime.audit,
        permissions=M3Permissions(
            create="m3.create",
            read_own="m3.read_own",
            assign="m3.assign",
            start="m3.start",
        ),
        room_policy_factory=policy,
        assignment_policy_factory=policy,
        restriction_factory=lambda principal: RepairBridge(engine, gateway, principal),
    )

    bearer = HTTPBearer(auto_error=False)
    job_token = os.environ["CAMPUS_LOCAL_JOB_TOKEN"]
    job_client = httpx.Client(
        base_url=remote,
        trust_env=False,
        timeout=2,
        headers={"Authorization": f"Bearer {job_token}"},
    )

    def current(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> Principal:
        if credentials is None:
            raise ServiceError(401, "AUTHENTICATION_REQUIRED", "请先登录")
        principal = runtime.auth.authenticate(credentials.credentials)
        request.state.actor_id = principal.subject_id
        return principal

    application.include_router(
        create_workflow_router(current, runtime.auth, runtime.audit, runtime.resources)
    )
    application.include_router(identity_router(current, runtime))
    Actor = Annotated[Principal, Depends(current)]

    @application.get("/api/v1/local/applications/{application_id}/maintenance")
    def application_maintenance(application_id: UUID, principal: Actor):
        record = runtime.approval.get(principal, application_id)
        with Session(engine()) as session:
            active = session.scalar(
                select(tickets.c.id)
                .join(ticket_workflow)
                .where(
                    tickets.c.room_id == int(record["room_id"]),
                    or_(
                        tickets.c.status.in_(("REPAIRING", "AWAITING_ACCEPTANCE")),
                        and_(
                            tickets.c.status == "ACCEPTED",
                            ticket_workflow.c.release_state != "RELEASED",
                        ),
                    ),
                )
                .limit(1)
            )
        return {"blocked": bool(record["effective"] and active)}

    @application.post("/api/v1/local/jobs")
    def deliver_releases(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ):
        if credentials is None or not hmac.compare_digest(
            credentials.credentials.encode(),
            job_token.encode(),
        ):
            raise ServiceError(403, "FORBIDDEN", "需要本地任务身份")
        RepairBridge(engine, gateway).deliver_releases()
        notification_tick(engine(), runtime, job_client)
        return {"status": "ok"}

    return application
