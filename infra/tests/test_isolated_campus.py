import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

from infra.scripts import isolated_campus as campus


class IsolationTests(unittest.TestCase):
    record: ClassVar = {"commit": "a" * 40, "run_id": "fresh"}
    version: ClassVar = {
        **record,
        "environment": "isolated-test",
        "version": "a" * 12,
        "database_schema": "0012",
    }

    def test_replaces_external_configuration(self):
        with patch.dict(
            os.environ,
            {
                "CAMPUS_LOCAL_DATA_DIR": "/existing",
                "CAMPUS_LOCAL_HUB_URL": "https://example.invalid",
                "PGHOST": "shared",
                "CAMPUS_LOCAL_SMTP_PORT": "25",
                "VITE_PROXY": "shared",
                "HTTP_PROXY": "http://example.invalid",
            },
        ):
            env = campus.environment()
        for variable in ("CAMPUS_LOCAL_DATA_DIR", "PGHOST", "VITE_PROXY", "HTTP_PROXY"):
            self.assertNotIn(variable, env)
        self.assertEqual(env["CAMPUS_LOCAL_SMTP_PORT"], "18313")
        for name in (
            "CAMPUS_LOCAL_HUB_URL",
            "CAMPUS_LOCAL_M1_URL",
            "CAMPUS_LOCAL_INBOX_URL",
            "CAMPUS_M2_LIVE_ORIGIN",
        ):
            self.assertTrue(env[name].startswith("http://127.0.0.1:"))
        self.assertEqual(len(set(campus.PORTS.values())), 5)

    def test_preflight_does_not_displace_listener(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            with (
                patch.object(campus, "PORTS", {"WEB": listener.getsockname()[1]}),
                self.assertRaisesRegex(RuntimeError, "WEB"),
            ):
                campus.preflight()
            with socket.create_connection(listener.getsockname(), timeout=2) as client:
                client.sendall(b"ok")
                with listener.accept()[0] as accepted:
                    self.assertEqual(accepted.recv(2), b"ok")

    def test_rejects_another_run_of_the_same_commit(self):
        campus.verify_identity(self.record, self.version)
        for key in self.version:
            with self.subTest(key), self.assertRaises(RuntimeError):
                campus.verify_identity(self.record, {**self.version, key: ""})

    def test_failed_acceptance_stops_only_its_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "infra/scripts"
            scripts.mkdir(parents=True)
            (scripts / "run-local-campus.sh").write_text(
                "trap 'touch stopped; exit 0' TERM\ntouch started\nwhile :; do sleep 0.1; done\n"
            )
            (scripts / "verify-local-campus.py").write_text("raise SystemExit(17)\n")

            def read(service, path):
                if not (root / "started").exists():
                    raise TimeoutError()
                if path == "/version":
                    return self.version.copy()
                return {"database": "connected", "status": "ready"}

            with (
                patch.object(campus, "PORTS", {k: 0 for k in campus.PORTS}),
                patch.object(campus, "read", read),
                self.assertRaises(subprocess.CalledProcessError) as caught,
            ):
                campus.deploy(root, campus.environment(), self.record, False)
            self.assertEqual(caught.exception.returncode, 17)
            self.assertTrue((root / "stopped").is_file())
