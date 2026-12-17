"""Create a synthetic student booking and check the same record after deploy/rollback."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from campus_http import request


def student(origin):
    return request(
        origin,
        "/api/v1/auth/sessions",
        method="POST",
        body={"username": "student", "password": "Campus-local-demo-2026"},
    )["access_token"]


def reserve(origin, token):
    starts_at = (
        (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=2))
        .replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )
        .isoformat()
    )
    seats = request(
        origin,
        "/api/v1/m1/seats/availability?"
        + urlencode({"start_at": starts_at, "hours": 1, "only_available": "true"}),
        token,
    )["seats"]
    seat = next(seat for seat in seats if seat["room_code"] == "LIB-101")
    return request(
        origin,
        "/api/v1/m1/reservations",
        token,
        method="POST",
        expected=(200, 201),
        body={"seat_id": seat["seat_id"], "start_at": starts_at, "hours": 1},
        headers={"Idempotency-Key": "local-delivery-continuity-demo"},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("record", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    token = student(args.origin)
    version = request(args.origin, "/version")
    if args.create:
        booking = reserve(args.origin, token)
        with args.record.open("x") as out:
            json.dump(booking, out)
    else:
        booking = json.loads(args.record.read_text())
        current = request(
            args.origin, f"/api/v1/m1/reservations/{booking['id']}", token
        )
        if current != booking:
            raise RuntimeError("The previously created reservation no longer matches")
    print(
        json.dumps(
            {
                "record": booking["id"],
                "status": booking["status"],
                "version": version["version"],
                "schema": version["database_schema"],
            }
        )
    )


if __name__ == "__main__":
    main()
