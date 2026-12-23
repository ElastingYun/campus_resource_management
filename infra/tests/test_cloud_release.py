import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infra.cloud import release as r


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for key, path in (
            ("BASE", root),
            ("RELEASES", root / "releases"),
            ("HISTORY", root / "history"),
            ("EVENTS", root / "history/events.jsonl"),
        ):
            self.enterContext(patch.object(r, key, path))
        r.HISTORY.mkdir()
        self.tag = "v1.0.0-demo"
        self.tree = r.RELEASES / self.tag
        (self.tree / "frontend/dist").mkdir(parents=True)
        (self.tree / "infra/scripts").mkdir(parents=True)
        (self.tree / "frontend/dist/index.html").write_text("original")
        (self.tree / "infra/scripts/run-local-campus.sh").write_text("true")
        (self.tree / "release.json").write_text(
            json.dumps(
                {
                    "commit": "a" * 40,
                    "tag": self.tag,
                    "artifact_schema": "0011",
                }
            )
        )
        with patch("builtins.print"):
            r.inspect(self.tag, register=True)

    def test_no_tty_cannot_release(self):
        with (
            patch.object(r.sys.stdin, "isatty", return_value=False),
            self.assertRaisesRegex(RuntimeError, "interactive approval"),
        ):
            r.switch(r.DEMO, "release", self.tag)
        self.assertFalse((r.BASE / "demo-current").exists())

    def test_wrong_phrase_rejected(self):
        with (
            patch.object(r.sys.stdin, "isatty", return_value=True),
            patch("builtins.input", return_value="release v1.0.0-demo"),
            self.assertRaises(RuntimeError),
        ):
            r.approval("rollback", self.tag)

    def test_changed_release_cannot_be_registered_again(self):
        (self.tree / "frontend/dist/index.html").write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            r.inspect(self.tag, register=True)

    def test_rejects_links_and_out_of_scope_names(self):
        (self.tree / "external").symlink_to(r.HISTORY)
        with self.assertRaisesRegex(ValueError, "plain files"):
            r.inspect(self.tag)
        with self.assertRaises(ValueError):
            r.directory("../history")

    def test_only_explicit_cross_schema_compatibility(self):
        self.assertFalse(r.compatible(self.tag, "0012", "0011"))
        (self.tree / "infra/release-compatibility.json").write_text('{"0012":["0011"]}')
        self.assertTrue(r.compatible(self.tag, "0012", "0011"))
        self.assertFalse(r.compatible(self.tag, "0011", "0012"))

    def test_unreleased_rollback_refused_before_approval(self):
        with self.assertRaisesRegex(ValueError, "Unreleased"):
            r.switch(r.DEMO, "rollback", self.tag)
