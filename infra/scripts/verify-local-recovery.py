"""Pause M1 in the dedicated loopback test stage and observe a real M2 retry."""

import argparse
import json
import os
import re
import signal
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from campus_http import request

WEB = "http://127.0.0.1:5211"
HUB = "http://127.0.0.1:18110"
M1 = "http://127.0.0.1:18111"


def login(name):
    return request(
        HUB,
        "/api/v1/auth/sessions",
        method="POST",
        body={"username": name, "password": "Campus-local-demo-2026"},
    )["access_token"]


def eventually(fetch, condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = fetch()
        if condition(result):
            return result
        time.sleep(1)
    raise RuntimeError("Timed out waiting for the expected integration state")


def m1_pid(state):
    deployed = json.loads((state / "test/current.json").read_text())
    version = request(WEB, "/version")
    if version["environment"] != "test" or deployed["artifact"] != version["commit"]:
        raise RuntimeError("Only the dedicated test instance can be paused")
    connection = (state / "test/data/pg/postmaster.pid").read_text().splitlines()
    socket = Path(connection[4])
    if socket.parent != Path("/tmp") or not socket.name.startswith("campus-local."):
        raise RuntimeError("Unexpected test PostgreSQL socket")
    matches = re.findall(
        r"Started server process \[(\d+)\]", (socket / "m1.log").read_text()
    )
    pid = int(matches[-1])
    command = subprocess.check_output(
        ("ps", "-p", str(pid), "-o", "command="), text=True
    )
    if (
        str(socket / "venv") not in command
        or "local_m1:create_app" not in command
        or ("--port 18111" not in command)
    ):
        raise RuntimeError("PID does not belong to the isolated M1 service")
    return pid


def interrupt(_signum, _frame):
    raise SystemExit(143)


def verify(state):
    pid = m1_pid(state)
    student, applicant, first, second = (
        login(name) for name in ("student", "admin", "reviewer1", "reviewer2")
    )
    starts = (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=5)).replace(
        hour=14,
        minute=0,
        second=0,
        microsecond=0,
    )
    seats_path = "/api/v1/m1/seats/availability?" + urlencode(
        {"start_at": starts.isoformat(), "hours": 1}
    )
    seats = request(M1, seats_path, student)["seats"]
    room = next(row["room_id"] for row in seats if row["room_code"] == "LIB-101")
    app = request(
        HUB,
        "/api/v1/m2/applications",
        applicant,
        method="POST",
        expected=201,
        headers={"Idempotency-Key": str(uuid4())},
        body={
            "room_id": room,
            "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(hours=1)).isoformat(),
            "purpose": "本地网络恢复验收",
        },
    )
    target = f"/api/v1/m2/applications/{app['id']}"

    def decide(reviewer, version):
        return request(
            HUB,
            target + "/decisions",
            reviewer,
            method="POST",
            body={"decision": "APPROVE", "expected_version": version},
            headers={"Idempotency-Key": str(uuid4())},
        )

    def progress():
        return request(HUB, target + "/integration", applicant)

    def stop_m1_and_observe():
        old_handler = signal.signal(signal.SIGTERM, interrupt)
        try:
            os.kill(pid, signal.SIGSTOP)
            decide(second, one["version"])
            return eventually(
                progress,
                lambda actual: actual["integration_status"] == "APPLY_UNKNOWN",
                20,
            )
        finally:
            os.kill(pid, signal.SIGCONT)
            signal.signal(signal.SIGTERM, old_handler)

    one = decide(first, app["version"])
    waiting = stop_m1_and_observe()
    operation = waiting["operations"][0]["id"]
    if waiting["effective"]:
        raise RuntimeError("An unconfirmed network operation became effective")
    print(f"M1 paused, M2 displayed APPLY_UNKNOWN for {operation}", flush=True)
    settled = eventually(
        progress, lambda actual: actual["integration_status"] == "APPLIED", 85
    )
    operations = settled["operations"]
    if (
        len(operations) != 1
        or operations[0]["id"] != operation
        or operations[0]["attempts"] < 2
    ):
        raise RuntimeError("M2 did not reuse the same integration operation")
    visible = request(M1, seats_path, student)["seats"]
    selected = [row for row in visible if row["room_id"] == room]
    if not selected or any(row["available"] for row in selected):
        raise RuntimeError("Confirmed M2 occupancy was not visible in M1")
    print(
        f"PASS: M1 resumed, operation {operation} retried and confirmed, room {room} blocked"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    verify(parser.parse_args().state)
