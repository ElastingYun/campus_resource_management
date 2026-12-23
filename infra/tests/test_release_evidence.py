"""Use real local Git tags and stand in only for Docker CLI responses."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infra.scripts import release_evidence as evidence


class ReleaseEvidenceTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Demo",
                "-c",
                "user.email=demo@example.test",
                *args,
            ],
            cwd=self.root,
            text=True,
        ).strip()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q")
        self.git("commit", "--allow-empty", "-qm", "previous")
        self.git("tag", "v1.0.0")
        self.old = self.git("rev-parse", "HEAD")
        policy = self.root / "infra/release-compatibility.json"
        policy.parent.mkdir()
        policy.write_text(json.dumps({"0012": ["0011"]}))
        self.git("add", "infra")
        self.git("commit", "-qm", "current")
        self.git("tag", "-a", "v1.1.0", "-m", "current")
        self.new = self.git("rev-parse", "HEAD")
        self.images = {
            "frontend": "sha256:" + "a" * 64,
            "backend": "sha256:" + "b" * 64,
        }
        self.target = {
            "tag": "v1.0.0",
            "commit": self.old,
            "healthy": True,
            "schema": "0011",
            "images": self.images.copy(),
        }
        self.health = "healthy"
        self.schema = ["0012", "0012"]
        self.label = None
        self.running = self.images.copy()
        self.enterContext(patch.object(evidence, "ROOT", self.root))
        self.command = evidence.run
        self.enterContext(patch.object(evidence, "run", side_effect=self.cli))

    def cli(self, *args, env=None):
        if args[0] == "git":
            return self.command(*args)
        self.assertEqual(args[0], "docker")
        if args[1] == "compose":
            self.assertEqual(env["CAMPUS_REVISION"], self.new)
            self.assertIn("infra/compose.evidence.yaml", args)
            if args[-3:-1] == ("ps", "-q"):
                return ("1" if args[-1] == "frontend" else "2") * 64
            self.assertIn("exec", args)
            return json.dumps(self.schema)
        if args[1:3] == ("container", "inspect"):
            service = "frontend" if args[-1] == "1" * 64 else "backend"
            return f"{self.running[service]} running {self.health}"
        self.assertEqual(args[1:3], ("image", "inspect"))
        name, sha = args[-1].split(":")
        service = name.removeprefix("campus-")
        if service not in self.images:
            raise subprocess.CalledProcessError(1, args)
        return f"{self.images[service]} {self.label or sha}"

    def test_capture_distinguishes_commit_from_annotated_tag(self):
        self.assertIsNone(evidence.capture("demo", None)["tag"])
        self.assertEqual(
            evidence.capture("demo", "v1.1.0"),
            {
                "commit": self.new,
                "tag": "v1.1.0",
                "images": self.images,
                "healthy": True,
                "schema": "0012",
            },
        )

    def test_rejects_local_build_changes(self):
        (self.root / "infra/extra").write_text("uncommitted")
        with self.assertRaisesRegex(ValueError, "clean checkout"):
            evidence.capture("demo", None)

    def test_rejects_wrong_tag(self):
        with self.assertRaisesRegex(ValueError, "tag"):
            evidence.capture("demo", "v1.0.0")

    def test_rejects_wrong_image_label(self):
        self.label = self.old
        with self.assertRaisesRegex(ValueError, "revision"):
            evidence.capture("demo", None)

    def test_rejects_running_image_drift(self):
        self.running["frontend"] = self.images["backend"]
        with self.assertRaisesRegex(ValueError, "frontend"):
            evidence.capture("demo", None)

    def test_rejects_unhealthy_container(self):
        self.health = "unhealthy"
        with self.assertRaisesRegex(ValueError, "health"):
            evidence.capture("demo", None)

    def test_rejects_unmigrated_database(self):
        self.schema[1] = "0011"
        with self.assertRaisesRegex(ValueError, "revision"):
            evidence.capture("demo", None)

    def test_rollback_allows_exact_or_declared_schema_only(self):
        live = evidence.capture("demo", None)
        for schema in ("0012", "0011"):
            evidence.check_rollback(live, {**self.target, "schema": schema})
        (self.root / "infra/release-compatibility.json").write_text(
            '{"0012": ["0010"]}'
        )
        with self.assertRaisesRegex(ValueError, "incompatible"):
            evidence.check_rollback(live, {**self.target, "schema": "0010"})

    def test_rejects_missing_retained_image(self):
        live = evidence.capture("demo", None)
        del self.images["backend"]
        with self.assertRaises(subprocess.CalledProcessError):
            evidence.check_rollback(live, self.target)

    def test_rejects_rebuilt_target(self):
        self.target["images"]["frontend"] = "sha256:" + "f" * 64
        with self.assertRaisesRegex(ValueError, "Retained frontend"):
            evidence.check_rollback(evidence.capture("demo", None), self.target)

    def test_rejects_untagged_or_same_release(self):
        live = evidence.capture("demo", "v1.1.0")
        for invalid in (
            live,
            {**self.target, "tag": None},
            {**self.target, "healthy": False},
        ):
            with self.assertRaises(ValueError):
                evidence.check_rollback(live, invalid)
