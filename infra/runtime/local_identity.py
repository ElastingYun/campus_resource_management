"""Scoped campus account administration enabled only by the local host."""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.common.auth.domain import Principal, ServiceError, utcnow

Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")]
RoomId = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,18}$")]


class StaffRole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    permissions: list[str] = Field(min_length=1, max_length=50)


class CampusAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: Name
    password: SecretStr = Field(min_length=12, max_length=128)
    department_id: Name
    role_names: list[Name] = Field(min_length=1, max_length=30)
    room_ids: list[RoomId] = Field(default_factory=list, max_length=100)
    all_rooms: bool = Field(default=False, strict=True)


def identity_router(current, runtime):
    router = APIRouter(prefix="/api/v1/local/access")
    Actor = Annotated[Principal, Depends(current)]
    permitted = runtime.auth.managed_permissions

    def authorize(principal):
        principal.require("auth.manage")
        if not principal.all_rooms or not permitted:
            raise ServiceError(403, "FORBIDDEN", "需要校园级账号管理权限")

    @router.get("")
    def overview(principal: Actor):
        authorize(principal)
        with runtime.database.transaction() as conn:
            roles = conn.execute(
                "SELECT name,permissions FROM c_roles ORDER BY name"
            ).fetchall()
            users = conn.execute(
                """SELECT u.id,u.username,u.department_id,u.room_ids,u.all_rooms,u.enabled,
                          ARRAY(SELECT role_name FROM c_user_roles WHERE user_id=u.id
                                ORDER BY role_name) AS role_names
                   FROM c_users u WHERE username<>'resources-service' ORDER BY username LIMIT 250"""
            ).fetchall()
        return {
            "permissions": sorted(permitted),
            "users": users,
            "roles": [row for row in roles if set(row["permissions"]) <= permitted],
        }

    @router.post("/roles", status_code=201)
    def create_role(body: StaffRole, request: Request, principal: Actor):
        authorize(principal)
        permissions = sorted(set(body.permissions))
        if not set(permissions) <= permitted:
            raise ServiceError(
                422, "INVALID_PERMISSIONS", "包含不可由校园管理员委派的权限"
            )
        with runtime.database.transaction() as conn:
            row = conn.execute(
                """INSERT INTO c_roles(name,permissions) VALUES (%s,%s)
                   ON CONFLICT DO NOTHING RETURNING name,permissions""",
                (body.name, permissions),
            ).fetchone()
            if row is None:
                raise ServiceError(409, "ROLE_EXISTS", "角色名称已存在")
            runtime.audit.record(
                conn,
                actor=principal.subject_id,
                action="auth.role_created",
                target=body.name,
                result="SUCCESS",
                now=utcnow(),
                request_id=request.state.request_id,
            )
        return row

    @router.post("/users", status_code=201)
    def create_account(body: CampusAccount, request: Request, principal: Actor):
        authorize(principal)
        role_names = sorted(set(body.role_names))
        for room_id in body.room_ids:
            try:
                runtime.resources.get_room(room_id)
            except ServiceError as error:
                if error.status != 404:
                    raise
                raise ServiceError(422, "INVALID_ROOM", "所选教室不存在") from error
        password_hash = runtime.auth.hasher.hash(body.password.get_secret_value())
        user_id = uuid4()
        with runtime.database.transaction() as conn:
            roles = conn.execute(
                "SELECT name,permissions FROM c_roles WHERE name=ANY(%s)", (role_names,)
            ).fetchall()
            if {row["name"] for row in roles} != set(role_names) or any(
                not set(row["permissions"]) <= permitted for row in roles
            ):
                raise ServiceError(422, "UNKNOWN_ROLE", "所选角色不可由该管理员委派")
            row = conn.execute(
                """INSERT INTO c_users (id,username,password_hash,department_id,room_ids,all_rooms)
                   VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
                (
                    user_id,
                    body.username,
                    password_hash,
                    body.department_id,
                    sorted(set(body.room_ids)),
                    body.all_rooms,
                ),
            ).fetchone()
            if row is None:
                raise ServiceError(409, "USER_EXISTS", "账号已存在")
            for role in role_names:
                conn.execute("INSERT INTO c_user_roles VALUES (%s,%s)", (user_id, role))
            runtime.audit.record(
                conn,
                actor=principal.subject_id,
                action="auth.user_created",
                target=str(user_id),
                result="SUCCESS",
                now=utcnow(),
                request_id=request.state.request_id,
            )
        return {"id": str(user_id)}

    return router
