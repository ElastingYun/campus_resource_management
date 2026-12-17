"""Exercise real local HTTP services with synthetic accounts and business data."""

import os
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from campus_http import request as http_request

HUB = os.environ.get("CAMPUS_LOCAL_HUB_URL", "http://127.0.0.1:18000")
M1 = os.environ.get("CAMPUS_LOCAL_M1_URL", "http://127.0.0.1:18001")
INBOX = os.environ.get("CAMPUS_LOCAL_INBOX_URL", "http://127.0.0.1:8025")
PASSWORD = os.environ.get("CAMPUS_LOCAL_DEMO_PASSWORD", "Campus-local-demo-2026")


def request(base, path, token=None, *, method="GET", body=None, expected=200, key=None):
    return http_request(
        base,
        path,
        token,
        method=method,
        body=body,
        expected=expected,
        headers={key: str(uuid4())} if key else None,
    )


def login(username):
    return request(
        HUB,
        "/api/v1/auth/sessions",
        method="POST",
        body={"username": username, "password": PASSWORD},
    )["access_token"]


def eventually(fetch, predicate):
    for _ in range(35):
        result = fetch()
        if predicate(result):
            return result
        time.sleep(1)
    raise AssertionError(f"Pending at deadline: {result}")


def verify_admin(admin, student, room):
    request(HUB, "/api/v1/local/access", student, expected=403)
    unique = "acceptance-" + uuid4().hex[:12]
    request(
        HUB,
        "/api/v1/local/access/roles",
        admin,
        method="POST",
        expected=201,
        body={"name": unique, "permissions": ["m1:reservation:use"]},
    )
    account = request(
        HUB,
        "/api/v1/local/access/users",
        admin,
        method="POST",
        expected=201,
        body={
            "username": unique,
            "department_id": "cs",
            "password": PASSWORD,
            "role_names": [unique],
            "room_ids": [room],
        },
    )
    token = login(unique)
    identity = request(HUB, "/api/v1/auth/me", token)
    assert identity["permissions"] == ["m1:reservation:use"]
    assert identity["data_scopes"]["room_ids"] == [room]
    request(
        HUB,
        f"/api/v1/auth/users/{account['id']}/access",
        admin,
        method="PUT",
        body={
            "role_names": [unique],
            "room_ids": [room],
            "enabled": False,
            "all_rooms": False,
        },
    )
    request(HUB, "/api/v1/auth/me", token, expected=401)
    names = {
        item["name"]
        for item in request(HUB, "/api/v1/resources/rooms?limit=100", admin)["items"]
    }
    room_name = next(
        f"A{number}" for number in range(900, 1000) if f"A{number}" not in names
    )
    created = request(
        HUB,
        "/api/v1/resources/rooms",
        admin,
        method="POST",
        expected=201,
        body={"code": unique, "name": room_name, "location": "A教学楼"},
    )
    updated = request(
        HUB,
        f"/api/v1/resources/rooms/{created['id']}",
        admin,
        method="PATCH",
        body={
            "expected_revision": created["revision"],
            "open_time": "09:00",
            "close_time": "20:00",
            "enabled": False,
        },
    )
    assert not updated["enabled"] and updated["open_time"] == "09:00:00"


def run():
    request(HUB, "/health/ready")
    request(M1, "/health/ready")
    student, other, first, second, dispatch, tech, inspect, terminal = map(
        login,
        (
            "student",
            "other-student",
            "reviewer1",
            "reviewer2",
            "dispatcher",
            "technician",
            "inspector",
            "terminal",
        ),
    )
    admin = login("admin")
    tech_id = request(HUB, "/api/v1/auth/me", tech)["subject_id"]
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    starts = (now + timedelta(days=4)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )
    ends = starts + timedelta(hours=1)

    def availability(room=None):
        params = {"start_at": starts.isoformat(), "hours": 1}
        if room is not None:
            params["room_id"] = room
        return request(
            M1, "/api/v1/m1/seats/availability?" + urlencode(params), student
        )["seats"]

    seat = next(
        seat
        for seat in availability()
        if seat["room_code"] == "LIB-101" and seat["available"]
    )
    assert isinstance(seat["room_id"], str) and isinstance(seat["seat_id"], str)
    room = seat["room_id"]
    booking = {"seat_id": seat["seat_id"], "start_at": starts.isoformat(), "hours": 1}
    reservation = request(
        M1,
        "/api/v1/m1/reservations",
        student,
        method="POST",
        body=booking,
        expected=201,
        key="Idempotency-Key",
    )
    verify_admin(admin, student, room)
    reservation_url = f"/api/v1/m1/reservations/{reservation['id']}"
    request(M1, reservation_url, other, expected=404)
    request(
        M1, "/api/v1/m1/reservations", other, method="POST", body=booking, expected=409
    )
    request(M1, f"/api/v1/m1/rooms/{room}/checkin-code", student, expected=403)
    assert (
        len(request(M1, f"/api/v1/m1/rooms/{room}/checkin-code", terminal)["code"]) == 6
    )

    submission = {
        "room_id": room,
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
        "purpose": "本地系统联调验收",
    }
    repair_report = {"room_id": room, "description": "演示报修：教室照明异常"}
    for path, body in (
        ("/api/v1/m2/applications", submission),
        ("/api/v1/m3/tickets", repair_report),
    ):
        request(
            HUB,
            path,
            student,
            method="POST",
            body=body,
            expected=403,
            key="Idempotency-Key",
        )

    def approval(expected):
        result = request(
            HUB,
            "/api/v1/m2/applications",
            admin,
            method="POST",
            body=submission,
            expected=201,
            key="Idempotency-Key",
        )
        detail = f"/api/v1/m2/applications/{result['id']}"
        request(HUB, detail, other, expected=(403, 404))
        tasks = request(HUB, "/api/v1/m2/review-tasks", first)
        assert result["id"] in {task["id"] for task in tasks}
        for reviewer in (first, second):
            result = request(
                HUB,
                detail + "/decisions",
                reviewer,
                method="POST",
                body={"decision": "APPROVE", "expected_version": result["version"]},
                key="Idempotency-Key",
            )
        assert len(request(HUB, detail + "/history", admin)) == 2
        return detail, eventually(
            lambda: request(HUB, detail, admin),
            lambda app: app["integration_status"] == expected,
        )

    approval("APPLY_CONFLICT")
    request(M1, reservation_url + "/cancel", student, method="POST")
    approval_url, approved = approval("APPLIED")
    assert approved["effective"]
    assert all(not item["available"] for item in availability(room))
    print(f"M2 -> M1: approval {approved['id']} occupies room {room}", flush=True)

    reported = request(
        HUB,
        "/api/v1/m3/tickets",
        admin,
        method="POST",
        body=repair_report,
        expected=201,
        key="Idempotency-Key",
    )
    ticket = f"/api/v1/m3/tickets/{reported['id']}"
    workflow = f"/api/v1/m3/workflow/tickets/{reported['id']}"
    request(HUB, workflow, other, expected=404)
    room_name = request(HUB, f"/api/v1/resources/rooms/{room}", admin)["name"]
    for actor in (admin, dispatch, inspect):
        assert request(HUB, workflow, actor)["room_name"] == room_name
    if os.environ.get("CAMPUS_VERIFY_ESCALATION") == "1":
        escalated = eventually(
            lambda: request(HUB, workflow, admin), lambda result: result["escalation"]
        )
        assert escalated["escalation"]["stage"] == "REPORTED"
        time.sleep(5)
        mails = request(INBOX, "/api/messages")
        assert (
            len(
                [
                    email
                    for email in mails
                    if email["to"] == "dispatcher@campus.test"
                    and email["subject"].startswith("报修已超时")
                    and reported["id"] in email["body"]
                ]
            )
            == 1
        )
    assert tech_id in {
        str(user["id"]) for user in request(HUB, workflow + "/technicians", dispatch)
    }
    row = request(
        HUB,
        ticket + "/assign",
        dispatch,
        method="POST",
        body={"assignee_id": tech_id, "expected_version": 0},
        expected=201,
        key="Operation-Id",
    )
    row = request(
        HUB,
        ticket + "/work-starts",
        tech,
        method="POST",
        body={"expected_version": row["version"]},
        expected=201,
        key="Operation-Id",
    )
    assert row["status"] == "REPAIRING"
    assert request(HUB, workflow, tech)["room_name"] == room_name
    assert all(
        {cause["source_type"] for cause in item["reasons"] if "source_type" in cause}
        == {"m2_approval", "m3_repair"}
        for item in availability(room)
    )
    print(f"M3 -> M1: repair {reported['id']} overlays the active approval", flush=True)

    app_id = approved["id"]
    assert request(HUB, f"/api/v1/local/applications/{app_id}/maintenance", admin)[
        "blocked"
    ]
    eventually(
        lambda: request(INBOX, "/api/messages"),
        lambda items: any(
            item["subject"] == "整室申请所用教室正在维修" and app_id in item["body"]
            for item in items
        ),
    )

    def transition(action, actor, version, **values):
        return request(
            HUB,
            workflow + f"/{action}",
            actor,
            method="POST",
            body={"expected_version": version, **values},
            key="Operation-Id",
        )

    row = transition("complete", tech, row["version"], note="已更换灯具")
    row = transition("return", inspect, row["version"], note="还需检查另一排")
    assert row["status"] == "REPAIRING"
    row = transition("complete", tech, row["version"], note="两排均恢复")
    assert all(not item["available"] for item in availability(room))
    row = transition("accept", inspect, row["version"], note="验收通过")
    assert row["status"] == "ACCEPTED"
    eventually(
        lambda: request(HUB, workflow, admin),
        lambda r: r["release_state"] == "RELEASED",
    )
    assert all(not item["available"] for item in availability(room))
    assert not request(HUB, f"/api/v1/local/applications/{app_id}/maintenance", admin)[
        "blocked"
    ]
    row = transition("rate", admin, row["version"], rating=5)
    assert row["rating"] == 5 and "rate" not in row["allowed_actions"]

    latest = request(HUB, approval_url, admin)
    request(
        HUB,
        approval_url + "/revocations",
        second,
        method="POST",
        body={"expected_version": latest["version"], "reason": "本地演示撤销"},
        key="Idempotency-Key",
    )
    eventually(
        lambda: request(HUB, approval_url, admin),
        lambda app: app["integration_status"] == "RELEASED",
    )
    assert all(item["available"] for item in availability(room))
    trail = request(
        M1, "/api/v1/m1/ops/seat-events?" + urlencode({"room_id": room}), admin
    )
    observed = {
        (event["source_type"], event["source_id"], event["action"]) for event in trail
    }
    for source, source_id in (
        ("m2_approval", approved["id"]),
        ("m3_repair", reported["id"]),
    ):
        assert {
            (source, source_id, "restriction_applied"),
            (source, source_id, "restriction_released"),
        } <= observed
    print(
        f"M1 audit: apply and release confirmed for approval {approved['id']} "
        f"and repair {reported['id']}",
        flush=True,
    )
    mail = eventually(
        lambda: request(INBOX, "/api/messages"),
        lambda items: (
            {"整室占用已确认", "维修已验收"}
            <= {item["subject"] for item in items if item["to"] == "admin@campus.test"}
        ),
    )
    assert mail
    print(
        "PASS: shared login and isolation, M1 booking/code scope/cancel, M2 conflict/approval/"
        "release, M3 repair/return/accept/rate, layered M1 restrictions, "
        "SMTP delivery, RBAC, catalog"
    )


if __name__ == "__main__":
    run()
