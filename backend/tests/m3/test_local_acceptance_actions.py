from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session

from app.common.auth.domain import Principal
from app.modules.m3_repair import local_workflow
from app.modules.m3_repair.tables import ticket_escalations, ticket_events, ticket_workflow, tickets


@pytest.mark.parametrize("action", ["start", "complete"])
def test_transferred_worker_cannot_see_acceptance_actions(action):
    engine = create_engine("sqlite://")
    for table in (tickets, ticket_events, ticket_workflow, ticket_escalations):
        table.create(engine)
    former = uuid4()
    now = datetime.now(UTC)
    row = dict(
        reporter_id="owner",
        id=str(uuid4()),
        room_id=1,
        description="合成工单",
        status="AWAITING_ACCEPTANCE",
        assignee_id=str(uuid4()),
        version=4,
        created_at=now,
    )
    with Session(engine) as session:
        session.execute(
            insert(ticket_events).values(
                id=str(uuid4()),
                ticket_id=row["id"],
                operation_id=str(uuid4()),
                action=action,
                actor_id=str(former),
                assignee_id=str(former),
                request_fingerprint="test",
                before_status="ASSIGNED",
                after_status="REPAIRING",
                version=1,
                occurred_at=now,
            )
        )

        def actions(actor):
            principal = Principal(
                actor, "D1", frozenset(), frozenset({"m3.accept", "m3.start"}), frozenset({"1"})
            )
            facts = local_workflow._facts(session, row, principal)
            return local_workflow._view(row, facts, principal)["allowed_actions"]

        assert actions(former) == []
        assert actions(uuid4()) == ["accept", "return"]
