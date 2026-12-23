import unittest
from unittest.mock import patch

from infra.scripts.staging_gate import evaluate, required_workflows


class GateTests(unittest.TestCase):
    def setUp(self):
        self.required = required_workflows()
        self.runs = [
            {
                "id": index,
                "path": path,
                "event": "push",
                "head_branch": "main",
                "head_sha": "abc",
                "status": "completed",
                "conclusion": "success",
            }
            for index, path in enumerate(sorted(self.required), 1)
        ]

    def check(self, head="abc"):
        return evaluate(self.runs, "abc", head, self.required)

    def test_all_checks_match(self):
        self.assertGreaterEqual(len(self.required), 4)
        self.assertEqual(self.check(), [])

    def test_optional_workflow_is_required_when_installed(self):
        with patch("pathlib.Path.is_file", return_value=True):
            self.assertIn(".github/workflows/b-resource-host.yml", required_workflows())

    def test_wrong_run_cannot_replace_missing_push(self):
        original = self.runs.pop()
        for change in (
            {"head_sha": "old"},
            {"event": "pull_request"},
            {"head_branch": "feature"},
            {"status": "in_progress"},
        ):
            self.runs.append({**original, **change})
            self.assertEqual(self.check(), [original["path"]])
            self.runs.pop()

    def test_newer_failure_or_cancellation_blocks_old_success(self):
        for state in ("failure", "cancelled", "skipped", "timed_out", None):
            self.runs.insert(0, {**self.runs[-1], "id": 99, "conclusion": state})
            with self.assertRaisesRegex(RuntimeError, "Blocked"):
                self.check()
            self.runs.pop(0)

    def test_new_head_blocks_old_build(self):
        with self.assertRaisesRegex(RuntimeError, "main changed"):
            self.check("def")
