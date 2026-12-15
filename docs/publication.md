# Portfolio snapshot

The first edition appeared in November 2026. The 15 December 2026 update covers
TV Live Dashboard 0.2.2, Android build 8. The development workspace and this
repository remain separate.

## What changed

The snapshot includes the activity visualiser, an optional host watcher,
the authenticated activity endpoint, updated native launcher and the new
home screen. The demo uses the actual renderer with a fictional local feed.
Its screenshot was generated in Chromium at 1920 × 1080.

## Validation

- 55 Python tests passed, including API authorisation, stale activity handling,
  filtering, thumbnail checks and demo-server boundaries.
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
