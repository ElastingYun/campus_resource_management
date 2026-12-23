"""Wait for push checks belonging to the exact current main commit."""

import json
import os
import subprocess
import time
from pathlib import Path

REQUIRED = {
    "ci.yml",
    "c-resource-acceptance.yml",
    "c-m3-acceptance.yml",
    "m2-c-v1.yml",
}


def required_workflows():
    paths = {f".github/workflows/{name}" for name in REQUIRED}
    # Also require B's real host tests once the workflow is on this revision.
    host = Path(".github/workflows/b-resource-host.yml")
    if host.is_file():
        paths.add(str(host))
    return paths


def evaluate(runs, sha, current, required):
    if current != sha:
        raise RuntimeError("main changed since this run started")
    latest = {}
    for run in runs:
        if (
            run["head_sha"] != sha
            or run["event"] != "push"
            or run["head_branch"] != "main"
            or run["path"] not in required
        ):
            continue
        path = run["path"]
        if path not in latest or run["id"] > latest[path]["id"]:
            latest[path] = run
    pending = required.difference(latest)
    for path, run in latest.items():
        if run["status"] != "completed":
            pending.add(path)
        elif run["conclusion"] != "success":
            raise RuntimeError(
                f"Blocked by {path} run {run['id']}: {run['conclusion']}"
            )
    return sorted(pending)


def api(path):
    return json.loads(
        subprocess.check_output(
            ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"],
            timeout=30,
            text=True,
        )
    )


def main():
    sha = os.environ["GITHUB_SHA"]
    if (
        os.environ["GITHUB_REF"] != "refs/heads/main"
        or os.environ["GITHUB_EVENT_NAME"] != "push"
    ):
        raise RuntimeError("Only main pushes may deploy")
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != sha:
        raise RuntimeError("Checkout does not match the triggering commit")
    deadline = time.monotonic() + 15 * 60
    while time.monotonic() < deadline:
        response = api(
            f"actions/runs?head_sha={sha}&branch=main&event=push&per_page=100"
        )
        if response["total_count"] > len(response["workflow_runs"]):
            raise RuntimeError("Incomplete workflow history")
        head = api("git/ref/heads/main")["object"]["sha"]
        pending = evaluate(response["workflow_runs"], sha, head, required_workflows())
        if not pending:
            print(f"PASS main checks for {sha}")
            return
        print("Waiting for", ", ".join(pending), flush=True)
        time.sleep(20)
    raise RuntimeError("Timed out waiting for mandatory checks")


if __name__ == "__main__":
    main()
