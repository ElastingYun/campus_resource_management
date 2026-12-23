"""Poll the fixed public upstream. Never consume credentials or PR build artifacts."""

import grp
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

if __package__:
    from infra.cloud import release
    from infra.scripts.staging_gate import REQUIRED, evaluate
else:
    # Installed operations directory is root-owned. Never import from current/.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import release
    from staging_gate import REQUIRED, evaluate

API = "https://api.github.com/repos/ElastingYun/campus_resource_management"
BUILDER = "d06build"


class NotReady(RuntimeError):
    """A known gate prevented deployment. Never turn it into a successful release."""


def api(path):
    request = Request(f"{API}/{path}", headers={"User-Agent": "campus-d06-staging"})
    with urlopen(request, timeout=20) as reply:
        if reply.geturl() != request.full_url:
            raise RuntimeError("Unexpected upstream redirect")
        return json.load(reply)


def head():
    sha = api("git/ref/heads/main")["object"]["sha"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid commit")
    return sha


def require_green(sha):
    checks = api(f"actions/runs?head_sha={sha}&branch=main&event=push&per_page=100")
    runs = checks["workflow_runs"]
    if checks["total_count"] != len(runs):
        raise RuntimeError("Incomplete check history")
    required = {f".github/workflows/{n}" for n in REQUIRED | {"d06-staging.yml"}}
    tree = api(f"git/trees/{sha}?recursive=1")
    if tree["truncated"]:
        raise RuntimeError("Incomplete source inventory")
    host = ".github/workflows/b-resource-host.yml"
    if any(file["path"] == host for file in tree["tree"]):
        required.add(host)
    current = head()
    try:
        pending = evaluate(runs, sha, current, required)
    except RuntimeError as error:
        raise NotReady(str(error)) from error
    if pending:
        raise NotReady(f"Missing or pending checks: {pending}")


def build(folder, sha):
    account = pwd.getpwnam(BUILDER)
    os.chown(folder, account.pw_uid, account.pw_gid)
    command = [
        "systemd-run",
        "--wait",
        "--pipe",
        "--collect",
        "--quiet",
        "-p",
        f"User={BUILDER}",
        "-p",
        f"WorkingDirectory={folder}",
        "-p",
        "ProtectSystem=strict",
        "-p",
        "ProtectHome=true",
        "-p",
        f"ReadWritePaths={folder}",
        "-p",
        "PrivateTmp=true",
        "-p",
        "NoNewPrivileges=true",
        "-p",
        "CPUQuota=80%",
        "-p",
        "MemoryMax=1400M",
        "-p",
        "RuntimeMaxSec=480",
        "/bin/bash",
        "-s",
        "--",
        sha,
    ]
    script = Path(__file__).with_name("build-candidate.sh")
    with script.open("rb") as stream:
        subprocess.run(command, stdin=stream, check=True, timeout=510)


def validate(previous, tree):
    if tree.is_symlink() or not tree.is_dir():
        raise ValueError("Missing candidate")
    release.digest(tree)
    for key in ("backend/alembic", "database"):
        if release.digest(previous / key) != release.digest(tree / key):
            raise RuntimeError(f"Manual migration review required: {key}")
    for key in ("backend/requirements-dev.txt", "backend/requirements.txt"):
        if (previous / key).read_bytes() != (tree / key).read_bytes():
            raise RuntimeError(f"Manual dependency review required: {key}")
    if not (tree / "frontend/dist/index.html").is_file():
        raise RuntimeError("Missing frontend")


def retain(sha, schema, previous):
    name = "main-" + sha
    destination = release.RELEASES / name
    if not destination.exists():
        with tempfile.TemporaryDirectory(
            prefix="d06-build-", dir="/var/lib/campus-d06-builds"
        ) as work:
            build(Path(work), sha)
            tree = Path(work) / "candidate"
            validate(previous, tree)
            with tempfile.TemporaryDirectory(dir=release.RELEASES) as private:
                stage = Path(private) / "ready"
                shutil.copytree(tree, stage, symlinks=True)
                validate(previous, stage)
                (stage / "release.json").write_text(
                    json.dumps(
                        {
                            "commit": sha,
                            "artifact_schema": schema,
                        }
                    )
                )
                group = grp.getgrnam("campusd06").gr_gid
                for path in [stage, *stage.rglob("*")]:
                    os.chown(path, 0, group)
                    path.chmod(0o750 if path.is_dir() else 0o640)
                stage.rename(destination)
        release.inspect(name, register=True)
    item = release.inspect(name)
    if item["commit"] != sha or item["artifact_schema"] != schema:
        raise RuntimeError("Retained metadata mismatch")
    validate(previous, destination)
    return name


def update():
    previous = (release.BASE / "current").resolve(strict=True)
    manifest = release.inspect(previous.name)
    schema = release.verify(release.TEST, manifest)
    sha = head()
    if sha == manifest["commit"]:
        print(f"Already running {sha}")
        return
    print(f"Checking main {sha}", flush=True)
    require_green(sha)
    target = retain(sha, schema, previous)
    require_green(sha)
    release.switch(release.TEST, "update", target)


if __name__ == "__main__":
    os.umask(0o077)
    with release.lock():
        try:
            update()
        except NotReady as reason:
            release.record("blocked", unit=release.TEST, reason=str(reason))
            sys.exit(3)
