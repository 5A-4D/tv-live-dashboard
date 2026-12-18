# Fictional dashboard demonstration

The [README screenshot](images/demo-dashboard.png) shows the Android app’s
dashboard rendered in Chromium at 1920 × 1080. The same styles, widgets and
animations run on the TV.

The demo substitutes a simulated Android bridge and fictional data for all
live inputs. It fixes the clock at 14:42 UTC on 14 January 2026, selects scene
21 and uses bundled images for the article thumbnails. HAL and Codex cycle
through simulated activity and return to idle. App launches stay in memory.

## Reproduce the screenshot

After installing the [browser test dependencies](../README.md#validate),
run the capture script from the repository root.

```sh
python demo/capture.py
```

The script starts a local server, opens a fresh browser session and blocks
external requests. It checks portfolio totals, remote navigation and offline
recovery before saving `docs/images/demo-dashboard.png`. It then closes the
browser and server. The APK bundles only the web interface from `web/`.
