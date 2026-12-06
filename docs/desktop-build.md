# Desktop build status

The Tauri v2 shell scaffold is present in src-tauri/. It starts FastAPI as a managed child process, waits for the local health endpoint, exposes a controlled restart command, and terminates the child on application exit.

## Commands

From the project root:

- npm run desktop:dev
- npm run desktop:build

## Current Parrot OS blocker

The Tauri diagnostics command was run against the local machine. It reports:

- webkit2gtk-4.1 development package: missing.
- rsvg2 development package: missing.
- rustup: missing; system rustc and cargo are present.

An apt simulation for the Tauri Linux prerequisites reported conflicting GTK/ATK package versions. No system packages were installed or downgraded. The root filesystem also had about 1.7 GB free at the time of inspection.

The desktop shell therefore remains source-scaffolded, not compiled. The browser dashboard and FastAPI backend were built and tested separately.

## Packaging gap

The current Tauri resource mapping includes backend Python source and requirements. A self-contained packaged Python runtime/sidecar still needs to be built and validated before a distributable desktop release can be claimed.
