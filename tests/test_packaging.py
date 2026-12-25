"""Catch stale version references before packaging a release."""
import json
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "desktop/core"))
import state


class PackagingTests(unittest.TestCase):
    def test_version_metadata(self):
        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(state.APP_VERSION, version)
        for folder in (ROOT, ROOT / "desktop/ui", ROOT / "cloud"):
            with self.subTest(folder=folder.name):
                manifest = json.loads((folder / "package.json").read_text(encoding="utf-8"))
                lock = json.loads((folder / "package-lock.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["version"], version)
                self.assertEqual(lock["version"], version)
                self.assertEqual(lock["packages"][""]["version"], version)
        worker = tomllib.loads((ROOT / "cloud/wrangler.toml").read_text(encoding="utf-8"))
        self.assertEqual(worker["vars"]["APP_LATEST_VERSION"], version)
        for filename, marker in (
            ("installer/ComfiO.iss", f'#define MyAppVersion "{version}"'),
            ("installer/WindowsPreview.iss", f'#define AppVersion "{version}"'),
            ("desktop/ui/src/components/TitleBar.tsx", f"v{version}</span>"),
            ("cloud/src/index.ts", f"env.APP_LATEST_VERSION || '{version}'"),
        ):
            with self.subTest(filename=filename):
                self.assertIn(marker, (ROOT / filename).read_text(encoding="utf-8"))
