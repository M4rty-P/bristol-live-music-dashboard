# Bristol Live Music Dashboard

A Bristol-focused live music listings dashboard, published as a static site with GitHub Pages.

## Automated event refresh

GitHub Actions collects public Bristol event listings every Friday at 10:05 UK local time (Europe/London), validates the event database, commits changes to `events.json`, and publishes the updated dashboard.

The schedule accounts for UK daylight-saving changes. A manual run is also available through the **Refresh Bristol live music events** workflow's `workflow_dispatch` trigger.

The refresh pipeline runs regression tests and data validation before publishing. The dashboard interface remains in `index.html`; the published event data is in `events.json`.
