"""Create two reproducible revisions in a separate, disposable Git repository."""

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
PATCH = Path("infra/rehearsal/schema-0012.patch")
ADDITIONS = (
    Path("backend/alembic/versions/0012_pending_repair_release.py"),
    Path("infra/release-compatibility.json"),
)
SOURCES = {
    "backend",
    "database",
    "frontend",
    "infra",
    "docs",
    ".github",
    ".gitignore",
    "README.md",
    "AGENTS.md",
    "pyproject.toml",
    "Makefile",
}


def git(path, *args, capture=False):
    if capture:
        return subprocess.check_output(("git", *args), cwd=path)
    subprocess.run(("git", *args), cwd=path, check=True)
    return b""


def prepare():
    work = Path(tempfile.mkdtemp(prefix="campus-rehearsal.", dir="/tmp"))
    repo = work / "repo"
    repo.mkdir()
    files = git(
        PROJECT,
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        capture=True,
    )
    for raw in filter(None, files.decode().split("\0")):
        path = Path(raw)
        origin = PROJECT / path
        if path.parts[0] in SOURCES and origin.is_file() and not origin.is_symlink():
            target = repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, target)
    git(repo, "init", "--quiet")
    git(repo, "apply", "--reverse", PATCH)
    for addition in ADDITIONS:
        target = work / "candidate" / addition
        target.parent.mkdir(parents=True, exist_ok=True)
        (repo / addition).rename(target)
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.name=Campus rehearsal",
        "-c",
        "user.email=rehearsal@campus.test",
        "commit",
        "--quiet",
        "-m",
        "demo: campus baseline before the repair queue migration",
    )
    git(repo, "tag", "v1.0.0-demo")
    print(work)


def stage_candidate(root):
    work = root.resolve()
    if work.parent != Path("/tmp").resolve() or not re.fullmatch(
        r"campus-rehearsal\.[a-zA-Z0-9_]+", work.name
    ):
        raise ValueError("Provide the disposable directory returned by prepare")
    repo = work / "repo"
    git(repo, "diff", "--quiet")
    git(repo, "diff", "--cached", "--quiet")
    git(repo, "apply", PATCH)
    for addition in ADDITIONS:
        shutil.copy2(work / "candidate" / addition, repo / addition)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-candidate", type=Path)
    args = parser.parse_args()
    if args.stage_candidate:
        stage_candidate(args.stage_candidate)
    else:
        prepare()


if __name__ == "__main__":
    main()
