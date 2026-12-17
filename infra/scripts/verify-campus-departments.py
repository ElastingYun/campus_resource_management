"""Verify local study room inventory and department access over HTTP."""

import argparse
from datetime import datetime, timedelta
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

from campus_http import request

PUBLIC_ROOMS = {"LIB-101": 20, "A-201": 20, "A-203": 16, "B-102": 16}
STUDENTS = {
    "student": ("cs", {"CS-305": 20, "CS-307": 12}),
    "studentphysics": ("physics", {"PHYS-201": 20, "PHYS-203": 12}),
    "studentlaw": ("law", {"LAW-201": 20, "LAW-203": 12}),
    "studentliterature": ("literature", {"LIT-201": 20, "LIT-203": 12}),
    "other-student": ("math", {"MATH-201": 12}),
    "studentchemistry": ("chemistry", {"CHEM-201": 12}),
}


def login(origin, username):
    return request(
        origin,
        "/api/v1/auth/sessions",
        method="POST",
        body={"username": username, "password": "Campus-local-demo-2026"},
    )["access_token"]


def check_inventory(origin, admin, room_codes):
    catalog = request(origin, "/api/v1/resources/rooms?limit=100", admin)["items"]
    rooms = {room["code"]: room for room in catalog}
    inventory = {}
    for code, count in room_codes.items():
        room = rooms[code]
        assert room["enabled"], code
        path = f"/api/v1/resources/rooms/{room['id']}/seats?limit=100"
        seats = request(origin, path, admin)["items"]
        by_code = {seat["code"]: seat for seat in seats}
        expected_codes = {f"{code}-{n:02d}" for n in range(1, count + 1)}
        assert expected_codes <= by_code.keys(), (code, expected_codes - by_code.keys())
        first_added = 13 if count == 20 else 1
        assert all(
            by_code[f"{code}-{n:02d}"]["enabled"] for n in range(first_added, count + 1)
        ), code
        inventory[code] = {
            str(by_code[seat_code]["id"]) for seat_code in expected_codes
        }
    return inventory


def reserve_and_cancel(origin, token, seat, starts_at):
    url = "/api/v1/m1/reservations"
    created = request(
        origin,
        url,
        token,
        method="POST",
        expected=201,
        headers={"Idempotency-Key": str(uuid4())},
        body={"seat_id": seat["seat_id"], "start_at": starts_at, "hours": 1},
    )
    request(origin, f"{url}/{created['id']}/cancel", token, method="POST")


def check(origin):
    room_codes = dict(PUBLIC_ROOMS)
    for _, own_rooms in STUDENTS.values():
        room_codes.update(own_rooms)
    inventory = check_inventory(origin, login(origin, "admin"), room_codes)
    print(
        f"PASS admin: {len(room_codes)} rooms, "
        f"{sum(map(len, inventory.values()))} seats, additions enabled"
    )

    slot = (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=2)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    starts_at = slot.isoformat()
    seats_url = "/api/v1/m1/seats/availability?" + urlencode(
        {"start_at": starts_at, "hours": 1}
    )
    accounts = {}
    for name, (department, own_rooms) in STUDENTS.items():
        token = login(origin, name)
        visible_rooms = request(origin, "/api/v1/m1/rooms", token)
        assert {
            room["code"]
            for room in visible_rooms
            if room["access_scope"] == "department"
        } == own_rooms.keys()
        rows = request(origin, seats_url, token)["seats"]
        campus = {
            row["room_code"] for row in rows if row["room_access_scope"] == "campus"
        }
        private = {
            (row["room_code"], row["room_department_id"])
            for row in rows
            if row["room_access_scope"] == "department"
        }
        assert PUBLIC_ROOMS.keys() <= campus
        assert {(code, department) for code in own_rooms} <= private
        assert all(owner == department for _, owner in private)
        for code in (*PUBLIC_ROOMS, *own_rooms):
            assert inventory[code] <= {
                str(row["seat_id"]) for row in rows if row["room_code"] == code
            }, (name, code)
        open_seats = {row["room_code"]: row for row in rows if row["available"]}
        accounts[name] = (
            token,
            open_seats["A-203"],
            open_seats[next(reversed(own_rooms))],
        )

    for name, (token, public, own) in accounts.items():
        foreign = next(
            seat for other, (_, _, seat) in accounts.items() if other != name
        )
        refused = request(
            origin,
            "/api/v1/m1/reservations",
            token,
            method="POST",
            expected=403,
            headers={"Idempotency-Key": str(uuid4())},
            body={"seat_id": foreign["seat_id"], "start_at": starts_at, "hours": 1},
        )
        assert refused["error"]["code"] == "department_restricted"
        reserve_and_cancel(origin, token, public, starts_at)
        reserve_and_cancel(origin, token, own, starts_at)
        print(
            f"PASS {name}: enrolled in {public['room_code']} and {own['room_code']}; "
            f"{foreign['room_code']} denied"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", default="http://127.0.0.1:5211", nargs="?")
    check(parser.parse_args().origin)
