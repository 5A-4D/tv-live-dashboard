# Operations and configuration reference

The browser demo needs no services or credentials. The native launcher/live
widgets require a configured TV and backend. Addresses and paths here are examples.

## Data path

Host collectors write selected JSON into `state/feed/`. The API reads that feed
and a private credential. The native app requests a fixed dashboard endpoint,
caches the selected snapshot, and passes it into the bundled interface.
API access requires both the configured source allowlist and dashboard key.
The optional phone receiver has a separate key/source allowlist and accepts only
fixed `received`/`clear` events, with no notification text.

Compose defaults to loopback until an address is configured. Host networking
preserves client addresses. The API container uses a read-only root, dropped
capabilities and bounded resources. Selected feed/key mounts are read-only;
phone-signal state is writable.

## Collectors

- `collect_feed.py`: selected reminders, service/heartbeat status, and content-free
  activity/timestamps. Adapt its source paths and service names.
- `collect_codex.py`: selected supported usage windows; no account/authentication fields.
- `collect_work.py`: the separately configured HAL calendar reader, exporting
  anonymous intervals. Pass configured series exclusions explicitly; unrelated
  overlapping events must still block their own intervals.
- `install_feed_timer.py`: host timer templates requiring path/command review.

The companion HAL reader is not vendored. Calendar/usage collection requires
its separately configured runtime. The fictional demo needs neither integration.

## Optional paper portfolio

The host runs `scripts/portfolio.py` from the feed collector. Set `BOOK` to
the path of a compatible local simulation database. The sample schema is in
[`tests/test_portfolio.py`](../tests/test_portfolio.py). The collector opens
SQLite in read-only mode and checks that equity agrees with starting cash plus
realised and unrealised profit or loss. Missing or inconsistent data makes the
panel unavailable.

Only totals, counts, status and freshness information enter the feed. Pending
counts signals awaiting a decision. Executed counts all simulated trades,
including closed positions. The dashboard flags stale prices and saved data.
The simulator and its database stay on the host.

## Activity indicators

The foreground TV listens at `/api/activity` through its native client. The
activity endpoint uses the same source allowlist and bearer key as the dashboard.
It returns a changed revision or a heartbeat after four seconds. A stale watcher
disables these fast updates. The dashboard continues its normal polling.

For a live deployment, review the host paths in `scripts/collect_feed.py` and
the user service template. The optional watcher reads local HAL progress and
a bounded tail of recent Codex session files. It writes only agent status and
events with tool category, device and time into `state/feed/activity.json`.
The watcher can also read a running flag and timestamps from the optional
`~/.local/state/glasses-bridge/activity.json` file. Adjust the example paths in
`scripts/knowledge_activity.py` to recognise local vault and memory operations.
Keep session permissions private. Do not mount session files in the API container.

Adjust the checkout path in `scripts/tv-live-activity.service` before installing
it on a Linux host with systemd user services.

```sh
install -Dm644 scripts/tv-live-activity.service "$HOME/.config/systemd/user/tv-live-activity.service"
systemctl --user daemon-reload
systemctl --user enable --now tv-live-activity.service
```

The collector reports only the local server. Desktop and Laptop colours in the
fictional demo illustrate the renderer's support for additional event sources.
The optional fixed phone receiver is separate from the activity map.

## Android and targets

`init_example_config.py` creates fresh example state for build verification.
For live use, configure both endpoint pins in `MainActivity.java`, network-security
resource, API/source allowlists, and device targets in the deployment references.
Keep a stable private signing key for app updates; this snapshot's fresh example
signer cannot update an existing app signed with a different key.
No hardware-targeting script runs during normal unit/browser tests or publication.

## Cleanup and recovery

`debloat_tv.py` records original package states, applies a reviewed disable plan,
and verifies protected functionality. Restoration replays recorded states.
APKs/data are retained; this is reversible package disabling on Android firmware.

The plan is specific to the reviewed Hisense `lushan` board. Keep networking,
input, display/audio, store, updates, Assistant, casting, live TV and recovery
launchers available. A matching board does not establish that every package
choice suits another owner.

Home/VPN recovery helpers and hardware checks retain operational references.
Their real-device journals belong in ignored `state/`/`build/`, not this repository.
