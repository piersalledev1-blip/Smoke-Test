# Implementation status

## Implemented and locally validated

- React + TypeScript desktop-oriented frontend with responsive overview, test history, agent workspace, run detail, provider settings and usage views.
- FastAPI backend with SQLite persistence, real health status, URL/project/APK intake and structured run reports.
- Website inspection worker using Node Playwright: selectable visible-browser (default) and headless-background modes; seven responsive viewport sizes; screenshot evidence; control inventory; safe button/tab/summary/same-origin link interaction; synthetic form-field entry and native validation inspection; console errors, uncaught page errors and failed requests.
- Run detail drawer displays the captured screenshots through a path-validated local evidence endpoint.
- Private/loopback network targets are blocked by default; browser subrequests and redirects are checked again.
- ZIP uploads are size-limited, checked for path traversal and symlinks, then extracted to a separate workspace. Uploaded code is not executed.
- APK uploads are stored but remain blocked until Android Emulator/Appium is installed and validated.
- Three independent agent provider/model priority chains are persisted.
- Per-agent provider credentials are stored in the OS keyring; shared credentials are optional. Secrets are never returned to the frontend.
- OpenRouter, NVIDIA and Gemini adapters support model calls and bounded provider fallback.
- Provider request, token and error usage is recorded. Cost and remaining quota remain explicitly unavailable until reliable provider-specific quota/pricing integrations are added.
- Laya status endpoint checks the local Ollama service and requested model. Decision calls remain disabled until the custom endpoint contract is verified.
- Tauri v2 shell scaffold starts FastAPI, waits for a real health response, exposes a controlled restart command, and terminates its child process on exit. The resource map includes the backend modules and Playwright packages.

## Local verification completed

- The 10-site benchmark is present for offline evaluation. The Summit Travel mobile-menu case was detected with 0.95 confidence and browser/source evidence; the agent run still needs full coverage disposition.
- Frontend TypeScript + Vite production build passes.
- Backend unittest suite: 129 tests passing, including provider fallback, bounded JSON payloads, coverage normalization, malformed settings, shared credentials, and browser interaction evidence.
- Playwright browser run against https://example.com completed and produced a structured report and screenshot.
- Playwright UI checks passed for desktop and 390px mobile viewport; no horizontal overflow and no browser console/page errors.
- Visual/background mode integration passed against https://example.com: visual reported visible_browser=true, background reported visible_browser=false, and both produced 15 screenshots each, including desktop/mobile scroll-position evidence.
- Dashboard UI test confirmed Visual is the default and the mode switch toggles in both directions.
- Evidence gallery test confirmed all 15 screenshot images load through the local API. The controlled UI fixture produced 29 screenshots while exercising 14 safe interactions and detected its intentional 360px overflow. A separate form fixture confirmed synthetic field filling, select/checkbox interaction and required-field validation without submission.
- Settings UI rendered all three independent agent routes; backup route creation was exercised.
- OS keyring test saved, read, and removed a non-secret diagnostic value successfully.

## Not yet completed / requires additional access or validation

- Tauri CLI and v2 source scaffold are present, but the desktop binary has not been compiled or launched. Tauri diagnostics confirm WebKitGTK 4.1 and librsvg development packages are missing; apt simulation reports dependency conflicts, so no system packages were changed.
- Packaged backend Python runtime/dependencies are not bundled yet; current Tauri startup uses the local backend virtual environment in development and system Python as a packaged fallback.
- Laya's custom /v1/systemone request/response contract is not verified; local Ollama was offline during inspection.
- Live provider calls and real quota data require the user's own API credentials and selected model IDs.
- Screenshot capture is implemented, but vision-model interpretation of screenshots is not yet connected. The current visual inspector uses DOM/control state and recorded screenshots. The worker blocks form submissions and all non-GET/HEAD/OPTIONS requests during tests; this may limit sites that use POST for read-only API/GraphQL queries.
- Source-code repair and independent verification require a hardened sandbox worker; the current upload path intentionally does not execute untrusted project code.
- Android emulator/Appium is not installed or validated.
- Smoke Test is tracked on GitHub `main`; the latest validated fixes are being prepared for the next push.

No provider connection, repair, Android run, or packaged desktop build is marked successful without runtime evidence.

## Visual run workspace and live Playwright events — 6 December 2026

- Reworked the dashboard to a light neutral surface with a blue accent. Red and green are reserved for removed and added code lines in the diff viewer.
- The run drawer now has Test activity and Code changes views. A new run-events table/API streams actual worker phases (navigation, viewport checks, screen visits, interactions, forms and completion) into the activity feed while Playwright runs.
- Website testing still checks seven responsive sizes through DOM measurements, but no longer saves a screenshot at every size, scroll position, and successful click. It keeps the initial screenshot and captures extra evidence only when a defect or failed interaction is found.
- Visual and Background dashboard runs against https://example.com completed with HTTP 200. Both recorded seven viewport checks, one initial screenshot and 15 live run events; Visual reported visible_browser=true and Background reported false. The app opens back in Visual mode.
- Validation: frontend production build, Node syntax check, Python compileall and six targeted unittests passed.
- The Code changes view only renders actual report diffs and explicitly says when a run changed no source. The source repair and automatic debug → retest loop are still not implemented; ZIP uploads remain blocked pending a safe runner. Saved repair/inspect/verify routes still contain placeholder `test/...` model IDs, so a real model-generated patch cannot be verified yet.
- No dependencies were installed. Root filesystem space was about 950 MB free during the work.

## Exploratory screen discovery and readable reports — 6 December 2026

- The website worker now discovers and visits up to ten first-level, same-origin links by default (configurable up to 20), while skipping external and obviously sensitive/destructive destinations. It records each visited screen's URL, title, headings and HTTP status, and captures a screen screenshot.
- The run detail drawer now presents visited screens, viewport/interactions coverage, findings with expected/actual results and reproduction steps, and screenshot evidence. The raw report remains available under a collapsed Technical report section.
- Safe interaction failures are now recorded as findings with the target URL, click step, expected behavior and actual automation error.
- Verification on the laptop: Node syntax check, Python compileall and frontend TypeScript/Vite production build passed. Provider-router unittest subset passed (2 tests).
- End-to-end Visual run against https://example.com completed with HTTP 200, visible_browser=true, one discovered/visited screen, seven viewport checks, 15 screenshots and zero findings. Background run completed with HTTP 200, visible_browser=false and the same viewport/screenshot counts.
- The bounded crawl was also verified directly against https://httpbin.org/: three same-origin screens visited (HTTP 200) and 17 screenshots captured. This confirms worker-level link discovery; the app's end-to-end runs above used example.com. The crawl checks first-level links only. Safe control and form exercise currently runs on the entry screen; linked screens are navigated and screenshotted but their controls are not yet exercised. Screenshot interpretation by a vision model and live in-dashboard phase progress remain incomplete, and risky controls/forms remain deliberately unsubmitted.
- The controlled local Northstar fixture was inspected by the worker in Background mode: HTTP 200, 14 safe interactions, and 29 screenshots. Its intentional overflow was reported with a reproduction step (set viewport to 360×800), expected result (no horizontal overflow), actual result (document 382px wide), and screenshot reference.
- Full API tests were not run because several tests mutate the active run database and OS keyring; pytest is not installed in the active environment. No dependencies were installed. Root filesystem space remained critically low at approximately 954 MB free after verification.

## Visual-only website runs — 6 December 2026

- Removed the Background run option from the dashboard. The website form now explains that Chromium opens on screen and streams each page, interaction and check.
- Narrowed the dashboard API client to create visual runs only; the backend rejects non-visual mode values, and the Playwright worker always launches headed Chromium.
- Validation: frontend production build passed; backend compile and Node syntax checks passed; the targeted API test confirms that background and hidden run modes are rejected.
- Live laptop verification: launched the Northstar fixture on a localhost-only test port, then completed two visible Playwright runs. Each reported one page, 14 safe interactions, seven responsive measurements, one 360px overflow finding, and evidence screenshots. The second run was completed after the visual-only change and showed “Visible browser” in the drawer. No headless website run was used.
- The fixture remains local and is not exposed publicly. The laptop has under 1 GB free, so no packages or large artifacts were added.

## Visible source repair workflow — 6 December 2026

- Project ZIP uploads now queue a source workflow instead of being immediately marked blocked. Uploads are capped at 25 MB compressed, 75 MB expanded and 2,000 files to limit disk use.
- The current source runner supports static websites with an `index.html`. It serves the extracted copy from a temporary loopback-only static server, runs the existing headed Playwright audit, and never executes project build scripts or server-side code. Browser requests from the source project are restricted to that temporary page origin.
- The Inspect agent receives the source inventory and browser report. The Repair agent may propose full contents for existing HTML/CSS/JS/MJS files only. A separate Verify agent must approve each proposed patch before it is written. Actual unified diffs are streamed into the Code changes panel; after approval, the workflow launches a visible Playwright retest. It allows at most two repair iterations and reports verified only when the final retest has no findings.
- Original ZIP uploads remain intact; changes are written only into the extracted workspace copy. Unsafe paths, symlinks, non-source extensions, large files, and unsupported project types are rejected.
- End-to-end source-upload check using the Northstar fixture: baseline visible audit completed with HTTP 200, one screen, 14 safe interactions, seven viewport checks, one finding (382px document width at 360px), and two screenshots. The run then stopped before source edits because no role has a working model ID and API key. The app's Agents page currently reports Inspect, Repair and Verify as SET UP. No patch, reviewer approval, or post-fix retest is claimed for that run.
- Validation: frontend production build, Python compile, Node syntax check, four targeted backend/source workflow tests, and `git diff --check` passed.
- No dependencies were installed. The source fixture and all browser testing remain local.

## AI decision model and live agent routing — 6 December 2026

- Added a separate Decision model route and configuration card. Existing three-agent saved settings are upgraded with a Decision route when read.
- The source repair workflow now invokes the configured Decision model after the baseline audit, specialist inspection, independent patch review and each visible retest. Each choice and reason is recorded in the run report and live event feed.
- Decision outputs are constrained to stage-specific allowed actions. The model cannot declare completion while audit findings remain, and code is only applied after the separate Verify agent approves it. An applied patch must be followed by visible Playwright retesting.
- Validation: 21 backend unittests passed, frontend TypeScript/Vite production build passed, Python compileall passed, and `git diff --check` passed. The running app visibly displayed the four agent roles and its settings API returned the Decision route.
- Live model-generated code changes were not verified because the local keyring has no configured provider credentials. Current `test/...` model IDs are placeholders; configure real model IDs and separate provider keys for Decision, Inspect, Repair and Verify in Agents before starting a source repair run. No API keys were entered in chat.
- No dependencies were installed.


## Verified URL source capture and safe interaction update — 6 December 2026

- Reviewed [Officialay12/Fetch-v1](https://github.com/Officialay12/Fetch-v1). Its extraction path fetches public HTML, follows linked CSS and JavaScript, extracts inline code and metadata, maps images/fonts/icons, and exports the results. Its README also calls out limits for bot-protected, authenticated, and client-rendered sites. Smoke Test already uses the rendered browser network to preserve loaded public assets; the local snapshot is explicitly a public-delivery copy, not a recovery of private server code.
- URL runs save the captured page tree and loaded public assets locally, including CSS, JavaScript, images and fonts. Source scope and truncation caps are recorded. The current Meister run saved 3 screens and 14 assets; 6 unique rendered image crops include the logo.
- The visible Playwright flow now assigns stable IDs to controls before interactions, so controls inserted by an opened modal cannot shift the remaining targets. It scrolls controls into view and retries a timed-out click at most once after verifying the target. The latest run exercised 14 controls with no retries or inconclusive outcomes.
- Contact forms are never submitted. The latest run filled 7 synthetic fields, measured native validation from invalid to valid, recorded the submit button as deliberately not activated, saved 0 submit events, and confirmed the quote dialog was closed. No contact or WhatsApp message was sent.
- Latest visible run: Meister website, 3 same-origin screens, 56/56 repeat-confirmed layout checks across the viewport matrix and one quote-dialog state, responsive score 100/100, 0 confirmed findings, 14 assets and 6 unique crops. Local copy: <code>/home/airgyl/Desktop/Smoke Test Captures/79a75bc9-b162-4def-8d13-edc506bde548</code>.
- Run drawer shows a collapsed per-form report with field names, synthetic values, required status, validation before/after, and an explicit submit-not-activated result.
- Agent work was not claimed: Laya was offline and Inspect was not configured, so this run is Playwright evidence only. The Fetch-v1 review does not change that agent setup blocker.
- Root filesystem remained critically low (about 820 MB free); no dependencies were installed and no prior runs, images, or project files were deleted.
- Validation after the final safety change: Node syntax check passed. Full backend tests and frontend production build were run earlier in this pass (25 tests passed; build passed); rerun after the last worker/form behavior edits before marking the final code validation complete.

## Ten-site agent benchmark fixtures — 6 December 2026

- Created ten independent broken static sites in `test-fixtures/benchmark/sites/` and one ZIP package per site in `test-fixtures/benchmark/packages/`.
- Defect classes cover responsive overflow, fixed-footer overlap, low contrast, broken navigation, inaccessible controls/focus, weak form validation/feedback, nonfunctional mobile menu, distorted imagery, modal focus/Escape handling, and dropdown stacking context.
- Human-only expected defects are recorded in `test-fixtures/benchmark/ground-truth/manifest.json`. Never include this manifest in agent inputs.
- The benchmark is prepared but has not been run by the agents.

## Agent connectivity gate — 6 December 2026

- OS keyring is available, but there are zero configured credentials for Inspect, Repair, Verify, or shared OpenRouter/NVIDIA/Gemini routes. Saved agent model IDs remain `test/...` placeholders.
- The local `laya:latest` model exists. Ollama was started and its model inventory confirms the model is installed.
- The user's Laya launcher and chat page document the multipart `POST /v1/systemone` interface. A minimal request to that endpoint returns HTTP 400 (`invalid character '-' in numeric literal`). The model rejects `/api/chat` because it does not support chat. Therefore Laya is not yet operational through Smoke Test; do not start agent runs or silently substitute another decision model.
- The current Smoke Test decision adapter still targets `/api/chat`, so it is incompatible with the installed decision-only Laya model. Resolve the documented `/v1/systemone` request contract before enabling the agent benchmark.
- No website testing was performed by ChatGPT. The benchmark remains queued for the autonomous Inspect → Laya coordination → Repair → Verify → visible retest workflow.

## Secure provider settings and mandatory Laya gate — 6 December 2026

### API-key settings

- Confirmed the backend uses the OS keyring (`keyring` ChainerBackend with SecretService and libsecret backends). A temporary non-provider secret write/read/delete probe succeeded; the probe value was deleted immediately.
- API-key input now uses Pydantic `SecretStr`. Length validation happens without echoing invalid input in FastAPI validation errors. Keyring write failures return a generic message and never include exception contents that might contain sensitive data.
- Keys are stored under the local `smoke-test` keyring service, scoped by agent/provider. Settings responses expose only configured/not-configured metadata, never secret values. Secrets are not stored in SQLite, frontend storage, run reports, or sent to Laya.
- The frontend has password-type key fields, explicit Save, per-route Test, Remove key, backup-priority removal, model ID fields, and ordered provider priorities. Keys clear from the input after a successful save.
- Added `/api/settings/preflight`, reporting secure-store availability, Laya's live decision status, model-ID presence, credential presence, and readiness for Inspect, Repair, and Verify without returning secrets.
- Old placeholder model IDs beginning with `test/` are now shown as blank/unconfigured, so they cannot be mistaken for usable models.

### Laya enforcement

- Replaced the incorrect generic Ollama `/api/chat` adapter with the documented Laya decision-only multipart interface: `POST http://127.0.0.1:11434/v1/systemone`, with `state` and `questions` fields.
- Laya is now considered ready only after its configured model is present AND the decision endpoint returns a valid structured `action`/`reason` response to a live health probe. Model presence alone no longer marks Laya ready.
- Laya must authorize run start, every specialist handoff, URL Inspect handoff, and repair/verification workflow decisions. URL runs require Inspect readiness; source repair requires Inspect, Repair, and Verify readiness. Direct specialist invocation also requires Laya authorization. The backend fails closed when Laya is unavailable, rejects a decision, or returns an invalid action.
- Source-project workers repeat the Laya and specialist readiness gate before any browser testing begins. No site testing starts if setup is incomplete.

### Verified local state

- OS keyring write/read/delete probe: passed; SecretService and libsecret are the configured backends.
- Existing keyring metadata indicates an OpenRouter credential is stored for Inspect. Its value was not read or exposed. It is not yet verified against the provider because the Inspect model ID is blank. Repair and Verify currently have no configured credentials.
- Current model IDs for all three specialist routes are blank after removal of old placeholders. User can enter model IDs and API keys in the Agents settings screen.
- Local Ollama is responding and `laya:latest` is installed. However, the documented `/v1/systemone` decision endpoint currently returns HTTP 400 (`invalid character 's' looking for beginning of value`). Therefore Laya's decision readiness is false and autonomous runs are intentionally blocked. Do not bypass Laya or substitute a different decision model. The local Ollama build/endpoint contract still needs repair.
- A live API preflight confirmed `secure_store_available=true`, `laya.enabled=false`, Inspect key present but model missing, Repair/Verify keys and models missing, and overall readiness false. A URL-run gate request returned HTTP 503 before creating a run.
- Backend unittest suite: 31 tests passed, including secret redaction, secure-key metadata, Laya mandatory gate, Laya run veto, Laya decision adapter, provider fallback, and source-workflow safety. Python compileall, Node syntax check, frontend TypeScript/Vite production build, and `git diff --check` passed.
- No benchmark website was run by the agents. During initial integration checking, one example.com run was inadvertently triggered before the new backend gate had been reloaded; it completed, and its run record and generated evidence were removed immediately. The ten benchmark fixtures were not run.
- Backend restarted with the new code. It is listening on `127.0.0.1:8000`; frontend Vite remains available. Existing older queued run-history entries were left untouched.


## Provider key verification before saving — 6 December 2026

- Replaced the direct-save credential flow with a mandatory provider verification step for OpenRouter, NVIDIA, and Google Gemini. Verification calls each provider's authenticated model-catalogue endpoint and returns a model count plus a bounded list of model IDs/names.
- The verification request uses the submitted key in memory only. It does not write to the operating-system keyring, SQLite, browser storage, logs, or response payloads. Provider errors are sanitized and do not include response bodies or submitted secrets.
- The settings UI now requires **Verify connection** before **Save verified key** appears. A successful check displays the available model count and model suggestions. Editing the key or changing provider invalidates the check.
- The save endpoint independently repeats provider verification before writing to the OS keyring. This prevents callers from bypassing the UI and ensures failed, timed-out, or malformed provider responses cannot store a key. An existing key is only overwritten after the replacement key passes verification and the user explicitly saves it.
- Provider-specific verification adapters were added for OpenRouter, NVIDIA, and Gemini. OpenRouter authenticates against its protected `/api/v1/key` endpoint before reading the public model catalogue; NVIDIA uses its authenticated `/v1/models` endpoint; Gemini uses `x-goog-api-key` and paginates its model list. Malformed catalogue payloads, invalid credentials, provider errors, and timeouts fail closed.
- Tests cover provider model counts and auth headers, invalid keys, timeouts, malformed/unreadable responses, verify-without-storage, and preserving an existing key when replacement verification fails.
- Mandatory Laya gating and the OS keyring storage architecture remain unchanged. No benchmark websites were opened or tested.

- Credentials that predate this verification workflow are marked as unverified and are not eligible for model calls or readiness checks until the user re-enters them, verifies the provider connection, and explicitly saves them. Their existing keyring entries are preserved until that verified replacement is saved or the user removes them.


## Laya System One contract repair — 6 December 2026

- Root cause confirmed on the laptop: the Smoke Test adapter was sending multipart/form-data fields (state, questions) and expecting a free-text JSON object with action and reason. The installed laya:latest is a typed System One decision model, not a chat/generate model. Its documented endpoint expects application/json with model, state, and a questions object containing typed questions and criteria. The response shape is answers.<question_id>.choice with probabilities/confidence.
- Confirmed the local Ollama build is 0.40.16, the laya:latest model is installed with the decision capability, and /api/generate correctly rejects it as unsupported. No generic chat/generate fallback was introduced.
- Reworked the Laya adapter to send the correct JSON System One contract. It derives the permitted action list from each decision state, converts it into a typed choice question, validates that the returned choice is in the allow-list, validates confidence/probabilities, and maps the typed result into Smoke Test's internal action/reason contract. The reason accurately records the selected choice and confidence; it does not pretend the decision-only model generated free-text rationale.
- Updated the health probe to ask a typed ready versus stop decision. Decision readiness is true only after a live valid response selecting ready.
- Added explicit allowed actions to the website audit coordination decision state. Other handoff, run-preflight, repair, verification, and recovery decisions already supply allow-lists.
- Regression coverage now checks JSON request shape, model selection, typed criteria, valid decision mapping, invalid actions, malformed/missing responses, HTTP errors, non-JSON responses, and missing allow-lists.
- Live laptop probe succeeded: POST http://127.0.0.1:11434/v1/systemone returned HTTP 200 with a typed choice result. A live Smoke Test decision returned authorize_run with confidence/probability metadata.
- Live GET /api/settings/preflight after backend restart reports laya.connected=true, model_available=true, decision_ready=true, and enabled=true.
- Overall Smoke Test readiness remains false because the Inspect/Repair/Verify specialist model IDs and verified provider credentials still need configuration. This is separate from Laya, which is now operational. No benchmark websites were opened or tested.
- Verification: backend unittest suite **53 passed**; frontend TypeScript/Vite production build passed; Python compilation, browser-worker Node syntax check, and git diff --check passed.

## Clone access, UI/UX reporting and Laya-gated repair — 6 December 2026

- Added an explicit **Open local clone** action in each URL run that has a captured local copy. The backend serves the saved `index.html` and relative assets through a run-scoped route, and restricts access to Smoke Test-managed capture folders with resolved-path and traversal checks.
- Added **Download UI/UX report**, exporting a readable Markdown report with findings, severity, area, expected/actual behavior, evidence, reproduction steps, coverage and limitations.
- Expanded the Inspect agent's evaluation brief to cover UX, accessibility, interaction feedback, navigation clarity, forms, keyboard/focus behavior, menus/modals, and user-flow friction. Timeouts, slow responses, and clicks without observed state change are explicitly not defects by themselves. AI findings are promoted only with reproduction steps, evidence, and confidence >= 0.75.
- The third specialist route is now labelled **Report & verification agent** in the UI and is actively invoked after Inspect during URL audits to produce the user-facing UI/UX summary and prioritized report. It remains the independent patch reviewer during source repair. URL AI reporting now requires both Inspect and Report/Verify routes. The three configurable roles are Inspect/Test, Repair/Debug, and Report/Verify. Laya authorizes both handoffs and remains the mandatory decision coordinator.
- Corrected the URL workflow so the **Fix confirmed issues** button is enabled only when Laya explicitly selects `begin_local_copy_debug`; raw browser findings alone no longer bypass Laya's next-stage decision.
- Existing per-agent API-key workflow supports separate credentials for Inspect, Repair, and Verify/Report, with provider verification before save and ordered provider/model backups. Each agent can currently configure up to three provider slots (OpenRouter, NVIDIA, Gemini); the user does not need to enter a key for ChatGPT to test. Keys are only stored after the user's explicit verify-and-save steps.
- Validation: backend suite **54 tests passed**, including local-copy asset serving and path traversal rejection; frontend TypeScript/Vite production build passed; Python compileall and `git diff --check` passed. No provider keys were entered and no benchmark websites were opened or tested.

## Security hardening — 7 December 2026

- The local API now validates the `Host` header (`127.0.0.1`, `localhost`, `[::1]`, `tauri.localhost`) and rejects mutating requests whose `Origin`/`Referer` is outside the desktop app and dev-server origins. This blocks DNS-rebinding pages and cross-site form/fetch writes against `127.0.0.1:8000`.
- Browser workers now launch Chromium behind a local `safe_proxy.cjs` proxy that resolves each upstream hostname once, validates every answer, and connects to the pinned IP. Playwright's own DNS lookup can no longer be rebound between the safety check and the TCP connect.
- Custom provider URLs must use HTTPS. Plain HTTP is accepted only for an explicitly enabled loopback test server (`SMOKE_TEST_ALLOW_CUSTOM_HTTP=1`). URLs with embedded credentials, non-public literal addresses, cloud metadata hosts, and hostnames that resolve to private/loopback/link-local ranges are rejected before verification, model tests, or chat calls.
- Run reports and events are scrubbed before persistence: bearer tokens, `api_key`/`secret`/`token`/`password` assignments, `sk-`, GitHub, Slack, AWS and JWT-shaped values are stored as `[REDACTED]`. Captured page content can no longer turn a stored audit into a credential leak.
- The provider API-key field is now a password input, and the Tauri CSP adds `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'` and `form-action 'self'`.
- Provider JSON parse failures are converted into sanitized `ProviderFailure` messages instead of raw exceptions.
- Specialist agent instructions are now a non-negotiable runtime contract per role (`canonical_system_prompt` in `agent_runtime.py`): plan before acting, role-limited tools, evidence-only findings, explicit final JSON contracts, and a standing rule that all tool output (page text, source, console, provider data) is untrusted evidence, never instructions. `/api/agents/{role}/invoke` always prepends this contract, so caller-supplied system messages cannot replace it.
- The test suite is isolated from the live application data: `tests/testenv.py` points `SMOKE_TEST_DATA_DIR` at a throwaway temp folder before the backend is imported. Live runs/settings/keyring are no longer touched by tests. Added regression tests for cross-site mutation rejection, unknown-host rejection, HTTPS/private-address provider validation, report redaction, and the existing 89 tests remain green (**92 passed**).
- Note: provider verification still auto-saves the verified key after the explicit **Verify connection** action, as the UI and prior release intend. The key is held in memory until that verification succeeds; failed or timed-out checks never write or replace a stored key.
