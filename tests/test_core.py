import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE_DIR = os.path.join(ROOT_DIR, "desktop", "core")
sys.path.insert(0, CORE_DIR)

import comfy_runtime  # noqa: E402
import dev_cloud  # noqa: E402
import downloader  # noqa: E402
import drives  # noqa: E402
import instances  # noqa: E402
import state  # noqa: E402


class ComfiOCoreTests(unittest.TestCase):
    def setUp(self):
        self._orig_user_data = state.USER_DATA_DIR
        self.tmp = tempfile.mkdtemp(prefix="comfio_test_")
        state.USER_DATA_DIR = os.path.join(self.tmp, "user_data")

    def tearDown(self):
        state.USER_DATA_DIR = self._orig_user_data
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_state_isolation_and_support_bundle_redaction(self):
        lab_root = os.path.join(self.tmp, "ComfyRoot")
        os.makedirs(os.path.join(lab_root, "ComfyUI", "models"), exist_ok=True)
        with open(os.path.join(lab_root, "ComfyUI", "main.py"), "w") as f:
            f.write("# dummy comfy\n")

        state.save_hf_token("hf_super_secret_token_value")
        state.save_session("jwt.secret.token", {"id": "u1", "email": "admin@comfio.dev", "role": "admin", "tier": "vip"})
        self.assertTrue(os.path.isfile(state.user_file("hf_token.txt")))
        self.assertTrue(os.path.isfile(state.user_file("session.json")))

        loc_mgr = drives.LocationsManager(os.path.join(lab_root, "ComfyUI", "models"))
        raw_zip = comfy_runtime.build_support_bundle_zip(lab_root, loc_mgr.get_locations(), True)
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            names = zf.namelist()
            self.assertIn("setup_doctor.json", names)
            self.assertIn("locations_summary.json", names)
            self.assertIn("meta.json", names)
            self.assertNotIn("session.json", names)
            self.assertNotIn("hf_token.txt", names)
            joined = "".join(zf.read(n).decode("utf-8", errors="ignore") for n in names)
            self.assertNotIn("hf_super_secret_token_value", joined)
            self.assertNotIn("jwt.secret.token", joined)

    def test_02_drives_multi_location_yaml_and_duplicates(self):
        lab_root = os.path.join(self.tmp, "ComfyRoot")
        m1 = os.path.join(lab_root, "ComfyUI", "models")
        m2 = os.path.join(self.tmp, "ExternalDrive", "models")
        os.makedirs(os.path.join(m1, "loras"), exist_ok=True)
        os.makedirs(os.path.join(m2, "loras"), exist_ok=True)
        with open(os.path.join(lab_root, "ComfyUI", "main.py"), "w") as f:
            f.write("# comfy\n")

        # Duplicate >1MB model across drives
        payload = b"0" * (1024 * 1024 + 64)
        with open(os.path.join(m1, "loras", "dup_style.safetensors"), "wb") as f:
            f.write(payload)
        with open(os.path.join(m2, "loras", "dup_style.safetensors"), "wb") as f:
            f.write(payload)

        mgr = drives.LocationsManager(m1)
        mgr.add_location(m2, name="FastSSD", is_primary=False)
        dups = mgr.find_duplicates()
        self.assertTrue(any(d["filename"] == "dup_style.safetensors" for d in dups))

        scan = mgr.scan_model("loras", "dup_style.safetensors")
        self.assertTrue(scan["is_skipped"])

        drives.sync_extra_model_paths(lab_root, mgr.get_locations())
        yaml_p = os.path.join(lab_root, "ComfyUI", "extra_model_paths.yaml")
        self.assertTrue(os.path.isfile(yaml_p))
        with open(yaml_p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("comfio_ext_1_fastssd", txt)

    def test_03_dev_cloud_auth_vip_redeem_and_tier_gating(self):
        cloud = dev_cloud.LocalDevCloud(os.path.join(self.tmp, "vault"))

        # First user auto-promoted to admin + vip
        r1 = cloud.signup("owner@comfio.dev", "pass1234", "Owner")
        self.assertTrue(r1["success"])
        self.assertEqual(r1["user"]["role"], "admin")
        self.assertEqual(r1["user"]["tier"], "vip")
        admin_tok = r1["token"]

        # Second user is standard user + free tier
        r2 = cloud.signup("member@comfio.dev", "pass1234", "Member")
        self.assertTrue(r2["success"])
        self.assertEqual(r2["user"]["role"], "user")
        self.assertEqual(r2["user"]["tier"], "free")
        user_tok = r2["token"]

        # Non-admin blocked from admin endpoints
        self.assertFalse(cloud.admin_overview(user_tok)["success"])

        # Publish Free, VIP, and 18+ workflows
        for wid, tier in (("wf-free", "free"), ("wf-vip", "vip"), ("wf-xxx", "xxx")):
            pub = cloud.admin_publish_workflow(admin_tok, {
                "id": wid,
                "name": wid.upper(),
                "tier": tier,
                "version": "v1.0",
                "json_content": json.dumps({"nodes": [{"id": 1, "type": "KSampler"}], "tier": tier}),
            })
            self.assertTrue(pub["success"])

        # Free user catalog hides xxx completely, locks vip, allows free
        cat_free = {w["id"]: w for w in cloud.get_catalog(user_tok)["workflows"]}
        self.assertIn("wf-free", cat_free)
        self.assertFalse(cat_free["wf-free"]["locked"])
        self.assertIn("wf-vip", cat_free)
        self.assertTrue(cat_free["wf-vip"]["locked"])
        self.assertNotIn("wf-xxx", cat_free)

        # Free user cannot download VIP or XXX raw JSON
        raw_vip, err_vip = cloud.read_workflow_json("wf-vip", "v1.0", user_tok)
        self.assertIsNone(raw_vip)
        self.assertTrue(bool(err_vip))

        raw_xxx, _ = cloud.read_workflow_json("wf-xxx", "v1.0", user_tok)
        self.assertIsNone(raw_xxx)

        # Mint VIP key with 18+ enabled and redeem as member
        gk = cloud.admin_generate_keys(admin_tok, count=1, days=365, adult_enabled=True)
        self.assertTrue(gk["success"])
        code = gk["keys"][0]

        red = cloud.redeem_key(user_tok, code)
        self.assertTrue(red["success"])
        self.assertEqual(red["user"]["tier"], "vip")
        vip_tok = red["token"]

        # Cannot double-redeem same key
        self.assertFalse(cloud.redeem_key(admin_tok, code)["success"])

        # Now member can download VIP and XXX workflows
        dl_vip, err2 = cloud.read_workflow_json("wf-vip", "v1.0", vip_tok)
        self.assertIsNotNone(dl_vip)
        self.assertEqual(err2, "")
        dl_xxx, err3 = cloud.read_workflow_json("wf-xxx", "v1.0", vip_tok)
        self.assertIsNotNone(dl_xxx)
        self.assertEqual(err3, "")

    def test_04_json_extractor_base_model_family_and_stable_hash(self):
        # Wan workflow that uses Qwen text encoder: must classify as Wan 2.2, NOT Qwen!
        wf_base = {
            "extra": {"ds": {"scale": 1.0, "offset": [10, 20]}},
            "nodes": [
                {"id": 1, "type": "CLIPLoader", "widgets_values": ["qwen_3_4b.safetensors", "wan"]},
                {"id": 2, "type": "UNETLoader", "widgets_values": ["wan2.2_t2v_14B_fp8.safetensors"]},
                {"id": 3, "type": "LoraLoader", "widgets_values": ["motion_adapter.safetensors"]},
            ],
        }
        m1 = downloader.extract_workflow_metadata(json.dumps(wf_base))
        fam, _ = downloader.classify_workflow_family("I2V Scene", m1["base_models"], m1["models"])
        self.assertEqual(fam, "Wan 2.2")
        self.assertEqual(m1["node_count"], 3)
        self.assertIn("wan2.2_t2v_14B_fp8.safetensors", m1["base_models"])

        # Moving pan/zoom (`extra`) keeps canonical hash identical
        wf_pan = dict(wf_base)
        wf_pan["extra"] = {"ds": {"scale": 0.75, "offset": [999, -400]}}
        m2 = downloader.extract_workflow_metadata(json.dumps(wf_pan))
        self.assertEqual(m1["content_hash"], m2["content_hash"])

    @unittest.skipUnless(os.environ.get("COMFIO_RUN_INSTALLER_TEST") == "1",
                         "Opt in on an isolated Windows machine to run the installer")
    def test_05_windows_setup_silent_e2e(self):
        setup_exe = os.path.join(ROOT_DIR, "dist", f"ComfiO-Setup-{state.APP_VERSION}.exe")
        if not os.path.isfile(setup_exe):
            self.fail(f"Build the requested installer first: {setup_exe}")

        app_dir = os.path.join(self.tmp, "StandaloneComfiO")
        subprocess.run([setup_exe, "/S", f"/D={app_dir}"], check=True)
        installed_exe = os.path.join(app_dir, "ComfiO.exe")
        self.assertTrue(os.path.isfile(installed_exe))
        self.assertTrue(os.path.isfile(os.path.join(app_dir, "Uninstall ComfiO.exe")))
        self.assertTrue(os.path.isfile(os.path.join(app_dir, "resources", "backend", "desktop", "ui", "dist", "index.html")))
        self.assertFalse(os.path.exists(os.path.join(app_dir, "user_data")))

        chk = subprocess.run([installed_exe, "--check-only"], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, msg=chk.stdout + chk.stderr)

        # Verify the extracted packaged backend boots and answers every core API route on a completely fresh DB
        pkg_core = os.path.join(app_dir, "resources", "backend", "desktop", "core")
        fresh_ud = os.path.join(self.tmp, "fresh_packaged_ud")
        probe_code = (
            "import os, sys; "
            f"os.environ['COMFIO_USER_DATA_DIR'] = r'{fresh_ud}'; "
            f"sys.path.insert(0, r'{pkg_core}'); "
            "from fastapi.testclient import TestClient; import main; c = TestClient(main.app); "
            "routes = ['/api/health', '/api/auth/session', '/api/store/catalog', '/api/store/manifest', '/api/instances', '/api/runtime/status', '/api/drives']; "
            "bad = [(r, res.status_code, res.text) for r in routes if (res := c.get(r)).status_code != 200]; "
            "assert not bad, f'Failed packaged routes: {bad}'"
        )
        subprocess.run([sys.executable, "-c", probe_code], check=True)

    def test_06_multi_comfyui_instances_save_switch_and_yaml(self):
        port_a = os.path.join(self.tmp, "PortableA")
        port_b = os.path.join(self.tmp, "PortableB")
        shared_models = os.path.join(self.tmp, "SharedVaultModels")
        for p, sub in ((port_a, ("App", "ComfyUI")), (port_b, ("ComfyUI",))):
            cdir = os.path.join(p, *sub)
            os.makedirs(os.path.join(cdir, "comfy"), exist_ok=True)
            os.makedirs(os.path.join(cdir, "models"), exist_ok=True)
            with open(os.path.join(cdir, "main.py"), "w") as f:
                f.write("# comfy portable mock\n")
        os.makedirs(os.path.join(shared_models, "checkpoints"), exist_ok=True)

        mgr = instances.InstancesManager()
        r_a = mgr.add_or_activate(port_a, name="Main V366", set_active=True, install_hook=True)
        r_b = mgr.add_or_activate(port_b, name="Wan Test Portable", set_active=False, install_hook=True)
        self.assertTrue(r_a["success"] and r_b["success"])
        self.assertEqual(len(mgr.list_instances()), 2)
        self.assertEqual(mgr.get_active()["name"], "Main V366")

        # Persistence check: reload manager cleanly from user_data/comfy_instances.json
        mgr2 = instances.InstancesManager()
        self.assertEqual(len(mgr2.list_instances()), 2)
        b_id = next(x["id"] for x in mgr2.list_instances() if x["name"] == "Wan Test Portable")
        switched = mgr2.activate(b_id)
        self.assertEqual(switched["name"], "Wan Test Portable")

        # Smart hook present in both portables & YAML syncs shared drive onto PortableB
        self.assertTrue(os.path.isfile(os.path.join(port_a, "App", "ComfyUI", "custom_nodes", "z_comfio_smart_dl", "__init__.py")))
        self.assertTrue(os.path.isfile(os.path.join(port_b, "ComfyUI", "custom_nodes", "z_comfio_smart_dl", "__init__.py")))

        # Installing workflow without connected ComfyUI build must fail cleanly without creating CWD dirs
        import cloud_client
        cc = cloud_client.CloudClient()
        bad_inst = cc.install_workflow("", "local", "", {"id": "none", "name": "None", "current_version": "v1.0"})
        self.assertFalse(bad_inst["success"])

        # Rebinding from fallback AppData models to PortableB must clean fallback cleanly
        fallback = state.user_file("models", create_dir=True)
        lm = drives.LocationsManager(fallback)
        lm.add_location(shared_models, name="SharedSSD", is_primary=True)
        lm.rebind_default(os.path.join(port_b, "ComfyUI", "models"), "Wan Test Portable Models")
        drives.sync_extra_model_paths(port_b, lm.get_locations())
        yaml_b = os.path.join(port_b, "ComfyUI", "extra_model_paths.yaml")
        self.assertTrue(os.path.isfile(yaml_b))
        with open(yaml_b, "r", encoding="utf-8") as f:
            yaml_txt = f.read()
        self.assertIn("comfio_ext_1_sharedssd", yaml_txt)
        self.assertNotIn(fallback.replace("\\", "/"), yaml_txt)

        # Remove leaves disk directory intact
        self.assertTrue(mgr2.remove(b_id))
        self.assertTrue(os.path.isdir(port_b))
        self.assertEqual(mgr2.get_active()["name"], "Main V366")


if __name__ == "__main__":
    unittest.main(verbosity=2)
