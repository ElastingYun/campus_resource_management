"""Build tested Git revisions and exercise deployment on isolated loopback instances."""

import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

REPO = Path(__file__).resolve().parents[2]
PORTS = {
    "test": (5211, 18110, 18111, 8211, 18211),
    "production-rehearsal": (5212, 18120, 18121, 8212, 18212),
}
NODE = ("npm", "exec", "--yes", "--package=node@22", "--", "npm")


def run(*command, cwd=REPO, env=None, quiet=False):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE if quiet else None,
    ).stdout


def git(*command):
    return run("git", *command, quiet=True).strip()


def read(path):
    return json.loads(path.read_text()) if path.is_file() else None


def write(path, value):
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def get(url):
    with urlopen(url, timeout=3) as response:
        return json.load(response)


def verify_build(tree, scratch):
    if not any((tree / "database" / "seeds").glob("*.sql")):
        raise RuntimeError(
            "The committed snapshot is missing the demonstration seed SQL"
        )
    env = os.environ.copy()
    env.pop("VITE_CAMPUS_LOCAL_SYSTEM", None)
    print("[build] npm ci, frontend tests and production assets", flush=True)
    for args in [("ci",), ("test",)]:
        run(*NODE, *args, cwd=tree / "frontend", env=env)
    run(
        *NODE,
        "run",
        "build",
        cwd=tree / "frontend",
        env={**env, "VITE_CAMPUS_LOCAL_SYSTEM": "1"},
    )
    print("[test] backend against throwaway PostgreSQL", flush=True)
    password = os.urandom(24).hex()
    socket = tempfile.TemporaryDirectory(prefix="campus-ci.", dir="/tmp")
    pg_dir = scratch / "pg"
    pwfile = scratch / "password"
    pwfile.write_text(password + "\n")
    env.update(
        CAMPUS_DB_HOST=socket.name,
        CAMPUS_DB_PORT="55432",
        CAMPUS_DB_NAME="campus_ci",
        CAMPUS_DB_USER="campus_ci",
        CAMPUS_DB_PASSWORD=password,
        CAMPUS_TEST_POSTGRES="1",
        CAMPUS_C_ENABLED="false",
    )
    run(
        "initdb",
        "-D",
        pg_dir,
        "-U",
        "campus_ci",
        "-A",
        "scram-sha-256",
        "--pwfile",
        pwfile,
        "--no-locale",
        "-E",
        "UTF8",
        quiet=True,
    )
    run(
        "pg_ctl",
        "-D",
        pg_dir,
        "-l",
        scratch / "pg.log",
        "-o",
        f"-h '' -k {socket.name} -p 55432",
        "-w",
        "start",
        quiet=True,
    )
    try:
        run(
            "createdb",
            "-h",
            socket.name,
            "-p",
            "55432",
            "-U",
            "campus_ci",
            "campus_ci",
            env={**env, "PGPASSWORD": password},
        )
        run("uv", "venv", "--python", "3.13", scratch / "venv")
        python = scratch / "venv" / "bin" / "python"
        backend = tree / "backend"
        run(
            "uv",
            "pip",
            "install",
            "--quiet",
            "--python",
            python,
            "-r",
            "requirements-dev.txt",
            cwd=backend,
        )
        run(python, "-m", "ruff", "check", ".", cwd=backend)
        for _ in range(2):
            run(python, "-m", "alembic", "upgrade", "head", cwd=backend, env=env)
        run(python, "-m", "pytest", "-q", "--tb=short", cwd=backend, env=env)
        return run(
            "psql",
            "-h",
            socket.name,
            "-p",
            "55432",
            "-U",
            "campus_ci",
            "-d",
            "campus_ci",
            "-Atqc",
            "SELECT version_num FROM alembic_version",
            env={**env, "PGPASSWORD": password},
            quiet=True,
        ).strip()
    finally:
        run("pg_ctl", "-D", pg_dir, "-m", "fast", "-w", "stop", quiet=True)
        socket.cleanup()


def build(base, revision):
    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}")
    destination = base / "releases" / commit
    if (destination / "release.json").is_file():
        print(f"[build] reuse tested artifact {commit}", flush=True)
        return destination
    with tempfile.TemporaryDirectory(prefix="build-", dir=base) as folder:
        scratch = Path(folder)
        archive = scratch / "source.tar"
        run("git", "archive", "--format=tar", "-o", archive, commit)
        tree = scratch / "source"
        tree.mkdir()
        with tarfile.open(archive) as source:
            source.extractall(tree, filter="data")
        schema = verify_build(tree, scratch)
        write(tree / "release.json", {"commit": commit, "artifact_schema": schema})
        shutil.rmtree(tree / "frontend" / "node_modules")
        destination.parent.mkdir(exist_ok=True)
        tree.rename(destination)
    print(f"[build] candidate {commit}, schema {schema}", flush=True)
    return destination


def address(stage):
    return f"http://127.0.0.1:{PORTS[stage][0]}"


def probe(stage):
    return get(address(stage) + "/version")


def running(pid, launcher):
    process = subprocess.run(
        ("ps", "-p", str(pid), "-o", "stat=", "-o", "command="),
        text=True,
        stdout=subprocess.PIPE,
        check=False,
    )
    line = process.stdout.strip()
    return bool(line and not line.startswith("Z") and str(launcher) in line)


def stop(state):
    if not state:
        return
    pid, launcher = state["pid"], state["launcher"]
    if running(pid, launcher):
        os.kill(pid, signal.SIGTERM)
        for _ in range(120):
            if not running(pid, launcher):
                return
            time.sleep(0.25)
        raise RuntimeError("Previous local release did not stop cleanly")


def start(directory, stage, artifact, tag, keep_schema=None):
    scope = PORTS[stage]
    keys = ("WEB", "HUB", "M1", "MAIL", "SMTP")
    env = {
        **os.environ,
        **{
            f"CAMPUS_LOCAL_{key}_PORT": str(port)
            for key, port in zip(keys, scope, strict=True)
        },
        "CAMPUS_LOCAL_DATA_DIR": str(directory / "data"),
        "CAMPUS_RELEASE_TAG": tag,
        "CAMPUS_RELEASE_ENVIRONMENT": stage,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env["CAMPUS_LOCAL_MIGRATION"] = "keep" if keep_schema else "upgrade"
    if keep_schema:
        env["CAMPUS_LOCAL_EXPECTED_SCHEMA"] = keep_schema
    launcher = artifact / "infra/scripts/run-local-campus.sh"
    log_path = directory / "service.log"
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            ("bash", launcher),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    state = {
        "pid": process.pid,
        "launcher": str(launcher),
        "artifact": artifact.name,
        "tag": tag,
    }
    for _ in range(200):
        if process.poll() is not None:
            break
        try:
            result = probe(stage)
            if (result["commit"], result["version"], result["environment"]) == (
                artifact.name,
                tag,
                stage,
            ):
                get(address(stage) + "/health/ready")
                return {**state, **result}
        except (URLError, TimeoutError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    stop(state)
    raise RuntimeError(f"Release did not become ready. See {log_path}")


def deploy(base, stage, artifact, tag, *, rollback=False):
    directory = base / stage
    directory.mkdir(exist_ok=True)
    state_file = directory / "current.json"
    previous = read(state_file)
    manifest = read(artifact / "release.json")
    prior_schema = previous["database_schema"] if previous else None
    if rollback:
        if not previous or previous["artifact"] == artifact.name:
            raise RuntimeError(
                "Rollback requires a running release and a different target tag"
            )
        allowed = (
            read(
                artifact.parent
                / previous["artifact"]
                / "infra/release-compatibility.json"
            )
            or {}
        )
        if prior_schema != manifest["artifact_schema"] and (
            manifest["artifact_schema"] not in allowed.get(prior_schema, [])
        ):
            raise RuntimeError(
                "This artifact has no recorded compatibility with the current schema"
            )
    print(
        f"[deploy] {stage}: {previous['tag'] if previous else 'empty'} -> {tag}",
        flush=True,
    )
    stop(previous)
    try:
        state = start(
            directory, stage, artifact, tag, prior_schema if rollback else None
        )
    except RuntimeError:
        if previous:
            earlier = artifact.parent / previous["artifact"]
            newer_schema = manifest["artifact_schema"]
            compatible = read(artifact / "infra/release-compatibility.json") or {}
            recoverable = {prior_schema}
            if prior_schema in compatible.get(newer_schema, []):
                recoverable.add(newer_schema)
            for schema in sorted(recoverable, reverse=True):
                try:
                    restored = start(directory, stage, earlier, previous["tag"], schema)
                except RuntimeError:
                    continue
                write(state_file, restored)
                print(
                    f"[deploy] restored {restored['version']} on schema {schema}",
                    flush=True,
                )
                break
        raise
    write(state_file, state)
    evidence = {
        "time": datetime.now(UTC).isoformat(),
        "action": "rollback" if rollback else "deploy",
        "tag": tag,
        "commit": manifest["commit"],
        "before_schema": prior_schema,
        "after_schema": state["database_schema"],
    }
    with (directory / "history.jsonl").open("a") as log:
        log.write(json.dumps(evidence) + "\n")
    print(json.dumps(evidence), flush=True)
    return state


def release(base, tag, *, rollback):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.]+)?", tag):
        raise RuntimeError("Use a Git release tag in the form v1.0.0 or v1.0.0-demo")
    commit = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
    artifact = base / "releases" / commit
    tested = read(base / "test" / "current.json")
    if not (artifact / "release.json").is_file() or (
        not rollback and (not tested or tested["artifact"] != commit)
    ):
        raise RuntimeError(
            "The selected Git tag needs a tested artifact in the test environment"
        )
    if (
        not os.isatty(0)
        or input(f"Loopback production rehearsal. Type {tag} to approve: ").strip()
        != tag
    ):
        raise RuntimeError("Interactive release approval was not granted")
    return deploy(base, "production-rehearsal", artifact, tag, rollback=rollback)


def install_hook(base):
    hook = Path(
        git("rev-parse", "--path-format=absolute", "--git-path", "hooks/post-commit")
    )
    if git("config", "--get", "--default", "", "core.hooksPath"):
        raise RuntimeError("A custom hooks path is already configured")
    if hook.exists():
        raise RuntimeError(f"An existing hook was found at {hook}")
    command = shlex.join(
        ["python3", str(Path(__file__).resolve()), "--state", str(base), "pipeline"]
    )
    hook.parent.mkdir(parents=True, exist_ok=True)
    with hook.open("x") as file:
        file.write("#!/bin/sh\nexec " + command + "\n")
    hook.chmod(0o700)
    print(f"[trigger] post-commit -> build, test and deploy to {base / 'test'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--state", type=Path, required=True, help="dedicated local deployment directory"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    pipeline = sub.add_parser("pipeline")
    pipeline.add_argument("revision", nargs="?", default="HEAD")
    for name in ("release", "rollback"):
        sub.add_parser(name).add_argument("tag")
    sub.add_parser("status")
    sub.add_parser("stop")
    sub.add_parser("install-hook")
    args = parser.parse_args()
    os.umask(0o077)
    base = args.state.resolve()
    base.mkdir(parents=True, exist_ok=True)
    with (base / "delivery.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "install-hook":
            install_hook(base)
        elif args.command == "pipeline":
            artifact = build(base, args.revision)
            deploy(base, "test", artifact, artifact.name[:12])
        elif args.command in ("release", "rollback"):
            release(base, args.tag, rollback=args.command == "rollback")
        else:
            for stage in PORTS:
                state_file = base / stage / "current.json"
                state = read(state_file)
                if state and args.command == "stop":
                    stop(state)
                elif state:
                    status = (
                        probe(stage)
                        if running(state["pid"], state["launcher"])
                        else "stopped"
                    )
                    print(stage, json.dumps(status), flush=True)


if __name__ == "__main__":
    main()
