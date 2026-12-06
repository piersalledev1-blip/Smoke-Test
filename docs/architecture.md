# Smoke Test architecture

## Components

- **Desktop shell:** Tauri v2 starts the FastAPI child process, waits for its real health endpoint, offers a controlled restart command, and terminates the process on exit.
- **Frontend:** React + TypeScript dashboard for run intake, run history, reports, agent configuration and usage.
- **API:** FastAPI on loopback only. SQLite persists runs, provider routes and usage.
- **Execution worker:** Node Playwright browser inspection. Uploaded source projects are stored and safely unpacked but never executed by the API.
- **Model router:** per-agent ordered provider chains for OpenRouter, NVIDIA and Gemini. Each agent can store its own provider credential in the OS keyring; optional shared credentials are supported.
- **Observability:** provider requests, token counts and errors are persisted. Costs and remaining quota are null until reliable provider-specific integrations are implemented.
- **Orchestration:** Laya status checks the local Ollama service and configured model. Its custom decision endpoint remains disabled until the local interface is validated.

## Agent contracts

1. Inspection: observe application state and produce structured findings.
2. Repair: propose or apply a patch only to a copied source workspace and only after permission and sandbox validation.
3. Verification: independently rerun tests and compare findings.

## Run lifecycle

queued -> running -> completed | failed | blocked

All transitions and reports are persisted. The UI polls the local API and does not invent agent activity.

## Input permissions

- URL: inspect a reachable HTTP(S) target; private and loopback destinations are blocked by default, including browser redirects and subrequests. No remote source edits.
- Source ZIP: enforce upload/expansion limits, reject traversal and symlinks, then extract into a dedicated workspace. No untrusted build scripts are executed.
- APK: store input; Android test capability remains blocked until emulator setup is validated.

## Secrets

Provider keys are stored in the OS keyring, scoped by agent and provider. Shared credentials are optional. SQLite stores provider/model metadata only. The API never returns secret values.
