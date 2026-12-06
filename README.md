# Smoke Test

Autonomous application testing and repair workspace. Local-first architecture: Tauri desktop shell, React + TypeScript UI, FastAPI service, browser execution worker, and provider router.

## Current build

- React + TypeScript dashboard with overview, run history, agent workspace, and local provider settings.
- FastAPI backend with persistent SQLite run history and health reporting.
- Website inspection worker based on Playwright.
- Source ZIP intake into a separate workspace. Supplied source is not executed or modified.
- APK intake with an explicit emulator-not-configured state.
- Provider credential storage through the operating-system keyring. No plaintext fallback.
- Each agent can have its own provider credentials; secrets are stored in the OS keyring.
- Ordered provider/model fallback is available per agent, with request/token/error usage records.
- Laya service status is exposed separately and decision calls remain disabled until its local endpoint contract is validated.

## Run locally

Backend:
    cd backend
    python3 -m venv .venv
    . .venv/bin/activate
    pip install -r requirements.txt
    python -m uvicorn smoke_test.main:app --host 127.0.0.1 --port 8000 --reload

Frontend:
    cd frontend
    npm install
    npm run dev

The frontend includes the Node Playwright package. On Linux, Playwright needs a compatible Chromium binary; the worker can use the cached Playwright Chromium or PLAYWRIGHT_CHROMIUM_EXECUTABLE.

Open http://127.0.0.1:5173.

Desktop shell source is under src-tauri/. From the project root, run npm run desktop:dev after installing the Tauri Linux prerequisites. The current laptop is missing WebKitGTK 4.1 and librsvg development packages, so the desktop binary has not been compiled.

## Safety boundaries

- Website runs accept HTTP(S) URLs and enforce public-network checks by default. Set SMOKE_TEST_ALLOW_LOCALHOST=1 only for local development.
- Uploaded source archives are extracted with path traversal protections and never executed by the API.
- APK files are stored as test inputs; Android test capability stays blocked until emulator setup is validated.
- Repair operations require explicit approval and an isolated execution environment.
- Provider keys are stored in the OS keyring only. If no secure keyring is available, saving credentials fails closed.

See docs/architecture.md and docs/implementation-status.md for the build status.
