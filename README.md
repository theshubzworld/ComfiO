<p align="center"><img src="desktop/ui/public/logo.png" width="100" alt="ComfiO logo"></p>

# ComfiO

ComfiO is a Windows desktop app for managing local ComfyUI installations, workflows, models and outputs. You can use it offline with a local Vault or connect a shared Vault hosted on Cloudflare.

**0.2.8 · Source preview** · [Setup](#run-from-source) · [Verification](#verification) · [License](LICENSE)

## What you can do

- **Setup & Drives** connects existing ComfyUI builds, switches the active build and configures model directories across drives.
- **Launchpad** starts and stops ComfyUI and shows the engine status and logs.
- **Workflow Vault** browses and installs versioned workflows. Local accounts and shared cloud accounts are separate.
- **Models** scans workflow JSON for model references, searches Hugging Face and queues downloads.
- **Gallery** previews local output. **Admin Studio** manages workflows, announcements, account tiers and VIP keys.

## Run from source

Use Windows x64, Node.js 22.23 or later, npm and Python 3.11–3.13. The commands below use PowerShell in the repository root. ComfiO uses your existing ComfyUI installation for generation. You can explore the UI without one.

```powershell
git clone https://github.com/theshubzworld/ComfiO.git
cd ComfiO
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
npm --prefix desktop/ui ci
npm run build
npm start
```

**Browser preview** — If Electron does not start, run `.\scripts\ComfiO-Preview.cmd` after building. It opens your default browser and starts a local service on the first available port from 17930. Close the terminal to stop it. For Vite development, set `COMFIO_DEV_BACKEND` to the running backend origin if it uses a different port.

### First run

1. Open **Setup & Drives** and select your ComfyUI folder. Connecting a build can change its `extra_model_paths.yaml`. Back up custom settings first. Leave the downloader hook unchecked to skip installing the custom node.
2. Choose your model folders and launch the selected build from **Launchpad**.
3. To manage your local Vault, register the first account. It receives administrator and VIP access. Guest access is available for free workflows.

**Stopping an external engine** — Choose **Launchpad → Stop external engine** and confirm the folder and process ID. Stopping interrupts renders and clears the queue. ComfiO uses psutil to verify the ComfyUI process on port 8188. If verification fails, use the original ComfyUI terminal.

## Data and privacy

| Mode | Default data directory |
| --- | --- |
| Electron on Windows | `%APPDATA%\ComfiO\user_data` |
| Browser preview script | `%LOCALAPPDATA%\ComfiO-Preview\user_data` |
| Direct Python launch from a Git checkout | `user_data\` in the repository |

These directories contain settings, sessions, optional Hugging Face credentials and local Vault data. Keep them private. Review diagnostic bundles for paths or personal log content before sharing. The local Vault is a development environment. Use the cloud service for shared workflow access control.

## Verification

Use the project Python environment for the tests. The browser check needs Google Chrome and runs with temporary data and a simulated ComfyUI build.

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install -r requirements-dev.txt
npm --prefix cloud ci
npm test
npm run check:cloud
npm run build
python tests/smoke_ui.py
.\scripts\ComfiO-Preview.cmd --check-only
```

The [Windows workflow](.github/workflows/windows.yml) builds and tests the installer on a disposable GitHub runner. Locally, the installer test is opt-in because it changes the machine's installation state. Run it only on a disposable Windows machine after packaging. Set `COMFIO_RUN_INSTALLER_TEST=1` for that test. See [verification notes](AUDIT.md) for outstanding release checks.

## Windows packaging

`npm run package:win` builds the NSIS installer and portable Electron executable in `dist\`. Both require a Python environment with the backend dependencies on the target PC. Activate the environment before launching or make its Python available on PATH. A portable executable does not include ComfyUI or models.

An alternative single-file Windows preview runs in an Edge or Chrome app window and bundles the backend. Install PyInstaller in the development environment and run `python installer/build_windows.py`. The preview is written to `release\Windows\`.

## Optional shared Vault

The Cloudflare Worker uses a D1 database and a private R2 bucket. For a local-only setup, skip this section.

1. Install the cloud dependencies with `npm --prefix cloud ci`. From `cloud\`, authenticate Wrangler, then run `npx wrangler d1 create comfio_db` and `npx wrangler r2 bucket create comfio-private-vault`.
2. In `cloud/wrangler.toml`, replace the D1 ID placeholder with your database ID. Keep the bucket private. Apply the schema with `npx wrangler d1 execute comfio_db --remote --file=schema.sql`.
3. Set a unique signing secret with `npx wrangler secret put JWT_SECRET`. Keep all real credentials out of Git. Configure Google or Discord OAuth for owner registration using the provider's client ID and secret. Register the Worker callback at `/api/auth/oauth/google/callback` or `/api/auth/oauth/discord/callback`. Set `ADMIN_EMAIL` to the owner's verified email after configuring OAuth.
4. Run `npx wrangler deploy`. In ComfiO settings, enter your Worker HTTPS URL as **Cloud Vault URL**. Test sign-in, publishing and tier permissions on a staging Vault before sharing it.

### Import an existing catalog

From the repository root, pass a folder containing `workflows_catalog.json` and the referenced files. You can also set `COMFIO_CATALOG_DIR`. Stop the app before importing locally. Choose the Vault directory that matches your launch mode.

```powershell
python scripts/migrate_v4_catalog.py --mode local --source ".\catalog" --vault-dir "$env:APPDATA\ComfiO\user_data\dev_cloud"
```

Cloud import requires an existing administrator with password login. Use `--mode cloud --source ".\catalog" --cloud-url https://your-worker.workers.dev --email you@example.com` and enter the password at the prompt.

## Source layout

| Directory | Purpose |
| --- | --- |
| [desktop/electron](desktop/electron) | Desktop shell and native dialogs |
| [desktop/ui](desktop/ui) | React and TypeScript interface |
| [desktop/core](desktop/core) | FastAPI backend, local Vault, downloads and process management |
| [cloud](cloud) | Worker, schema and deployment template |
| [custom_nodes](custom_nodes) | Optional ComfyUI downloader hook |
| [tests](tests) | Backend, Worker, packaging and browser checks |

## License

[MIT](LICENSE) © 2026 Shubz World. Third-party models, workflows and services have their own terms.
