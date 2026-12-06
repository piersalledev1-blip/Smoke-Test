# Smoke Test — 10-site broken website benchmark

Ten independent static sites with intentional, realistic UI and interaction defects. Each site is self-contained and can be supplied as a separate source project.

## Sites

- `01-responsive-overflow` — Northwind Studio (Responsive layout audit)
- `02-fixed-footer-overlap` — Harbor Rentals (Property dashboard)
- `03-low-contrast` — Cedar Finance (Account overview)
- `04-broken-navigation` — Atlas Learning (Course portal)
- `05-inaccessible-controls` — Mosaic Tasks (Task manager)
- `06-form-feedback` — BrightPath Enrolment (Student registration)
- `07-mobile-menu` — Summit Travel (Travel landing page)
- `08-image-distortion` — Field Notes (Photography portfolio)
- `09-modal-focus` — Lumen Support (Help centre)
- `10-dropdown-layering` — Orbit Admin (Admin dashboard)

## Evaluation boundary

`ground-truth/manifest.json` contains the expected defect for each site. It is for the human supervisor/evaluation harness only. Do not copy it into a site workspace or send it to Inspect, Repair, Verify, or Laya. Agents must discover defects from the website, browser evidence and source files.

## Current execution status

Fixtures are prepared, but autonomous runs must remain blocked until Laya is connected and the Inspect, Repair and Verify provider routes have valid credentials and real model IDs.
