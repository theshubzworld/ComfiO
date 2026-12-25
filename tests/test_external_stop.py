"""Exercise the external stop checks without accessing a real listener or engine."""

import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop" / "core"))
import comfy_runtime as runtime


class ExternalStopTests(unittest.TestCase):
    def setUp(self):
        self.manager = runtime.ComfyManager()
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(temp).resolve() / "ComfyUI"
        (self.folder / "comfy").mkdir(parents=True)
        self.script = str(self.folder / "main.py")
        Path(self.script).touch()
        self.ps = self.enterContext(patch.object(runtime, "psutil", Mock()))
        self.ps.CONN_LISTEN = "LISTEN"
        self.conn = SimpleNamespace(status="LISTEN", pid=123, laddr=SimpleNamespace(ip="127.0.0.1", port=8188))
        self.ps.net_connections.return_value = [self.conn]
        self.proc = self.ps.Process.return_value
        self.proc.pid = 123
        self.proc.name.return_value = "python.exe"
        self.proc.create_time.return_value = 1000.5
        self.proc.cmdline.return_value = ["python.exe", "-W", "ignore::FutureWarning", "-s", self.script]
        opener = self.enterContext(patch.object(runtime.urllib.request, "build_opener"))
        self.system = {"comfyui_version": "1.0", "argv": [self.script]}
        opener.return_value.open.side_effect = lambda *a, **kw: io.BytesIO(
            json.dumps({"system": self.system}).encode()
        )

    def test_preview_then_confirm_same_process(self):
        preview = self.manager.external_engine()
        self.assertEqual(preview["folder"], str(self.folder))
        self.assertEqual(preview["pid"], 123)
        self.proc.terminate.assert_not_called()
        self.manager._last_probe = 42
        result = self.manager.external_engine(confirmed_id=preview["engine_id"])
        self.assertTrue(result["success"])
        self.proc.terminate.assert_called_once_with()
        self.proc.wait.assert_called_once_with(timeout=5)
        self.assertEqual(self.manager._last_probe, 0)

    def test_relative_portable_launch(self):
        relative = str(Path("ComfyUI") / "main.py")
        self.proc.cmdline.return_value = ["python.exe", "-s", relative]
        self.proc.cwd.return_value = str(self.folder.parent)
        self.system["argv"] = [relative]
        self.assertTrue(self.manager.external_engine()["success"])

    def test_reused_pid_and_changed_listener_are_rejected(self):
        token = self.manager.external_engine()["engine_id"]
        self.proc.create_time.return_value = 2000
        self.assertFalse(self.manager.external_engine(confirmed_id=token)["success"])
        self.proc.create_time.return_value = 1000.5
        self.ps.net_connections.side_effect = [[self.conn], []]
        self.assertFalse(self.manager.external_engine(confirmed_id=token)["success"])
        self.proc.terminate.assert_not_called()

    def test_refuse_unverified_or_managed_process(self):
        token = self.manager.external_engine()["engine_id"]
        for field, value in (("comfyui_version", None), ("argv", ["other.py"])):
            with patch.dict(self.system, {field: value}):
                self.assertFalse(self.manager.external_engine(confirmed_id=token)["success"])
        self.proc.name.return_value = "other.exe"
        self.assertFalse(self.manager.external_engine(confirmed_id=token)["success"])
        self.proc.name.return_value = "python.exe"
        self.manager.proc = Mock()
        self.manager.proc.poll.return_value = None
        self.assertFalse(self.manager.external_engine(confirmed_id=token)["success"])
        self.manager.proc.terminate.assert_not_called()
        self.proc.terminate.assert_not_called()
