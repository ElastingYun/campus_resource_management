import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infra.cloud import update as u


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.current = root / "old"
        self.current.mkdir()
        (root / "current").symlink_to(self.current)
        self.enterContext(patch.object(u.release, "BASE", root))
        self.enterContext(
            patch.object(u.release, "inspect", return_value={"commit": "old"})
        )
        self.enterContext(patch.object(u.release, "verify", return_value="0012"))
        self.switch = self.enterContext(patch.object(u.release, "switch"))
        self.retain = self.enterContext(
            patch.object(u, "retain", return_value="main-123")
        )
        self.sha = "b" * 40
        self.head = self.enterContext(patch.object(u, "head", return_value=self.sha))
        self.runs = [
            {
                "id": n,
                "event": "push",
                "head_sha": self.sha,
                "head_branch": "main",
                "path": ".github/workflows/" + name,
                "status": "completed",
                "conclusion": "success",
            }
            for n, name in enumerate(sorted(u.REQUIRED | {"d06-staging.yml"}))
        ]
        self.tree = {"tree": [], "truncated": False}
        self.enterContext(patch.object(u, "api", side_effect=self.responses))

    def responses(self, path):
        if path.startswith("actions/runs?"):
            return {"total_count": len(self.runs), "workflow_runs": self.runs}
        self.assertEqual(path, "git/trees/" + self.sha + "?recursive=1")
        return self.tree

    def test_same_release_is_noop(self):
        self.head.return_value = "old"
        u.update()
        self.retain.assert_not_called()
        self.switch.assert_not_called()

    def test_exact_commit_success_only_targets_test(self):
        u.update()
        self.assertEqual(self.head.call_count, 3)
        self.retain.assert_called_once_with(self.sha, "0012", self.current)
        self.switch.assert_called_once_with("campus-d06", "update", "main-123")

    def test_new_push_during_build_keeps_current(self):
        self.head.side_effect = [self.sha, self.sha, "c" * 40]
        with self.assertRaises(u.NotReady):
            u.update()
        self.retain.assert_called_once()
        self.switch.assert_not_called()

    def test_gate_failure_or_missing_suite_stops_before_build(self):
        for status in ["failure", "cancelled", "skipped"]:
            self.runs[0]["conclusion"] = status
            with self.assertRaises(u.NotReady):
                u.update()
        self.runs[0]["conclusion"] = "success"
        self.tree["tree"].append({"path": ".github/workflows/b-resource-host.yml"})
        with self.assertRaises(u.NotReady):
            u.update()
        self.retain.assert_not_called()
        self.switch.assert_not_called()

    def test_truncated_inventory_is_not_trusted(self):
        self.tree["truncated"] = True
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            u.update()
        self.switch.assert_not_called()

    def test_migration_or_dependency_drift_blocks_automatic_install(self):
        candidate = self.current.parent / "test"
        for folder in (candidate, self.current):
            for name in (
                "backend/alembic/versions/one.py",
                "database/seeds/one.sql",
                "backend/requirements-dev.txt",
                "backend/requirements.txt",
                "frontend/dist/index.html",
            ):
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("base")
        u.validate(self.current, candidate)
        for name in (
            "backend/alembic/versions/one.py",
            "database/seeds/one.sql",
            "backend/requirements-dev.txt",
        ):
            path = candidate / name
            path.write_text("changed")
            with self.assertRaisesRegex(RuntimeError, "Manual"):
                u.validate(self.current, candidate)
            path.write_text("base")


class ServiceRecoveryTests(unittest.TestCase):
    def test_failed_readiness_rolls_back_test_pointer_and_preserves_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            releases = root / "releases"
            history = root / "history"
            history.mkdir()
            for name in ("old", "candidate"):
                (releases / name).mkdir(parents=True)
            (root / "current").symlink_to(releases / "old")
            (root / "demo-current").symlink_to(releases / "old")
            switches = []

            def systemctl(command, **kwargs):
                self.assertEqual(command[0], "systemctl")
                self.assertEqual(command[2], "campus-d06")
                if command[1] == "start":
                    switches.append((root / "current").resolve().name)

            def health(unit, manifest, schema=None):
                if manifest["commit"] == "candidate":
                    raise ValueError("synthetic not ready")
                return "0012"

            def manifest(name):
                return {"commit": name, "artifact_schema": "0012"}

            with (
                patch.multiple(
                    u.release,
                    BASE=root,
                    RELEASES=releases,
                    HISTORY=history,
                    EVENTS=history / "events.jsonl",
                ),
                patch.object(u.release, "inspect", side_effect=manifest),
                patch.object(u.release, "verify", side_effect=health),
                patch.object(u.release.subprocess, "run", side_effect=systemctl),
                patch.object(u.release.time, "sleep"),
                self.assertRaisesRegex(RuntimeError, "failed readiness"),
            ):
                u.release.switch(u.release.TEST, "update", "candidate")
            self.assertEqual(switches, ["candidate", "old"])
            self.assertEqual((root / "current").resolve(), releases / "old")
            self.assertEqual((root / "demo-current").resolve(), releases / "old")
            events = (history / "events.jsonl").read_text().splitlines()
            self.assertEqual(
                [u.json.loads(line)["action"] for line in events],
                ["starting", "failed", "restored"],
            )
