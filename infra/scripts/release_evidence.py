"""Read-only checks for the local Compose images and a proposed application rollback."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ("frontend", "backend")
SCHEMA_QUERY = """
import json
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from app.config import Settings
from app.database import build_engine

head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
with build_engine(Settings()).connect() as db:
    version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
print(json.dumps([head, version]))
"""


def run(*args, env=None):
    return subprocess.check_output(
        args, cwd=ROOT, env=env, text=True, timeout=30
    ).strip()


def verify_tag(tag, commit):
    if not isinstance(tag, str) or not re.fullmatch(
        r"v\d+\.\d+\.\d+(?:-[a-zA-Z0-9.]+)?", tag
    ):
        raise ValueError("Expected a release tag such as v1.0.0-demo")
    if run("git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}") != commit:
        raise ValueError("Release tag no longer matches the recorded commit")


def image_id(service, commit):
    image, revision = run(
        "docker",
        "image",
        "inspect",
        "--format",
        '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}',
        f"campus-{service}:{commit}",
    ).split()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or revision != commit:
        raise ValueError(f"{service} image revision or ID mismatch")
    return image


def capture(project, tag):
    commit = run("git", "rev-parse", "--verify", "HEAD")
    if run(
        "git",
        "status",
        "--porcelain",
        "--",
        "frontend",
        "backend",
        "infra",
        ".dockerignore",
    ):
        raise ValueError("Use a clean checkout for the release build")
    if tag is not None:
        verify_tag(tag, commit)

    def compose(*args):
        return run(
            "docker",
            "compose",
            "--project-name",
            project,
            "-f",
            "infra/compose.yaml",
            "-f",
            "infra/compose.evidence.yaml",
            *args,
            env={**os.environ, "CAMPUS_REVISION": commit},
        )

    images = {}
    for service in SERVICES:
        expected = image_id(service, commit)
        container = compose("ps", "-q", service)
        if not re.fullmatch(r"[a-f0-9]{12,64}", container):
            raise ValueError(f"Expected one running {service} container")
        actual, status, health = run(
            "docker",
            "container",
            "inspect",
            "--format",
            "{{.Image}} {{.State.Status}} {{.State.Health.Status}}",
            container,
        ).split()
        if actual != expected or (status, health) != ("running", "healthy"):
            raise ValueError(f"{service} container image or health mismatch")
        images[service] = actual
    head, schema = json.loads(
        compose("exec", "-T", "backend", "python", "-c", SCHEMA_QUERY)
    )
    if not isinstance(head, str) or not head or schema != head:
        raise ValueError("Database revision differs from the backend migration head")
    return {
        "commit": commit,
        "tag": tag,
        "images": images,
        "healthy": True,
        "schema": schema,
    }


def check_rollback(current, target):
    """Compare a trusted prior successful release record with the live deployment."""
    commit = target["commit"]
    verify_tag(target["tag"], commit)
    if commit == current["commit"]:
        raise ValueError("Rollback must select a different commit")
    if target["healthy"] is not True:
        raise ValueError("Target was not healthy")
    for service in SERVICES:
        if image_id(service, commit) != target["images"][service]:
            raise ValueError(
                f"Retained {service} image differs from the release record"
            )
    previous, live = target["schema"], current["schema"]
    if not isinstance(previous, str) or not previous:
        raise ValueError("Missing target schema")
    if previous != live:
        # Trust the deployed commit, never a locally edited compatibility list.
        policy = json.loads(
            run("git", "show", current["commit"] + ":infra/release-compatibility.json")
        )
        allowed = policy.get(live)
        if not isinstance(allowed, list) or previous not in allowed:
            raise ValueError(
                f"Application {previous} is incompatible with database {live}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Compose project name")
    parser.add_argument("--tag", help="Existing release tag of the current checkout")
    parser.add_argument(
        "--rollback-to", type=Path, help="Prior tagged evidence, preflight only"
    )
    args = parser.parse_args()
    try:
        current = capture(args.project, args.tag)
        if args.rollback_to:
            target = json.loads(args.rollback_to.read_text())
            check_rollback(current, target)
            print(
                json.dumps(
                    {"preflight": "passed", "from": current, "to": target["tag"]}
                )
            )
        else:
            print(json.dumps(current, indent=2))
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
    ) as e:
        parser.exit(1, f"Release verification failed: {e}\n")


if __name__ == "__main__":
    main()
