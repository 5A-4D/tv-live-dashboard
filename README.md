# TV Live Dashboard

An Android TV launcher with an activity map for HAL and Codex. Each agent lights
up as it works. A quick pulse marks a tool call, followed by a steady stream of
dots towards the active icon. The display fades back to the scenery when work
finishes.

**Version 0.2.2 · Android build 8** brings the activity map, a seven-day Codex
allowance bar, live system readings and a bottom app dock to the home screen.

## Demo

![Simulated HAL and Codex activity with nine neurons lit and colour-coded pulses in flight](docs/images/demo-dashboard.png)

[View the full-size demo](docs/images/demo-dashboard.png). All activity,
headlines, readings and personal information in the demo are fictional.
Run it locally to see the animation and try the remote controls.

```sh
python3 demo/serve.py
```

Open `http://127.0.0.1:8080/demo/`. Arrow keys, Enter and Escape work as a remote.
App buttons simulate a native action; they do not launch local programs. The
loopback server serves only demo/web assets and rejects private state, build
outputs, repository internals, scripts and directory listings.

## Features

- **Activity map** — 16 destinations, two independent agent indicators and
  device colours. The map tracks tool events and task state. Reduced motion
  keeps the lights and skips animation.
- **Weekly allowance** — percentage remaining, reset date and data age.
- **Headlines** — four visible stories with sources, summaries and thumbnails.
  Breaking news rotates separately from the main list.
- **System health** — CPU, RAM, storage, network rates and service status.
- **Personal panels** — reminders, anonymous work availability and weather.
- **Apps** — Jellyfin, YouTube, Tailscale and an installed-app picker.
- **Scenery** — 42 bundled [Daily scenes](SCENES.md), Snowfall and Midnight.
- **Offline use** — app shortcuts, local clock and labelled saved data.
- **Remote controls** — directional navigation, detail views and Home recovery.

## Architecture

```mermaid
flowchart LR
    Host[Selected host collectors] --> Feed[Filtered JSON feed]
    Feed --> API[Authenticated read-only Python API]
    Events[Local activity watcher] --> Feed
    API -->|Dashboard snapshot and activity updates| Native[Native Android launcher]
    Native --> UI[Bundled local dashboard]
    Phone[Optional fixed phone signal] --> Receiver[Separate authenticated receiver]
    Receiver --> API
    UI --> Apps[Installed TV apps]
```

The interface is bundled in the APK. A narrow native bridge launches known apps
and selected Settings screens. Host collectors publish filtered display data;
calendar collection exports anonymous intervals. The separate phone receiver
accepts a fixed flag instead of message text or Teams account access.

See [operations](docs/operations.md), [demo details](docs/demo.md), and
[snapshot provenance](docs/publication.md).

| Directory | Purpose |
| --- | --- |
| `android/` | Native launcher, local asset handling and Android bridge. |
| `web/` | Dashboard UI, themes, solar lighting and snow animation. |
| `server/` | Read-only API, selected public feeds and phone signal receiver. |
| `scripts/` | Collectors, Android build/deploy helpers, cleanup and recovery. |
| `demo/` | Fictional fixtures, restricted server and browser/screenshot checks. |
| `tests/` | Authorization, filtering, outage, phone-signal and demo-boundary tests. |

## Build the Android app

The Linux build uses Python 3, Docker, a pinned Java 17 builder and Android SDK
tools. Google SDK archives are checked against repository metadata on download.
An existing local cache can be reused. Compilation/signing runs without network.

```sh
python3 scripts/init_example_config.py
bash scripts/build_apk.sh
```

Output: `build/tv-live-dashboard.apk`, package `dev.tvlivedashboard`.
Initialization creates fresh local example credentials/signing material under
ignored `state/private/`; it does not use the existing deployment's keys. The
example endpoint is a documentation address for build verification. Live use
requires configuring the trusted native endpoint, network-security resource,
API/source allowlists and selected TV target.

Device scripts are deployment references with example addresses and paths. The
cleanup plan was developed for one reviewed Hisense board. Its checks protect
launcher recovery, networking, hardware/input, updates, casting and live TV;
package choices still require review on the actual target model.

## Validate

Run the backend and demo-server regression suite in a virtual environment.

```sh
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -q
```

To regenerate the screenshot and check the browser UI, run the following commands.

```sh
python3 -m venv .venv-demo
source .venv-demo/bin/activate
python -m pip install -r requirements-demo.txt
python -m playwright install chromium
python demo/capture.py
```

An installed browser can be selected with `--chromium /path/to/chromium`.
The check covers widgets, layout, week/reminder overlays, remote navigation,
bridge actions, offline cache and recovery. Non-local page requests are blocked
and treated as failures.

`tests/tv_smoke.py` and `tests/tv_integration.py` are separate hardware checks.
They operate on a configured TV and are excluded from normal test discovery and
this publication validation.

## Scope and licensing

This repository contains a sanitised portfolio snapshot. The original
TV installation remains separate. Build state, keys, credentials, real display
data, hardware captures and deployment history are excluded. No automatic
synchronization with the working project is configured.

The project includes SunCalc (BSD), JavaScript Snow (MIT) and Lato (SIL Open
Font License). Their notices are in [web/vendor](web/vendor/). The winter
wallpaper was generated for this project. [Daily scenery credits](SCENES.md)
link to the photographers and source images. The original project code has no
open-source licence.
