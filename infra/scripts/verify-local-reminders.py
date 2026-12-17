"""Advance the real M1 job clock in the isolated test delivery environment."""

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from campus_http import request

ORIGIN = "http://127.0.0.1:5211"
INBOX = "http://127.0.0.1:8211"
TCODE = """import sys
from datetime import datetime
from sqlalchemy.orm import Session
from app.config import Settings
from app.database import build_engine
from app.modules.m1_reservation.jobs import run_due

engine = build_engine(Settings(_env_file=None))
with Session(engine) as session:
    print(run_due(session, datetime.fromisoformat(sys.argv[1])))
engine.dispose()
"""


def run(state):
    version = request(ORIGIN, "/version")
    deployed = json.loads((state / "test/current.json").read_text())
    if version["environment"] != "test" or version["commit"] != deployed["artifact"]:
        raise RuntimeError(
            "The running test environment must match the supplied state directory"
        )
    data = state / "test/data"
    socket = Path((data / "pg/postmaster.pid").read_text().splitlines()[4])
    if socket.parent != Path("/tmp") or not socket.name.startswith("campus-local."):
        raise RuntimeError(
            "The test database must use a socket created by the local runner"
        )
    runtime = Path(deployed["launcher"]).parents[2]
    env = {
        **os.environ,
        "CAMPUS_DB_HOST": str(socket),
        "CAMPUS_DB_PORT": "55432",
        "CAMPUS_DB_USER": "campus_local",
        "CAMPUS_DB_NAME": "campus_local",
        "CAMPUS_DB_PASSWORD": (data / "postgres-password").read_text().strip(),
        "CAMPUS_C_ENABLED": "false",
        "PYTHONPATH": str(runtime / "backend"),
    }

    student = request(
        ORIGIN,
        "/api/v1/auth/sessions",
        method="POST",
        body={
            "username": "student",
            "password": "Campus-local-demo-2026",
        },
    )["access_token"]
    starts = (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=1)).replace(
        hour=11,
        minute=0,
        second=0,
        microsecond=0,
    )
    search = "/api/v1/m1/seats/availability?" + urlencode(
        {"start_at": starts.isoformat(), "hours": 1, "only_available": "true"}
    )
    seats = request(ORIGIN, search, student)["seats"]
    seat = next(row for row in seats if row["room_code"] == "LIB-101")
    booking = request(
        ORIGIN,
        "/api/v1/m1/reservations",
        student,
        method="POST",
        expected=201,
        body={"seat_id": seat["seat_id"], "start_at": starts.isoformat(), "hours": 1},
        headers={"Idempotency-Key": str(uuid4())},
    )

    def mail_for_booking():
        reference = f"业务编号 {booking['id']}。"
        return [
            row["subject"]
            for row in request(INBOX, "/api/messages")
            if row["to"] == "student@campus.test" and row["body"].startswith(reference)
        ]

    for minutes, subject in (
        (-15, "自习预约即将开始"),
        (10, "请尽快完成签到"),
        (15, "自习预约因未签到取消"),
        (16, "自习预约因未签到取消"),
    ):
        moment = starts + timedelta(minutes=minutes)
        subprocess.run(
            (socket / "venv/bin/python", "-c", TCODE, moment.isoformat()),
            env=env,
            check=True,
        )
        for _ in range(20):
            delivered = mail_for_booking()
            if subject in delivered:
                break
            time.sleep(1)
        if delivered.count(subject) != 1:
            raise RuntimeError(f"Expected one SMTP delivery of {subject}")
        evidence = "重复扫描后仍保留一封" if minutes == 16 else "实际收到"
        print(f"{moment.isoformat()} · {evidence} {subject}", flush=True)
    after = request(ORIGIN, f"/api/v1/m1/reservations/{booking['id']}", student)
    violations = request(ORIGIN, "/api/v1/m1/violations/me", student)
    released = request(ORIGIN, search, student)["seats"]
    if (
        after["status"] != "no_show"
        or sum(row["reservation_id"] == booking["id"] for row in violations) != 1
        or seat["seat_id"] not in {row["seat_id"] for row in released}
    ):
        raise RuntimeError(
            "No-show must cancel, record exactly one violation, and release the seat"
        )
    print(
        f"PASS: reservation {booking['id']} released with one violation and three emails"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    run(parser.parse_args().state)
