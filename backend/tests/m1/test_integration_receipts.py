from datetime import timedelta
from uuid import uuid4

from app.modules.m1_reservation.restrictions import PERMISSIONS
from tests.m1.conftest import auth, local


def test_release_before_apply_preserves_the_terminal_receipt(client, clock, seeded):
    source = uuid4()
    release, apply = uuid4(), uuid4()
    room = seeded["rooms"]["LIB-101"]
    start = local(2, 10)
    payload = {
        "source": "M2",
        "source_id": str(source),
        "room_id": str(room),
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=1)).isoformat(),
    }
    api = "/api/v1/m1/operations"
    m2 = auth("m2-test-service", perms=(PERMISSIONS["m2_approval"],))
    m3 = auth("m3-test-service", perms=(PERMISSIONS["m3_repair"],))
    release_body = {**payload, "operation_id": str(release), "kind": "RELEASE", "generation": 2}
    first = client.post(api + "/release", json=release_body, headers=m2)
    replay = client.post(api + "/release", json=release_body, headers=m2)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json() == {"operation_id": str(release), "result": "RELEASED"}

    delayed = client.post(
        api + "/apply",
        headers=m2,
        json={**payload, "operation_id": str(apply), "kind": "APPLY", "generation": 1},
    )
    assert delayed.status_code == 409
    assert delayed.json() == {"operation_id": str(apply), "result": "CONFLICT"}
    assert client.get(f"{api}/{apply}", headers=m3).json()["result"] == "NOT_FOUND"
    snapshot = client.get(
        "/api/v1/m1/seats/availability",
        headers=auth(),
        params={"start_at": start.isoformat(), "hours": 1, "room_id": room},
    )
    assert snapshot.status_code == 200
    seats = snapshot.json()["seats"]
    assert seats and all(seat["available"] for seat in seats)


def test_m2_rechecks_department_at_apply_and_replays_conflict(client, clock, seeded, engine):
    from sqlalchemy import text

    room = seeded["rooms"]["LIB-101"]
    headers = auth("m2-test-service", perms=(PERMISSIONS["m2_approval"],))
    body = {
        "source": "M2",
        "source_id": str(uuid4()),
        "room_id": str(room),
        "starts_at": local(2, 10).isoformat(),
        "ends_at": local(2, 11).isoformat(),
        "operation_id": str(uuid4()),
        "kind": "APPLY",
        "generation": 1,
        "applicant_department": "D1",
    }
    api = "/api/v1/m1/operations/apply"

    def change_scope(department):
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE rooms SET access_scope='department', department_id=:d WHERE id=:r"),
                {"d": department, "r": room},
            )

    change_scope("D2")
    assert client.post(api, headers=headers, json=body).json()["result"] == "CONFLICT"
    legacy = {**body, "source_id": str(uuid4()), "operation_id": str(uuid4())}
    del legacy["applicant_department"]
    assert client.post(api, headers=headers, json=legacy).json()["result"] == "CONFLICT"
    change_scope("D1")
    assert client.post(api, headers=headers, json=body).json()["result"] == "CONFLICT"
    body.update(operation_id=str(uuid4()), source_id=str(uuid4()))
    assert client.post(api, headers=headers, json=body).json()["result"] == "APPLIED"
