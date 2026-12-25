# Third-Party Notices

ComfiO is released under the [MIT License](LICENSE). Third-party software, libraries, models, workflows, and external services remain under their own respective licenses and terms.

## Core Runtime & UI Dependencies

- **Electron** (`MIT`) — Desktop shell for Windows.
- **React & React DOM** (`MIT`) — User interface library.
- **Vite** (`MIT`) — Frontend build tool and dev server.
- **TypeScript** (`Apache-2.0`) — Static typing and compilation.
- **Lucide Icons (`lucide-react`)** (`ISC`) — Icon set used across the interface.
- **electron-builder** (`MIT`) — Windows NSIS installer and portable packaging.

## Python Backend Dependencies

- **FastAPI** (`MIT`) — Local API server.
- **Uvicorn** (`BSD-3-Clause`) — ASGI server.
- **Pydantic** (`MIT`) — Request and configuration validation.
- **httpx** (`BSD-3-Clause`) — HTTP client for downloads and Hugging Face / Cloud Vault requests.
- **PyYAML** (`MIT`) — Safe `extra_model_paths.yaml` reading and updating.
- **psutil** (`BSD-3-Clause`) — Process verification for stopping external ComfyUI engines.

## External Tools & Services (Not Bundled)

- **ComfyUI** (`GPL-3.0`) — ComfiO connects to your existing local ComfyUI installation; ComfyUI is not bundled in ComfiO installers.
- **Python** (`PSF`) — Required on the target machine for the Electron installer/portable backend.
- **Hugging Face** — Model search and downloads follow each model repository's license and gated-access terms.
- **Cloudflare Workers / D1 / R2** — Optional self-hosted shared Vault backend governed by Cloudflare's terms of service.
