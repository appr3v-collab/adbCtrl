# ADB Phone Controller

Desktop GUI for controlling Android devices over USB and Wi-Fi via Android Debug Bridge (`adb`).

## Features
- **Connection & Telemetry:** USB/Wi-Fi device switcher, 1-click Auto Wi-Fi (`tcpip 5555`), Android 11+ wireless pairing (`adb pair`), Awake lock, live battery & temperature readout, and Device Specs dashboard.
- **Remote Control:** Power, volume, mute, auto-rotate lock, PIN & 3x3 pattern unlocker, adaptive brightness override, notification shade/media controls, proportional swipes, PC keyboard navigation, and clipboard paste.
- **Live Screen Preview:** In-memory PNG snapshots, auto-refresh, 15fps H.264 streaming (`ffmpeg`), click-to-tap, drag-to-swipe, touch macro recording/replay, and `uiautomator` UI element inspector.
- **Apps, Files & Network:** Third-party/system app manager, APK pull/sideload (including drag-and-drop), MP4 screen recording, file push/pull, `adb reverse`/`forward` port tunneling, global HTTP proxy toggle, custom saved shell macros, and live Logcat filtering.
- **Built-in Documentation:** Searchable in-app User Manual (`USER_MANUAL.md`) and hover tooltips on all controls.

## Quick Start
```bash
make run      # Run from .venv
make test     # Run unit tests
make coverage # Run tests with coverage report
make all      # Test, build standalone dist/adb-remote, and update desktop menu
```
