"""Local integration tests. No real build, account, installer or network is needed."""

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop" / "core"))
import cloud_client
import comfy_runtime
import dev_cloud
import downloader
import drives
import gallery
import instances
import state


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(state, "USER_DATA_DIR", str(self.root / "data")))
        self.enterContext(
            patch.dict(os.environ, {"HF_TOKEN": "", "COMFIO_LAB_ROOT": ""})
        )
        self.a = self.build("A")
        self.b = self.build("B")
        self.external = self.root / "external"
        self.external.mkdir()

    def build(self, name):
        path = self.root / name
        (path / "comfy").mkdir(parents=True)
        (path / "models").mkdir()
        (path / "main.py").write_text("# test build\n")
        return path

    def test_drive_and_build_transitions(self):
        # Import only after redirecting all module-level managers to scratch.
        import main

        client = self.enterContext(TestClient(main.app))
        self.addCleanup(main.dl_queue.executor.shutdown)
        for url in (
            "health",
            "auth/session",
            "store/catalog",
            "instances",
            "store/manifest",
        ):
            self.assertEqual(client.get("/api/" + url).status_code, 200)
        self.assertFalse(client.post("/api/runtime/start").json()["success"])
        instance = client.post(
            "/api/instances/add",
            json={"path": str(self.a), "set_active": False, "install_hook": False},
        ).json()["active"]
        self.assertEqual(main.LAB_ROOT, str(self.a))
        loc = client.post(
            "/api/drives/add", json={"path": str(self.external), "is_primary": True}
        ).json()["location"]
        self.assertEqual(main.dl_queue.target_dir, str(self.external))
        client.post("/api/drives/remove", params={"loc_id": loc["id"]})
        self.assertEqual(main.dl_queue.target_dir, str(self.a / "models"))
        client.post("/api/instances/remove", json={"id": instance["id"]})
        self.assertEqual(main.dl_queue.target_dir, state.user_file("models"))
        self.assertIsNone(main.ACTIVE_INSTANCE)
        for invalid in ("{", "42", "[]", '{"unrelated":true}'):
            self.assertFalse(
                client.post(
                    "/api/models/scan-json", json={"json_text": invalid}
                ).json()["success"]
            )
        self.assertFalse(
            client.post("/api/settings", json={"cloud_url": "invalid"}).json()[
                "success"
            ]
        )
        client.post(
            "/api/auth/signup",
            json={"email": "admin@example.com", "password": "test1234"},
        )
        client.post(
            "/api/settings", json={"cloud_url": "https://example.com", "max_workers": 1}
        )
        self.assertFalse(client.get("/api/auth/session").json()["logged_in"])
        self.assertEqual(main.dl_queue.max_workers, 1)
        self.assertFalse(main.SESSION.get("token"))

    def test_primary_selection_and_disconnected_drive(self):
        mgr = drives.LocationsManager(str(self.a / "models"))
        loc = mgr.add_location(str(self.external), is_primary=True)
        self.assertFalse(mgr.set_primary("missing"))
        self.assertTrue(loc["is_primary"])
        self.assertFalse(mgr.remove_location("loc-default"))
        self.external.rmdir()
        mgr = drives.LocationsManager(str(self.a / "models"))
        self.assertEqual(mgr.get_primary()["id"], loc["id"])
        self.assertFalse(mgr.get_locations()[1]["exists"])

    def test_single_active_after_fallback(self):
        mgr = instances.InstancesManager()
        for build in (self.a, self.b):
            mgr.add_or_activate(str(build), install_hook=False)
        (self.b / "main.py").unlink()
        self.assertEqual(mgr.get_active()["root_path"], str(self.a))
        self.assertEqual(sum(i["active"] for i in mgr.list_instances()), 1)

    def test_workflow_install_is_scoped_and_preserves_similarly_named_files(self):
        client = cloud_client.CloudClient()
        token = client.signup("local", "test@example.com", "testing")["token"]
        wf = dict(id="demo", name="Demo", version="v1.0", json_content='{"nodes":[]}')
        client.admin_publish_workflow("local", token, wf)

        def catalog(build):
            return client.get_catalog("local", token, str(build))["workflows"][0]

        first = client.install_workflow(str(self.a), "local", token, catalog(self.a))
        path = Path(first["target_file"])
        unrelated = path.with_name("Demo vacation.json")
        unrelated.write_text("keep")
        self.assertEqual(catalog(self.a)["install_status"], "installed")
        self.assertEqual(catalog(self.b)["install_status"], "new")
        client.admin_publish_workflow("local", token, dict(wf, version="v1.1"))
        self.assertEqual(catalog(self.a)["install_status"], "update")
        update = client.install_workflow(str(self.a), "local", token, catalog(self.a))
        self.assertEqual(update["backed_up"], [path.name])
        self.assertEqual(unrelated.read_text(), "keep")
        Path(update["target_file"]).unlink()
        self.assertEqual(catalog(self.a)["install_status"], "new")

    def test_vault_versions_match_current_and_restrict_guide(self):
        vault = dev_cloud.LocalDevCloud(str(self.root / "vault"))
        token = vault.signup("owner@example.com", "testing")["token"]
        for version, guide in (("v1", "first"), ("v2", "second"), ("v1", "corrected")):
            vault.admin_publish_workflow(
                token,
                dict(
                    id="demo",
                    tier="vip",
                    json_content="{}",
                    version=version,
                    guide_md=guide,
                ),
            )
        self.assertNotIn("corrected", json.dumps(vault.get_catalog()))
        self.assertEqual(
            vault.get_catalog(token)["workflows"][0]["latest_guide_md"], "corrected"
        )

    def test_imported_cover_and_grant_expiration(self):
        vault = dev_cloud.LocalDevCloud(str(self.root / "vault"))
        token = vault.signup("owner@example.com", "testing")["token"]
        vault.admin_publish_workflow(
            token,
            dict(id="demo", json_content="{}", existing_cover_key="covers/demo.webp"),
        )
        self.assertTrue(vault.get_catalog()["workflows"][0]["has_cover"])
        member = vault.signup("member@example.com", "testing")
        code = vault.admin_generate_keys(token, days=30)["keys"][0]
        granted = vault.redeem_key(member["token"], code)["user"]
        vault.admin_set_user_tier(token, granted["id"], "vip", True, "user")
        self.assertEqual(
            vault.me(member["token"])["vip_expires_at"], granted["vip_expires_at"]
        )

    def test_key_is_single_use(self):
        vault = dev_cloud.LocalDevCloud(str(self.root / "vault"))
        owner = vault.signup("owner@example.com", "testing")["token"]
        members = [
            vault.signup(f"test{i}@example.com", "testing")["token"] for i in range(2)
        ]
        code = vault.admin_generate_keys(owner)["keys"][0]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda t: vault.redeem_key(t, code), members))
        self.assertEqual(sum(r["success"] for r in results), 1)
        self.assertEqual(sum(vault.me(t)["tier"] == "vip" for t in members), 1)

    def test_model_folder_and_hf_search(self):
        meta = downloader.extract_workflow_metadata(
            '{"1":{"class_type":"LoraLoader","inputs":{"lora_name":"test.safetensors"}}}'
        )
        self.assertEqual(meta["folders"]["test.safetensors"], "loras")
        listing = [
            {
                "id": "example/repo",
                "siblings": [
                    {"rfilename": "nested/test.safetensors"},
                    {"rfilename": "notes.txt"},
                ],
            }
        ]
        with patch(
            "urllib.request.urlopen",
            return_value=io.BytesIO(json.dumps(listing).encode()),
        ):
            result = downloader.search_huggingface("test.safetensors")
        self.assertEqual(len(result), 1)
        self.assertTrue(
            result[0]["url"].endswith("/resolve/main/nested/test.safetensors")
        )

    def test_queue_deduplicates_pins_destination_and_rejects_short_response(self):
        mgr = drives.LocationsManager(str(self.a / "models"))
        queue = downloader.DownloadQueue(mgr.get_primary()["path"])
        model = dict(
            folder="loras",
            filename="test.safetensors",
            url="https://example.org/test.safetensors",
        )
        self.addCleanup(queue.executor.shutdown)
        with patch.object(queue.executor, "submit") as submit:
            key = queue.enqueue(model, mgr)
            self.assertEqual(queue.enqueue(model, mgr), key)
            self.assertEqual(submit.call_count, 1)
            run, *args = submit.call_args.args
        mgr.add_location(str(self.external), is_primary=True)
        queue.update_config(target_dir=str(self.external))
        dest = self.a / "models" / "loras" / "test.safetensors"
        for size, status in ((10, "error"), (3, "completed")):
            if status == "completed":
                mgr.set_primary("loc-default")
                with patch.object(queue.executor, "submit") as submit:
                    self.assertEqual(queue.enqueue(model, mgr), key)
                    run, *args = submit.call_args.args
            stream = io.BytesIO(b"abc")
            stream.status = 200
            stream.headers = {"Content-Length": str(size)}
            with patch("urllib.request.urlopen", return_value=stream):
                run(*args)
            self.assertEqual(queue.summary()[0]["status"], status)
            self.assertEqual(dest.exists(), size == 3)
            self.assertFalse(list(dest.parent.glob("*.part")))
        self.assertEqual(dest.read_bytes(), b"abc")

    def test_support_redaction_and_gallery(self):
        logs = self.a / "user"
        logs.mkdir()
        state.save_hf_token("hf_testing_1234")
        state.save_session("test.session.value", {})
        (logs / "comfyui.log").write_text(
            "hf_testing_1234 test.session.value Bearer hidden_value"
        )
        raw = comfy_runtime.build_support_bundle_zip(str(self.a), [], True)
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            content = zf.read("comfyui_log_tail.txt")
            for value in (b"hf_testing", b"test.session", b"hidden_value"):
                self.assertNotIn(value, content)
        output = self.a / "output"
        output.mkdir()
        (output / "notes.txt").write_text("notes")
        (output / "media.png").write_bytes(b"image")
        self.assertIsNone(
            gallery.resolve_gallery_file(str(self.a), "output", "notes.txt")
        )
        self.assertIsNone(gallery.resolve_gallery_file("", "output", "media.png"))
        self.assertEqual(gallery.list_gallery_media(str(self.a))["total"], 1)
