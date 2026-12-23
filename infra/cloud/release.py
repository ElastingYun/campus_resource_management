"""Trusted operator tool. Install separately, never execute from a candidate tree."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

BASE = Path("/opt/campus-d06")
RELEASES = BASE / "releases"
HISTORY = BASE / "history"
EVENTS = HISTORY / "events.jsonl"
DEMO = "campus-d06-demo"
TEST = "campus-d06"
HTTP = build_opener(ProxyHandler({}))


def record(action, **fields):
    event = {
        "time": datetime.now().astimezone().isoformat(),
        "action": action,
        **fields,
    }
    with EVENTS.open("a") as log:
        log.write(json.dumps(event) + "\n")
        log.flush()
        os.fsync(log.fileno())
    print(json.dumps(event), flush=True)


def directory(name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,79}", name):
        raise ValueError("Invalid version name")
    path = RELEASES / name
    if not path.is_dir() or path.is_symlink():
        raise ValueError("Release directory missing or linked")
    return path


def digest(tree):
    checksum = hashlib.sha256()
    for path in sorted(tree.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Only plain files and directories are allowed")
        if path.is_file():
            checksum.update(str(path.relative_to(tree)).encode() + b"\0")
            checksum.update(hashlib.sha256(path.read_bytes()).digest())
    return checksum.hexdigest()


def inspect(name, *, register=False):
    tree = directory(name)
    manifest = json.loads((tree / "release.json").read_text())
    if not re.fullmatch("[a-f0-9]{40}", manifest["commit"]):
        raise ValueError("Expected full commit")
    for file in ("frontend/dist/index.html", "infra/scripts/run-local-campus.sh"):
        if not (tree / file).is_file():
            raise ValueError(f"Missing {file}")
    seal = HISTORY / (name + ".json")
    entry = {"manifest": manifest, "sha256": digest(tree)}
    if register and not seal.exists():
        with seal.open("x") as out:
            json.dump(entry, out)
        record("retained", name=name, **entry)
    if json.loads(seal.read_text()) != entry:
        raise ValueError("Retained version changed")
    return manifest


def approval(action, tag):
    phrase = f"{action} {tag}"
    if (
        not sys.stdin.isatty()
        or input(f"Demo only. Enter {phrase} to approve: ").strip() != phrase
    ):
        raise RuntimeError("No interactive approval")


def compatible(active, live, target):
    if target == live:
        return True
    policy = directory(active) / "infra/release-compatibility.json"
    allowed = json.loads(policy.read_text()).get(live, []) if policy.exists() else []
    return isinstance(allowed, list) and target in allowed


def probe(unit, path):
    port = {DEMO: 15241, TEST: 15231}[unit]
    with HTTP.open(f"http://127.0.0.1:{port}/{path}", timeout=4) as response:
        return json.load(response)


def verify(unit, manifest, schema=None):
    data = probe(unit, "version")
    env = "d06-rehearsal" if unit == DEMO else "d06-staging"
    tag = manifest.get("tag", manifest["commit"][:12])
    if (data.get("environment"), data.get("commit"), data.get("version")) != (
        env,
        manifest["commit"],
        tag,
    ):
        raise ValueError("Wrong running version or environment")
    if schema and data.get("database_schema") != schema:
        raise ValueError("Unexpected database revision")
    health = probe(unit, "health/ready")
    if health.get("status") != "ready" or health.get("database") != "connected":
        raise ValueError("Readiness failed")
    return data["database_schema"]


def activate(unit, name, manifest, schema, keep):
    link = BASE / ("demo-current" if unit == DEMO else "current")
    subprocess.run(["systemctl", "stop", unit], check=True, timeout=105)
    candidate = BASE / (unit + ".next")
    candidate.unlink(missing_ok=True)
    candidate.symlink_to(directory(name))
    candidate.replace(link)
    if unit == DEMO:
        settings = f"CAMPUS_RELEASE_TAG={name}\n"
        if keep:
            settings += (
                f"CAMPUS_LOCAL_MIGRATION=keep\nCAMPUS_LOCAL_EXPECTED_SCHEMA={schema}\n"
            )
        (BASE / "operations/demo.env").write_text(settings)
    subprocess.run(["systemctl", "start", unit], check=True, timeout=60)
    for _ in range(90):
        try:
            return verify(unit, manifest, schema)
        except (URLError, TimeoutError, ValueError, KeyError):
            time.sleep(1)
    raise RuntimeError("New service failed readiness")


def switch(unit, action, name):
    if unit not in (DEMO, TEST):
        raise ValueError("Unknown service")
    target = inspect(name)
    link = BASE / ("demo-current" if unit == DEMO else "current")
    old = link.resolve(strict=True).name if link.is_symlink() else None
    if name == old:
        raise ValueError("Already active")
    previous = inspect(old) if old else None
    live = verify(unit, previous) if previous else None
    goal = target["artifact_schema"]
    rollback = action == "rollback"
    if unit == DEMO:
        if action not in ("release", "rollback") or target.get("tag") != name:
            raise ValueError("Demo requires a retained tag")
        if rollback:
            seen = any(
                row.get("unit") == DEMO
                and row["action"] == "release"
                and row["name"] == name
                for row in map(json.loads, EVENTS.read_text().splitlines())
            )
            if not old or not seen or not compatible(old, live, goal):
                raise ValueError("Unreleased target or incompatible rollback")
        elif live and not compatible(name, goal, live):
            raise ValueError("Upgrade lacks rollback compatibility")
        approval(action, name)
    elif action != "update" or not old or goal != live or target.get("tag"):
        raise ValueError(
            "Automatic changes require the same schema and a live test site"
        )
    record(
        "approved" if unit == DEMO else "starting",
        unit=unit,
        name=name,
        operation=action,
        previous=old,
        before=live,
    )
    try:
        after = activate(unit, name, target, live if rollback else goal, rollback)
    except Exception:
        record("failed", unit=unit, name=name)
        if previous:
            # Keep the DB at the actual revision. A failed upgrade may have migrated it.
            for revision in dict.fromkeys([goal, live] if not rollback else [live]):
                try:
                    activate(unit, old, previous, revision, True)
                except (RuntimeError, subprocess.SubprocessError):
                    continue
                record("restored", unit=unit, name=old, schema=revision)
                break
            else:
                record("recovery-required", unit=unit, name=old)
        raise
    record(
        action,
        unit=unit,
        name=name,
        previous=old,
        commit=target["commit"],
        before=live,
        after=after,
    )


def lock():
    if shutil.disk_usage(BASE).free < 2 * 1024**3:
        raise RuntimeError("Insufficient free space")
    stream = (HISTORY / "release.lock").open("a")
    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return stream


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["register", "check", "release", "rollback"])
    parser.add_argument("name")
    args = parser.parse_args()
    os.umask(0o077)
    with lock():
        if args.action in ("register", "check"):
            print(json.dumps(inspect(args.name, register=args.action == "register")))
        else:
            switch(DEMO, args.action, args.name)


if __name__ == "__main__":
    main()
