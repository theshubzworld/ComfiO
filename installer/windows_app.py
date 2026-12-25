"""Single-file Windows entry point for the ComfiO local desktop app."""
import ctypes
import json
import multiprocessing
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from urllib.request import build_opener, ProxyHandler


def browser_exes():
    found = []
    for vendor, browser, exe in (("Google", "Chrome", "chrome.exe"), ("Microsoft", "Edge", "msedge.exe")):
        for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if not os.environ.get(key):
                continue
            path = Path(os.environ[key]) / vendor / browser / "Application" / exe
            if path.is_file() and str(path) not in found:
                found.append(str(path))
    if not found:
        raise RuntimeError("Install Microsoft Edge or Google Chrome to open ComfiO.")
    return found


def open_window(browsers, folder, url, check):
    failures = []
    for browser in browsers:
        name = Path(browser).stem
        profile = folder / ("window" if name == "chrome" else "window-" + name)
        args = [browser, "--user-data-dir=" + str(profile), "--no-first-run",
                "--no-default-browser-check", "--disable-background-mode"]
        try:
            if check:
                result = subprocess.run(
                    args + ["--headless", "--dump-dom", "--virtual-time-budget=4000", url],
                    capture_output=True, timeout=35, creationflags=subprocess.CREATE_NO_WINDOW,
                )
                code = result.returncode
                if not code and (b"Set up your studio" not in result.stdout or b"Workflow Vault" not in result.stdout):
                    raise RuntimeError(f"{name} opened but the ComfiO interface did not render.")
            else:
                code = subprocess.Popen(args + ["--app=" + url, "--window-size=1480,940"]).wait()
            if code == 0:
                return
            failures.append(f"{name} exited with 0x{code & 0xffffffff:08X}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{name}: {exc}")
    raise RuntimeError("Could not open ComfiO. " + " / ".join(failures))


def run(folder, check):
    import uvicorn
    import state

    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    state.ROOT_DIR = str(root)
    state.DESKTOP_DIR = str(root / "desktop")
    state.CORE_DIR = str(root / "desktop/core")
    state.USER_DATA_DIR = str(folder / "user_data")
    os.environ["COMFIO_USER_DATA_DIR"] = state.USER_DATA_DIR
    os.environ["COMFIO_UI_DIST"] = str(root / "desktop/ui/dist")
    os.environ.pop("COMFIO_LAB_ROOT", None)
    for resource in ("cloud/schema.sql", "desktop/ui/dist/index.html", "custom_nodes/z_comfio_smart_dl/__init__.py"):
        if not (root / resource).is_file():
            raise FileNotFoundError(resource)
    import main

    browsers = browser_exes()
    # Reserve the port until the HTTP server takes ownership.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        for port in range(17930, 17971):
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            raise RuntimeError("No free ComfiO port found.")
        url = f"http://127.0.0.1:{port}/"
        config = uvicorn.Config(main.app, loop="asyncio", http="h11", ws="none",
                                log_config=None, access_log=False, timeout_graceful_shutdown=3)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("ComfiO could not start its local service.")
                time.sleep(0.05)

            opener = build_opener(ProxyHandler({}))
            def get(route):
                with opener.open(url + route.lstrip("/"), timeout=10) as response:
                    return response.read()

            health = json.loads(get("api/health"))
            if health.get("app") != "ComfiO Studio OS":
                raise RuntimeError("Unexpected local service.")
            if check:
                for route in ("auth/session", "store/catalog", "instances", "runtime/status", "gallery"):
                    result = json.loads(get("api/" + route))
                    if result.get("success") is False:
                        raise RuntimeError("Check failed for " + route)
                assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', get("").decode())
                if len(assets) < 2 or not all(get(asset) for asset in assets):
                    raise RuntimeError("Incomplete UI bundle")
                if "--check-ui" in sys.argv:
                    open_window(browsers, folder, url, True)
                return
            open_window(browsers, folder, url, False)
        finally:
            server.should_exit = True
            thread.join(5)


def start():
    check = "--check-only" in sys.argv or "--check-ui" in sys.argv
    home = Path(os.environ["LOCALAPPDATA"]) / "ComfiO-Preview"
    try:
        if check:
            with tempfile.TemporaryDirectory(prefix="comfio-check-", ignore_cleanup_errors=True) as temp:
                run(Path(temp), True)
        else:
            # Avoid opening a second backend against the same local Vault.
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.restype = ctypes.c_void_p
            mutex = kernel.CreateMutexW(None, False, r"Local\ComfiO-Preview-Window")
            if not mutex:
                raise ctypes.WinError(ctypes.get_last_error())
            if ctypes.get_last_error() == 183:
                ctypes.windll.user32.MessageBoxW(None, "ComfiO is already open.", "ComfiO", 64)
                return 0
            home.mkdir(parents=True, exist_ok=True)
            run(home, False)
        return 0
    except Exception as exc:
        if check:
            Path(tempfile.gettempdir(), "ComfiO-check-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        else:
            ctypes.windll.user32.MessageBoxW(None, str(exc), "ComfiO startup error", 16)
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(start())
