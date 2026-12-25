"""Run from the repository root with Chrome and Python Playwright installed."""

import os, sys, tempfile, json, threading, time, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
import uvicorn

root = Path(os.environ.get("COMFIO_SMOKE_ROOT", ".")).resolve()
sys.path.insert(0, str(root / "desktop/core"))
os.environ.pop("COMFIO_UI_DIST", None)
tmp = tempfile.TemporaryDirectory()
base = Path(tmp.name)
os.environ["COMFIO_USER_DATA_DIR"] = str(base / "data")
os.environ.pop("COMFIO_LAB_ROOT", None)
os.environ.pop("HF_TOKEN", None)
import main

main.drives.LocationsManager.find_suggested_locations = lambda self: []
port = main.find_free_port(19181)
server = uvicorn.Server(
    uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning")
)
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
for _ in range(200):
    if server.started:
        break
    time.sleep(0.05)
assert server.started, "Local test server failed to start"
build = base / "build"
(build / "comfy").mkdir(parents=True)
(build / "main.py").write_text("# mock")
(build / "output").mkdir()
shutil.copy(root / "desktop/ui/dist/logo.png", build / "output" / "example.png")
url = f"http://127.0.0.1:{port}"
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome")
    p = b.new_page(viewport={"width": 1120, "height": 720})
    p.set_default_timeout(5000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on(
        "console",
        lambda m: print("console", m.text[:180]) if m.type == "error" else None,
    )
    p.goto(url)

    def snap(name):
        if os.environ.get("COMFIO_SMOKE_SCREENSHOTS"):
            out = Path("release/qa")
            out.mkdir(exist_ok=True, parents=True)
            p.screenshot(path=str(out / (name + ".png")))

    def btn(text):
        p.get_by_role("button", name=text, exact=True).first.click()

    def nav(i):
        p.locator(".nav-btn").nth(i).click()

    def layout(label):
        issue = p.evaluate(
            """() => [...document.querySelectorAll('.main-scroll,.sidebar,.titlebar,.pane-scroll,.card,.modal-card')].filter(e=>e.scrollWidth>e.clientWidth+3).map(e=>[e.className,e.scrollWidth,e.clientWidth])"""
        )
        if issue:
            errors.append(("overflow", label, issue))

    p.locator('[title="Refresh studio"]:enabled').wait_for()
    snap("overview")
    btn("Connect ComfyUI")
    p.locator('input[placeholder^="ComfyUI folder"]').fill(str(build))
    p.locator('input[placeholder^="Nickname"]').fill("ComfyUI Portable")
    p.locator("input[type=checkbox]").uncheck()
    btn("Connect")
    p.get_by_text("Active", exact=True).wait_for()
    p.wait_for_timeout(500)
    snap("setup")
    # Simulate an external session without targeting any live ComfyUI process.
    nav(2)
    stopped = []
    def runtime_status(route):
        running = not stopped
        route.fulfill(json={"comfy": {"running": running, "external": running,
                                     "port_online": running, "mode": "external" if running else "stopped"}})

    def stop_external(route):
        stopped.append(route.request.post_data_json)
        route.fulfill(json={"success": True})

    p.route("**/api/runtime/status", runtime_status)
    p.route("**/api/runtime/external", lambda route: route.fulfill(
        json={"success": True, "pid": 123, "engine_id": "123-456", "folder": str(build)}))
    p.route("**/api/runtime/stop-external", stop_external)
    p.locator('[title="Refresh studio"]').click()
    btn("Stop external engine")
    p.get_by_text("PID 123", exact=False).wait_for()
    layout("external stop")
    btn("Cancel")
    assert not stopped
    btn("Stop external engine")
    btn("Stop engine")
    p.get_by_text("Stopped", exact=True).wait_for()
    assert stopped == [{"engine_id": "123-456"}]
    p.get_by_role("button", name="Start standard").wait_for()
    p.unroute("**/api/runtime/status")
    p.unroute("**/api/runtime/external")
    p.unroute("**/api/runtime/stop-external")
    p.locator(".sidebar-account").click()
    btn("Create Account")
    p.locator("input[type=email]").fill("test@example.com")
    p.locator("input[type=password]").fill("testing123")
    p.locator("button[type=submit]").click()
    p.locator(".nav-btn").nth(6).wait_for()
    nav(6)
    valid = json.dumps(
        {"nodes": [{"type": "LoraLoader", "widgets_values": ["example.safetensors"]}]}
    ).encode()
    p.locator("input[type=file]").first.set_input_files(
        dict(name="Sample.json", mimeType="application/json", buffer=valid)
    )
    p.get_by_text("Scanned", exact=False).wait_for()
    btn("Publish Private Version to Vault")
    p.get_by_text("Published sample", exact=False).wait_for()
    snap("admin")
    nav(0)
    p.locator(".wf-card").first.click()
    btn("Install v1.0")
    p.get_by_text("Installed v1.0", exact=False).wait_for()
    p.get_by_role("button", name="Reinstall v1.0").wait_for()
    btn("Back to Vault")
    p.get_by_placeholder("Search workflows...").fill("zzzz")
    btn("Clear filters")
    nav(4)
    p.locator("input[type=file]").set_input_files(
        dict(name="broken.json", mimeType="application/json", buffer=b"{")
    )
    p.get_by_text("Choose a valid", exact=False).wait_for()
    p.locator("input[type=file]").set_input_files(
        dict(name="test.json", mimeType="application/json", buffer=valid)
    )
    p.get_by_text("example.safetensors", exact=False).wait_for()
    snap("models")
    nav(5)
    p.locator(".wf-card").first.click()
    p.locator("dialog img").wait_for()
    p.keyboard.press("Escape")
    p.locator("dialog").wait_for(state="detached")
    p.locator('[title="Settings & Cloud Vault"]').click()
    p.locator("#gateway").fill("invalid")
    btn("Save Settings")
    p.get_by_text("Use local or", exact=False).wait_for()
    p.keyboard.press("Escape")
    for theme in ("dark", "alabaster", "espresso", "matcha"):
        assert p.locator("html").get_attribute("data-theme") == theme
        for width, height in [(1120, 720), (1440, 900), (850, 700), (520, 800)]:
            p.set_viewport_size({"width": width, "height": height})
            for i in range(7):
                nav(i)
                p.wait_for_timeout(80)
                layout((theme, width, i))
                if i == 0:
                    snap(theme + str(width))
        p.locator('[title="Switch Studio Theme"]').click()
        p.wait_for_timeout(50)
    nav(6)
    for tab in ["Users & Tiers", "VIP Keys", "Announcements"]:
        p.locator(".cat-pill").filter(has_text=tab).first.click()
        layout(tab)
    p.locator(".sidebar-account").click()
    btn("Sign Out")
    p.locator(".nav-btn").nth(6).wait_for(state="detached")
    print("Page and layout errors", errors)
    assert not errors
    b.close()
server.should_exit = True
thread.join(5)
tmp.cleanup()
