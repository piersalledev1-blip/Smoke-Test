# Smoke Test architecture

## Components

- **Desktop shell:** Tauri v2 starts the FastAPI child process, waits for its real health endpoint, offers a controlled restart command, and terminates the process on exit.
- **Frontend:** React + TypeScript dashboard for run intake, run history, reports, agent configuration and usage.
- **API:** FastAPI on loopback only. SQLite persists runs, provider routes and usage.
- **Execution worker:** Node Playwright browser inspection in a visible Chromium window. Website runs capture rendered page state, responsive layout measurements, safe control outcomes, synthetic form-field validation, console errors, uncaught exceptions and failed requests. Contact form submit buttons are recorded but never activated. Uploaded source projects are stored and safely unpacked but never executed by the API.
- **Model router:** per-agent ordered provider chains for OpenRouter, NVIDIA and Gemini. Each agent can store its own provider credential in the OS keyring; optional shared credentials are supported.
- **Observability:** provider requests, token counts and errors are persisted. Costs and remaining quota are null until reliable provider-specific integrations are implemented.
- **Orchestration:** Laya is the intended decision coordinator. Its local service/model must be online and configured before any agent decision or handoff is claimed. Agent roles can share one configured model using different role prompts.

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


## Website testing modes

- URL audits always run in visible Chromium so the user can watch the browser navigate and interact with the target. Website tests do not run headlessly.
- The viewport matrix is 1440×900, 1280×800, 1024×768, 768×1024, 430×932, 390×844 and 360×800. Layout checks are repeated before a responsive issue is confirmed; screenshots are saved selectively for initial state, discovered dialogs and confirmed issues.
- The worker inventories visible buttons, tabs, summaries, menus and dropdowns. It uses stable control identities so opening a dialog does not shift the target list, scrolls controls into view, and allows at most one verified retry after a click timeout.
- Contact forms receive synthetic field values only. Native required-field validity is measured before and after filling. Submit controls are recorded but never activated; forms opened during testing are closed before the next page control is tested.
- Same-origin pages are discovered and visited within a bounded crawl. Publicly delivered HTML, loaded scripts/styles, images, fonts and icons are saved into a local static copy. This does not include server-side code, private APIs, or resources inaccessible to the browser.
- Screenshots are captured selectively. Automated vision-model interpretation of screenshots is not yet connected; current issue checks use DOM/control state, runtime errors and layout measurements.
