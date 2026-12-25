<p align="center">
  <img src="docs/assets/og-banner.png" width="840" alt="ComfiO — Local-First ComfyUI Studio OS for Windows">
</p>

<h1 align="center">ComfiO</h1>

<p align="center">
  <strong>Connect. Launch. Manage. Create.</strong><br>
  A local-first Windows desktop hub for ComfyUI installations, multi-drive model folders, versioned Workflow Vaults, and Hugging Face model scanning.
</p>

<p align="center">
  <a href="https://github.com/theshubzworld/ComfiO/releases/tag/v0.2.8"><strong>Download v0.2.8</strong></a> ·
  <a href="https://theshubzworld.github.io/ComfiO/">Website</a> ·
  <a href="#run-from-source">Run from source</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="THIRD_PARTY_NOTICES.md">Notices</a> ·
  <a href="LICENSE">MIT License</a> ·
  <a href="https://buymeacoffee.com/shubzworld">Buy Me a Coffee</a>
</p>

## Download (Windows x64)

Official release builds are published on [GitHub Releases (`v0.2.8`)](https://github.com/theshubzworld/ComfiO/releases/tag/v0.2.8):

| Build | File | Size | SHA-256 |
| --- | --- | --- | --- |
| **NSIS Installer** | [`ComfiO-Setup-0.2.8.exe`](https://github.com/theshubzworld/ComfiO/releases/download/v0.2.8/ComfiO-Setup-0.2.8.exe) | 83,086,597 bytes | `08C65189F77B74FBF99C5F06E29A8E95A01E419F134291320CD1410BD77EFCF2` |
| **Portable Executable** | [`ComfiO-Portable-0.2.8.exe`](https://github.com/theshubzworld/ComfiO/releases/download/v0.2.8/ComfiO-Portable-0.2.8.exe) | 82,633,492 bytes | `CED730F077D0B82E551BD79CC4E50255150C31184CB55177A31ECD3B33E01580` |

Verify in PowerShell before running:

```powershell
Get-FileHash .\ComfiO-Setup-0.2.8.exe -Algorithm SHA256
```

> **Note:** Both executables are currently **unsigned** (Windows SmartScreen may display an *Unknown publisher* prompt). Verify the SHA-256 hash above first. Both builds require **Python 3.11–3.13** with `requirements.txt` installed on `PATH` (or activated before launch). ComfyUI and AI models are not bundled.

## What you can do

- **Setup & Drives** connects existing ComfyUI builds, switches the active build safely, and configures model directories across drives (keeping disconnected external drives visible).
- **Launchpad** starts and stops ComfyUI, streams engine logs, and verifies external processes on port `8188` via `psutil` before stopping.
- **Workflow Vault** browses and installs versioned workflows offline locally or through an optional self-hosted Cloudflare D1/R2 Vault.
- **Models** scans workflow JSON for model references, searches Hugging Face using real repository files, deduplicates active download paths, verifies advertised lengths, and adjusts concurrency live (`1–8` workers).
- **Gallery** previews local output with filtering and pagination. **Admin Studio** manages workflows, announcements, account tiers, and single-use VIP keys.
- **4 Studio Themes** (`dark`, `alabaster`, `espresso`, `matcha`) with redacted diagnostic bundles and no mandatory cloud accounts.

## Run from source

Use Windows x64, Node.js 22+, npm, and Python 3.11–3.13:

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

**Browser preview** — If Electron does not start, run `.\scripts\ComfiO-Preview.cmd` after building. It opens your default browser and starts a local service on the first available port from `17930`. Close the terminal to stop it.

### First run

1. Open **Setup & Drives** and select your ComfyUI folder. Connecting a build can change its `extra_model_paths.yaml` — back up custom settings first. Leave the downloader hook unchecked to skip installing the custom node.
2. Choose your model folders and launch the selected build from **Launchpad**.
3. To manage your local Vault, register the first account (receives administrator and VIP access). Guest access is available for free workflows.

**Stopping an external engine** — Choose **Launchpad → Stop external engine** and confirm the folder and PID. ComfiO uses `psutil` to verify the ComfyUI process on port `8188`. If verification fails, stop it from the original ComfyUI terminal.

## Data and privacy

| Mode | Default data directory |
| --- | --- |
| Electron on Windows | `%APPDATA%\ComfiO\user_data` |
| Browser preview script | `%LOCALAPPDATA%\ComfiO-Preview\user_data` |
| Direct Python launch from checkout | `user_data\` in the repository |

These directories contain settings, sessions, optional Hugging Face credentials, and local Vault data. Keep them private. Exported diagnostic bundles redact configured tokens and common credential patterns, though paths and arbitrary log lines may remain.

## Windows packaging

```powershell
npm run package:win
```

Builds `ComfiO-Setup-<version>.exe` (NSIS) and `ComfiO-Portable-<version>.exe` in `release\`.

## Optional shared Vault

The Cloudflare Worker uses a D1 database and a private R2 bucket. Skip this section for local-only use.

1. Run `npm --prefix cloud ci`. From `cloud\`, authenticate Wrangler and run `npx wrangler d1 create comfio_db` and `npx wrangler r2 bucket create comfio-private-vault`.
2. Replace the D1 ID placeholder in `cloud/wrangler.toml`. Keep the bucket private. Apply schema: `npx wrangler d1 execute comfio_db --remote --file=schema.sql`.
3. Set a unique secret: `npx wrangler secret put JWT_SECRET`. Configure Google or Discord OAuth (`/api/auth/oauth/google/callback` or `/api/auth/oauth/discord/callback`) and set `ADMIN_EMAIL` for owner registration.
4. Run `npx wrangler deploy`, then set **Cloud Vault URL** in ComfiO settings.

### Import an existing catalog

```powershell
python scripts/migrate_v4_catalog.py --mode local --source ".\catalog" --vault-dir "$env:APPDATA\ComfiO\user_data\dev_cloud"
```

## Source layout

| Directory | Purpose |
| --- | --- |
| [`desktop/electron`](desktop/electron) | Desktop shell and native dialogs |
| [`desktop/ui`](desktop/ui) | React and TypeScript interface |
| [`desktop/core`](desktop/core) | FastAPI backend, local Vault, downloads, and process management |
| [`cloud`](cloud) | Optional Cloudflare Worker, D1 schema, and deployment template |
| [`custom_nodes`](custom_nodes) | Optional ComfyUI downloader hook |
| [`installer`](installer) | Windows packaging scripts |
| [`docs`](docs) | Unified 4-theme GitHub Pages website |

## License

[MIT License](LICENSE) © 2026 Shubz World. See [Third-Party Notices](THIRD_PARTY_NOTICES.md) for bundled dependencies and external services.

<p align="center">
  Made by <a href="https://github.com/theshubzworld">Shubz World</a> ·
  <a href="https://buymeacoffee.com/shubzworld">Buy Me a Coffee</a> ·
  <a href="https://theinstadna.com">theinstadna.com</a>
</p>
