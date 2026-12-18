# Portfolio snapshot

The 18 December 2026 snapshot covers TV Live Dashboard 0.2.10, Android build 16.
It follows version 0.2.2, published on 15 December. The working launcher and
this repository remain separate.

## What changed

- The fourth panel shows the paper portfolio with separate counts for pending
  signals and executed trades. The detail view breaks down profit and loss.
- Reminders have numbered priorities. The remote moves directly between each
  panel and the app beneath it.
- The activity map distinguishes agent and device colours and recognises
  additional activity from knowledge tools and an optional glasses bridge.
- The news reader adds four US news feeds and groups duplicate veto alerts.

The [screenshot](images/demo-dashboard.png) was captured in Chromium at
1920 × 1080 using the dashboard renderer and a fictional local feed.

## Validation

- 69 Python tests passed, covering portfolio filtering, activity signals, API
  authorisation, thumbnail checks and demo server boundaries.
- Three Chromium suites exercised navigation, continuous motion, independent
  agent lights, fading, reduced motion, offline recovery, news and Daily scenes.
- The Playwright demo check observed no external requests or JavaScript errors.
- An Android build using fresh example credentials passed v2 and v3 signature
  verification. The example package was not installed on a physical TV.

## Exclusions

The repository excludes production keys, APKs, runtime data, real calendar
entries, reminders, session logs, private device identifiers, hardware captures
and recovery journals. The build instructions generate fresh local example
credentials. Secret scans and manual review cannot rule out every sensitive
value.
