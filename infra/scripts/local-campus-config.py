"""Provision an isolated local demo after Alembic and the resource seed."""

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import select

from app.common.audit.service import AuditService
from app.common.auth.database import Database
from app.common.auth.domain import utcnow
from app.common.resources.models import Room
from app.config import Settings
from app.database import build_engine
from app.modules.m2_approval.runtime import ComponentRuntime
from app.modules.m2_approval.settings import ComponentConfiguration
from scripts.seed import apply_seeds

STUDENT_PERMISSIONS = frozenset({"m1:reservation:use"})
ADMIN_BASE = frozenset(
    {
        "auth.manage",
        "audit.read",
        "resources.read",
        "resources.manage",
        "resources.create",
        "m1:settings:manage",
        "m1:ops:view",
        "m1:violations:correct",
    }
)
ADMIN_REPAIR = frozenset({"m3.assign", "m3.accept", "m3.supervise"})
MANAGEMENT_SERVICES = frozenset({"m2.submit", "m3.create", "m3.read_own"})
ADMIN_PERMISSIONS = ADMIN_BASE | ADMIN_REPAIR | MANAGEMENT_SERVICES
REVIEW_FIRST = frozenset({"m2.review", "m2.read_all", "review.first"})
REVIEW_SECOND = frozenset({"m2.review", "m2.read_all", "review.second", "m2.revoke"})
ROOM_ADMIN = frozenset({"resources.read", "resources.manage"})


def sync_portal_roles(engine):
    """Apply the new defaults to the original one-account synthetic roles."""
    database = Database(engine_provider=lambda: engine)
    audit = AuditService(database)
    original_student = STUDENT_PERMISSIONS | MANAGEMENT_SERVICES
    changes = (
        ("student", (original_student,), STUDENT_PERMISSIONS),
        ("other-student", (original_student,), STUDENT_PERMISSIONS),
        ("admin", (ADMIN_BASE, ADMIN_BASE | ADMIN_REPAIR), ADMIN_PERMISSIONS),
    )
    updated = 0
    with database.transaction() as conn:
        for name, original, desired in changes:
            role = conn.execute(
                "SELECT permissions FROM c_roles WHERE name=%s FOR UPDATE", (name,)
            ).fetchone()
            if role is None or frozenset(role["permissions"]) not in original:
                continue
            members = conn.execute(
                """SELECT u.id,u.username FROM c_users u
                   JOIN c_user_roles ur ON ur.user_id=u.id WHERE ur.role_name=%s""",
                (name,),
            ).fetchall()
            if len(members) != 1 or members[0]["username"] != name:
                continue
            conn.execute(
                "UPDATE c_roles SET permissions=%s WHERE name=%s",
                (sorted(desired), name),
            )
            audit.record(
                conn,
                actor=None,
                action="auth.demo_portal_access_changed",
                target=str(members[0]["id"]),
                result="SUCCESS",
                now=utcnow(),
                request_id=str(uuid4()),
                before=json.dumps(sorted(role["permissions"])),
                after=json.dumps(sorted(desired)),
            )
            updated += 1
    return updated


def rename_demo_reviewers(auth, audit):
    """Preserve user IDs referenced by existing applications and reviews."""
    with auth.database.transaction() as conn:
        for old, new, permissions in (
            ("reviewer-one", "reviewer1", REVIEW_FIRST),
            ("reviewer-two", "reviewer2", REVIEW_SECOND),
        ):
            row = conn.execute(
                """SELECT u.id, r.permissions FROM c_users u
                   JOIN c_user_roles ur ON ur.user_id=u.id
                   JOIN c_roles r ON r.name=ur.role_name
                   WHERE u.username=%s AND r.name=%s
                     AND NOT EXISTS (SELECT 1 FROM c_users WHERE username=%s)
                     AND 1=(SELECT count(*) FROM c_user_roles WHERE user_id=u.id)
                   FOR UPDATE OF u""",
                (old, old, new),
            ).fetchone()
            if row is None or frozenset(row["permissions"]) != permissions:
                continue
            conn.execute("UPDATE c_users SET username=%s WHERE id=%s", (new, row["id"]))
            audit.record(
                conn,
                actor=None,
                action="auth.demo_account_renamed",
                target=str(row["id"]),
                result="SUCCESS",
                now=utcnow(),
                request_id=str(uuid4()),
                before=old,
                after=new,
            )


def provision_demo_accounts(engine, auth, audit, password):
    seed_root = Path(__file__).resolve().parents[2] / "database" / "campus-demo"
    for applied in apply_seeds(engine, seed_root):
        print(f"applied {applied}")
    sync_portal_roles(engine)
    rename_demo_reviewers(auth, audit)
    with engine.connect() as conn:
        rooms = {
            code: str(room_id)
            for code, room_id in conn.execute(select(Room.code, Room.id))
        }
    room_ids = frozenset(rooms.values())
    accounts = {
        "student": ("cs", STUDENT_PERMISSIONS, frozenset(), False),
        "other-student": ("math", STUDENT_PERMISSIONS, frozenset(), False),
        "studentphysics": ("physics", STUDENT_PERMISSIONS, frozenset(), False),
        "studentlaw": ("law", STUDENT_PERMISSIONS, frozenset(), False),
        "studentliterature": ("literature", STUDENT_PERMISSIONS, frozenset(), False),
        "studentchemistry": ("chemistry", STUDENT_PERMISSIONS, frozenset(), False),
        "reviewer1": ("cs", REVIEW_FIRST, room_ids, False),
        "reviewer2": ("cs", REVIEW_SECOND, room_ids, False),
        "roomadmin1": (
            "cs",
            ROOM_ADMIN,
            frozenset(rooms[id] for id in ("LIB-101", "CS-305")),
            False,
        ),
        "roomadmin2": (
            "physics",
            ROOM_ADMIN,
            frozenset(rooms[id] for id in ("PHYS-201", "LAW-201", "LIT-201")),
            False,
        ),
        "operator": ("cs", {"m1:ops:view", "m1:violations:correct"}, frozenset(), True),
        "dispatcher": (
            "cs",
            {"m3.assign", "m3.create", "m3.read_own", "m3.supervise"},
            room_ids,
            False,
        ),
        "technician": ("cs", {"m3.start"}, room_ids, False),
        "inspector": ("cs", {"m3.accept"}, room_ids, False),
        "terminal": (
            "cs",
            {"m1:checkin_code:view"},
            frozenset({rooms["LIB-101"]}),
            False,
        ),
        "terminal2": (
            "chemistry",
            {"m1:checkin_code:view"},
            frozenset({rooms["CHEM-201"]}),
            False,
        ),
        "admin": ("cs", ADMIN_PERMISSIONS, frozenset(), True),
        "resources-service": ("cs", {"resources.read"}, frozenset(), True),
    }
    with auth.database.transaction() as conn:
        existing = {
            row["username"] for row in conn.execute("SELECT username FROM c_users")
        }
    for name, (department, permissions, scopes, all_rooms) in accounts.items():
        if name not in existing:
            auth.provision_user(
                username=name,
                password=password,
                department_id=department,
                roles={name: frozenset(permissions)},
                room_ids=scopes,
                all_rooms=all_rooms,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync-portal-roles", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    if settings.db_name != "campus_local" or not (settings.db_host or "").startswith(
        "/tmp/campus-local."
    ):
        raise RuntimeError(
            "The local fixture requires its own temporary PostgreSQL instance"
        )
    if args.sync_portal_roles:
        engine = build_engine(settings)
        try:
            print(f"Updated {sync_portal_roles(engine)} built-in demonstration roles.")
        finally:
            engine.dispose()
        return
    work = Path(os.environ["CAMPUS_LOCAL_DIR"])
    policy = {
        "auth": {
            "session_ttl_seconds": 28800,
            "attempt_window_seconds": 300,
            "max_attempts": 60,
        },
        "workflow": {
            "version": "local-campus-v1",
            "campus_policy": True,
            "steps": [
                {"permission": f"review.{step}", "timeout_seconds": 86400}
                for step in ("first", "second")
            ],
            "allow_self_review": False,
            "deadline_inclusive": True,
            "require_rejection_reason": True,
            "allow_revocation": True,
        },
        "submission": {
            "timezone": "Asia/Shanghai",
            "allow_cross_department": False,
            "room_access_policy": "campus_or_own_department",
            "minimum_notice_seconds": 259200,
            "max_notice_seconds": 1209600,
            "time_granularity_seconds": 1800,
            "min_duration_seconds": 3600,
            "max_duration_seconds": 21600,
            "enforce_opening_hours": True,
        },
        "resources": {
            "base_url": os.environ["CAMPUS_LOCAL_HUB_URL"],
            "room_path": "/api/v1/resources/rooms/{room_id}",
            "token_env": "CAMPUS_RESOURCES_SERVICE_TOKEN",
            "timeout_seconds": 2.0,
        },
        "m1": {
            "base_url": os.environ["CAMPUS_LOCAL_M1_URL"],
            "apply_path": "/api/v1/m1/operations/apply",
            "release_path": "/api/v1/m1/operations/release",
            "query_path": "/api/v1/m1/operations/{operation_id}",
            "token_env": "CAMPUS_M1_SERVICE_TOKEN",
            "timeout_seconds": 2.0,
            "lease_seconds": 10.0,
            "retry_delay_seconds": 60.0,
            "max_attempts": 4,
        },
        "access_management": {
            "same_department_only": False,
            "managed_permissions": [
                "m1:reservation:use",
                "m1:checkin_code:view",
                "m1:ops:view",
                "m1:violations:correct",
                "m2.submit",
                "m2.review",
                "m2.read_all",
                "m2.revoke",
                "review.first",
                "review.second",
                "m3.create",
                "m3.read_own",
                "m3.assign",
                "m3.supervise",
                "m3.start",
                "m3.accept",
                "resources.read",
                "resources.manage",
                "resources.create",
            ],
        },
        "scan_interval_seconds": 1.0,
        "operations_per_tick": 10,
    }
    (work / "policy.json").write_text(json.dumps(policy))
    (work / "resources.json").write_text(
        json.dumps(
            {
                "permissions": {
                    "read": "resources.read",
                    "manage": "resources.manage",
                    "create_rooms": "resources.create",
                },
                "room_options_permission": "m2.submit",
                "repair_options_permission": "m3.create",
                "new_room": {
                    "open_time": "08:00:00",
                    "close_time": "22:00:00",
                    "access_scope": "campus",
                    "department_id": None,
                    "enabled": True,
                    "standard_room_names": True,
                },
            }
        )
    )
    application = FastAPI()
    application.state.engine = build_engine(settings)
    runtime = ComponentRuntime(
        application, ComponentConfiguration.model_validate(policy)
    )
    demo = os.environ["CAMPUS_LOCAL_DEMO_PASSWORD"]
    provision_demo_accounts(application.state.engine, runtime.auth, runtime.audit, demo)
    session = runtime.auth.login(
        "resources-service",
        demo,
        client_key="local-resource-host",
        request_id=str(uuid4()),
    )
    (work / "resource-session").write_text(session["access_token"])
    application.state.engine.dispose()


if __name__ == "__main__":
    main()
