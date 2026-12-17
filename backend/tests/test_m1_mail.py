from datetime import UTC, datetime

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.common.notifications.local import enqueue_m1_events, mail_queue


def test_only_acknowledge_queued_events_and_skip_unresolved_page():
    rows = [
        dict(id=i, user_id="missing", kind="maintenance_notice", reservation_id=i)
        for i in range(1, 103)
    ]
    rows[100].update(user_id="known")
    rows[101].update(user_id="known", kind="unknown")

    def pending(request):
        after = int(request.url.params.get("after_id", 0))
        return httpx.Response(200, json=rows[after : after + 100])

    engine = create_engine("sqlite://")
    mail_queue.create(engine)
    now = datetime.now(UTC)
    with (
        httpx.Client(transport=httpx.MockTransport(pending), base_url="http://m1.test") as client,
        Session(engine) as session,
    ):
        recipients = {"known": "demo"}
        assert enqueue_m1_events(session, recipients, now, client) == [101]
        assert enqueue_m1_events(session, recipients, now, client) == [101]
        assert session.scalars(select(mail_queue.c.event)).all() == ["m1:101"]
        recipients["missing"] = "restored"
        assert enqueue_m1_events(session, recipients, now, client) == list(range(1, 101))
