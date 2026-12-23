"""Deploy an exact Git snapshot to a disposable loopback-only campus environment."""

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[2]
PORTS = {"WEB": 15231, "HUB": 18310, "M1": 18311, "MAIL": 18312, "SMTP": 18313}
HTTP = build_opener(ProxyHandler({}))


def origin(service):
    return f"http://127.0.0.1:{PORTS[service]}"


def preflight():
    # Reserve the entire set before starting anything. Never evict a listener.
    with ExitStack() as stack:
        for name, port in PORTS.items():
            sock = stack.enter_context(socket.socket())
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                raise RuntimeError(f"{name} loopback port {port} unavailable") from exc


def environment():
    # No inherited application, database, SMTP, proxy or deployment settings.
    keep = (
        "PATH",
        "HOME",
        "LANG",
        "UV_CACHE_DIR",
        "UV_NATIVE_TLS",
        "UV_OFFLINE",
        "npm_config_offline",
        "PLAYWRIGHT_BROWSERS_PATH",
        "CI",
    )
    env = {key: os.environ[key] for key in keep if key in os.environ}
    for name, port in PORTS.items():
        env[f"CAMPUS_LOCAL_{name}_PORT"] = str(port)
    env.update(
        CAMPUS_LOCAL_HUB_URL=origin("HUB"),
        CAMPUS_LOCAL_M1_URL=origin("M1"),
        CAMPUS_LOCAL_INBOX_URL=origin("MAIL"),
        CAMPUS_M2_LIVE_ORIGIN=origin("WEB"),
        CAMPUS_LOCAL_ACCEPTANCE="1",
        CAMPUS_LOCAL_VERIFY_ROOM_CHANGES="1",
        CAMPUS_RELEASE_ENVIRONMENT="isolated-test",
        VITE_CAMPUS_LOCAL_SYSTEM="1",
        NO_PROXY="127.0.0.1,localhost",
    )
    return env


def build(folder, env):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True
    ).strip()
    archive = folder / "source.tar"
    subprocess.run(
        ["git", "archive", "--output", archive, commit], cwd=ROOT, check=True
    )
    tree = folder / "source"
    with tarfile.open(archive) as snapshot:
        snapshot.extractall(tree, filter="data")
    for command in (["npm", "ci", "--no-audit", "--no-fund"], ["npm", "run", "build"]):
        subprocess.run(command, cwd=tree / "frontend", env=env, check=True, timeout=300)
    record = {"commit": commit, "run_id": secrets.token_hex(12)}
    (tree / "release.json").write_text(json.dumps(record))
    return tree, record


def read(service, path):
    with HTTP.open(origin(service) + path, timeout=3) as response:
        return json.load(response)


def verify_identity(record, version):
    expected = {
        **record,
        "environment": "isolated-test",
        "version": record["commit"][:12],
    }
    if any(version.get(key) != value for key, value in expected.items()):
        raise RuntimeError(
            "Unexpected deployment identity, refusing to send test writes"
        )
    if not version.get("database_schema"):
        raise RuntimeError("Database schema missing")


def wait_ready(process, record):
    deadline = time.monotonic() + 180
    while process.poll() is None and time.monotonic() < deadline:
        try:
            version = read("WEB", "/version")
            verify_identity(record, version)
            for service in ("HUB", "M1", "WEB"):
                health = read(service, "/health/ready")
                if (
                    health.get("status") != "ready"
                    or health.get("database") != "connected"
                ):
                    break
            else:
                read("MAIL", "/api/messages")
                print(json.dumps(version), flush=True)
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError("Isolated campus failed to become ready")


def deploy(tree, env, record, browser):
    preflight()
    launcher = subprocess.Popen(
        ["bash", "infra/scripts/run-local-campus.sh"],
        cwd=tree,
        env=env,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_ready(launcher, record)
        if launcher.poll() is not None:
            raise RuntimeError("Campus exited before acceptance")
        subprocess.run(
            ["python3", "infra/scripts/verify-local-campus.py"],
            cwd=tree,
            env=env,
            check=True,
            timeout=300,
        )
        if browser:
            subprocess.run(
                ["npm", "run", "test:e2e", "--", "local-campus.spec.ts"],
                cwd=tree / "frontend",
                env={**env, "CAMPUS_LOCAL_CHROME_CHANNEL": "chrome"},
                check=True,
                timeout=210,
            )
        verify_identity(record, read("WEB", "/version"))

    finally:
        # The launcher owns its temporary PG instance and stops it in its EXIT trap.
        if launcher.poll() is None:
            launcher.terminate()
        if launcher.wait(timeout=60) != 0 and not sys.exc_info()[0]:
            raise RuntimeError("Isolated launcher exited abnormally")
    print("PASS isolated full-stack deployment and shutdown", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser", action="store_true", help="Run installed Chrome tests"
    )
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Use a non-root account on a disposable worker")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, on_term)
    preflight()
    env = environment()
    with tempfile.TemporaryDirectory(prefix="campus-stage-") as folder:
        tree, record = build(Path(folder), env)
        deploy(tree, env, record, args.browser)


def on_term(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    main()
