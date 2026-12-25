# ComfiO 0.2.8 local audit

The browser preview passed local integration checks. The Electron installer and live services still require independent verification.

## Findings and changes

| Area | Finding | Change |
| --- | --- | --- |
| Builds | Changing the active build could leave a running engine attached to another selection. Removing the last build left an old model path active. | Block switching a managed running build, rebind storage on removal and select one valid fallback. |
| Drives | Disconnected storage disappeared on reload. An unknown primary ID could clear the current selection. | Keep offline drives visible, reject invalid selections, refresh indexes on build changes and pin queued downloads to their original destinations. |
| Download queue | Duplicate jobs could write the same partial file. Short transfers could reach the completed state. Settings did not update concurrency until restart. | Deduplicate active paths, stage files separately, verify advertised lengths and apply worker changes at runtime. A file length check does not verify provenance or content. |
| Model search | Results used guessed download paths. Malformed JSON caused API failures. | Build links from returned repository files. Validate workflow structure and infer common loader destinations. Exact filename searches still depend on which repositories the search service returns. |
| Workflow Vault | Installation state could follow a user to a different build. Updates could move unrelated files with similar names. | Track the selected build and Vault, check file existence and back up only the target and tracked previous version. |
| Accounts | Changing the gateway could retain an old session. Version history exposed guide text in the local catalog. | Clear the session on gateway change, restrict history fields, serialize local key redemption and preserve timed VIP grants on unrelated changes. |
| Cloud Worker | Owner registration depended on an unverified email, and key redemption used an unconditional update. | Reserve new configured owner signups for verified OAuth and condition the database updates on a successful key claim. Verify these changes against a staging Worker before deployment. |
| Diagnostics | Plaintext credentials in log lines could be included in exported bundles. | Redact configured tokens and common credential patterns. Review bundles before sharing because paths and arbitrary log content can remain. |
| Interface | Long paths overflowed Setup, stale selections survived Vault changes, and key actions lacked feedback. | Rework navigation, onboarding, status indicators and responsive layout. Add native dialogs, model scan errors, gallery filtering, pagination and keyboard-accessible workflow cards. |
| Startup | Electron scanned drives before checking known Python installations. Vite and the local engine used different default ports. | Check known runtimes first, validate required imports and align local development defaults. |

## Verification

- `npm run build` passed for React and Electron. The Worker passed TypeScript checking.
- `npm test` passed 20 Python tests and 3 Worker helper tests. The system-changing installer test was skipped and now requires explicit opt-in.
- `python tests/smoke_ui.py` used Chrome, a temporary local account, a fixture build and a local media file. The test covered connecting the build, account creation, publishing, installing, searching, valid and invalid scans, media preview, dialog dismissal, invalid settings, admin tabs and sign-out.
- The layout check covered seven pages at 1120 × 720, 1440 × 900, 850 × 700 and 520 × 800 in each of four themes. It checked page errors and horizontal overflow on selected containers. It does not establish full accessibility compliance.
- The source browser preview passed `scripts\ComfiO-Preview.cmd --check-only`. It requires a local Python installation with FastAPI and Uvicorn.

- The single-file Windows preview passed --check-only and --check-ui after correcting the PyInstaller icon path and adding an Edge fallback. This check runs separately from the Electron installer test.

## Before a native release

1. Rebuild and test the Windows executable on a machine where Electron starts normally. Stock Electron and ComfiO both exited with 0x80000003 in the local test environment. The Windows workflow builds and checks the NSIS installer on a disposable runner. Check its result before distributing binaries.
2. Test a real ComfyUI build through startup, inference, restart and shutdown, including external process handling. The fixture did not run inference.
3. Verify remote sign-in, key redemption, R2 uploads and download permissions on a staging Worker. Test actual Hugging Face downloads and gated repositories. These checks used local fixtures and did not contact production services.
4. Review any manually customized model-path YAML before connecting a live build. ComfiO manages its own section. The preview uses separate account data but can modify a selected ComfyUI installation.
