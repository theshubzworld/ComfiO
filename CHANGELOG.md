# Changelog

All notable changes to **ComfiO** are documented in this file.

## v0.2.8 — 2026-12-25

- **Windows Release:** Published `ComfiO-Setup-0.2.8.exe` (NSIS installer) and `ComfiO-Portable-0.2.8.exe` built from `82c27cd`.
- **Setup & Drives:** Keep offline drives visible, reject invalid primary selections, block switching a managed running build, rebind storage on removal, and pin queued downloads to their original destinations.
- **Launchpad:** Verified external ComfyUI engine stop flow (`psutil` folder + PID confirmation) with clear safeguards when verification fails.
- **Download Queue & Model Search:** Deduplicate active paths, stage downloads separately, verify advertised content lengths, apply worker concurrency changes at runtime, and build links from real repository file results.
- **Workflow Vault & Accounts:** Scope install state to the active build and Vault, back up only the target and previous version, clear sessions on gateway changes, restrict version history fields, serialize local key redemption, and harden Cloud Worker OAuth owner signup and atomic key updates.
- **Diagnostics & UI:** Redact credentials in exported support bundles, add `VaultCover` fallback component, improve responsive layout across 4 themes (`dark`, `alabaster`, `espresso`, `matcha`), and refine Welcome / Setup / Launchpad ergonomics.
- **Brand & Site:** Added 7-layer Windows icon (`16..256`), social preview banner, `THIRD_PARTY_NOTICES.md`, and unified 4-theme GitHub Pages website.

## v0.2.7 — 2026-12-17

- Welcome first screen, unified Setup & Drives hub, Safe Unlink, and full-height Launchpad.

## v0.2.3 — 2026-12-16

- Bundled and embedded DB schema, `Promise.allSettled` startup resilience, and high port range.

## v0.2.2 — 2026-12-16

- AppData fallback rebind, depth-5 scan, and UI error/state guards.

## v0.2.1 — 2026-12-15

- Modern front-most Explorer folder picker.

## v0.2.0 — 2026-12-15

- Electron desktop shell, Obsidian Studio UI, and Builds landing experience.

## v0.1.0 — 2026-12-14

- Initial ComfiO Studio OS release (Unified Vault, Auth, Admin Studio, Windows Installer).
