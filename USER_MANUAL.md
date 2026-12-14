====================================================================
            ADB PHONE CONTROLLER - COMPLETE USER MANUAL
====================================================================

TABLE OF CONTENTS
  1. Architecture & System Requirements
  2. Global Top Bar: Connection, Pairing, Awake & Telemetry
  3. Remote Tab: Hardware, Shade/Media, Touch, Nav & Keyboard
  4. Live Screen Preview: Streaming, Click-to-Tap & Drag-to-Swipe
  5. Apps & Files Tab: Recording, Ports, APK Manager & Shell
  6. Logcat Tab: Real-Time System Log Filtering
  7. Reference: Android Keycodes & ADB Commands Used
  8. Configuration Files, Desktop Shortcut & PyInstaller Build
  9. Troubleshooting & Security Best Practices

====================================================================
1. ARCHITECTURE & SYSTEM REQUIREMENTS
====================================================================
ADB Phone Controller (`phone_remote.py`) is a multi-threaded Python
with interactive Hover Tooltips on every button and control.
Tkinter desktop GUI (`1000x700` resizable dark-mode workspace) that
wraps Android Debug Bridge (`adb`) commands. Every ADB operation runs
inside a background `threading.Thread` so the interface never freezes
during slow wireless calls, large APK installs, or video pulls.

System Dependencies (Kali / Debian / Ubuntu):
  - `adb` (Android Debug Bridge CLI in system PATH)
  - `python3-tk` (Tkinter GUI toolkit)
  - `scrcpy` (Optional: external low-latency hardware screen mirror)

Python Virtual Environment Packages (`.venv`):
  - `pillow` (In-memory PNG decoding and Lanczos image scaling)
  - `tkinterdnd2` (Window-wide `.apk` drag-and-drop support)
  - `sv-ttk` (Sun Valley dark theme styling)

====================================================================
2. GLOBAL TOP BAR: CONNECTION, PAIRING, AWAKE & TELEMETRY
====================================================================
The persistent top bar stays visible across every tab, while the
global bottom status bar displays Color-Coded live feedback
(green = OK, amber = in-progress, red = error) alongside a
[Restart ADB] button (`adb kill-server`) for instant recovery.

A. Preparing Your Android Device:
  1. Open Settings -> About Phone -> tap "Build Number" 7 times
     until "You are now a developer!" appears.
  2. Open Settings -> System -> Developer Options.
  3. Enable "USB Debugging".

B. Connecting via USB:
  1. Plug your phone into your Linux PC with a data-capable USB cable.
  2. Unlock the phone screen and tap "Allow" on the RSA fingerprint
     prompt.
  3. Click [Refresh] in the top-left dropdown. Every ADB command
     automatically targets the selected serial/IP via `-s <device>`.
  4. [All] (Multi-Device Broadcast): Check [All] next to [Refresh]
     to fan out taps, swipes, text inputs, shell commands, and APK
     installs to EVERY connected device simultaneously.

C. 1-Click Auto Wi-Fi Setup:
  1. Ensure your PC and phone are on the same Wi-Fi network and
     connected via USB first.
  2. Click [Auto Wi-Fi]. The app automatically reads `adb shell ip
     route`, switches the phone to `adb tcpip 5555`, and connects to
     `<IP>:5555`. You can then unplug the USB cable.

D. Android 11+ Wireless Pairing & mDNS Auto-Discovery:
  - [Scan]: Queries `adb mdns services` to detect Wireless Debugging
    devices (`_adb-tls-connect._tcp`) on your Wi-Fi network and
    auto-fills their dynamic `IP:Port` into the top IP dropdown.
  1. On your phone, open Developer Options -> Wireless Debugging
     -> tap "Pair device with pairing code".
  2. Click [Pair] in the top bar, enter the `IP:Port` and 6-digit
     pairing code shown on your phone, and click [Pair Device].
  3. Enter the main Wireless Debugging `IP:Port` in the IP box and
     click [Connect]. Your last 5 IPs are saved automatically.

E. Device Specs Dashboard ([Specs]):
  - Queries `getprop`, `wm size/density`, `/proc/meminfo`, and
    `df -h /data` to display model, Android version, API level,
    CPU architecture, RAM, storage, and Wi-Fi IP with 1-click copy.

F. Awake Toggle & Live Telemetry:
  - [Theme]: Cycles through Dark, Light, and native Default `ttk`
    themes and saves your choice in `~/.adb_remote_cfg.json`.
  - [Awake]: Runs `adb shell svc power stayon true` (or `false`) to
    keep the phone display unlocked while debugging.
  - Telemetry Readout: Queries `adb shell dumpsys battery` every
    20 seconds to show Battery %, charging state `[Chg]`, and
    battery temperature in degrees Celsius (°C).

====================================================================
3. REMOTE TAB: HARDWARE, SHADE/MEDIA, TOUCH, NAV & KEYBOARD
====================================================================
A. Hardware, Display, Shade & Media:
  - [Power]: Wakes or locks the display (`KEYCODE_POWER` / `26`).
  - [Vol -] / [Vol +] / [Mute]: Adjusts volume (`25`, `24`) or mutes
    audio (`164`).
  - [Rotate]: Toggles `accelerometer_rotation` between Enabled (`1`)
    and Locked (`0`).
  - [Unlock]: Opens the Unlock dialog supporting:
      * Option 1 (PIN/Password): Wakes screen (`224`), swipes up,
        types your PIN, and presses Enter (`66`). Includes an
        optional [Remember PIN] checkbox saved to config.
      * Option 2 (3x3 Pattern Grid): Click dots `1`–`9` in order
        to trace your unlock pattern across the lock screen.
  - [Brightness Slider]: Automatically disables Adaptive Brightness
    (`screen_brightness_mode 0`) and sets both legacy (`5–255`) and
    modern (`cmd display set-brightness 0.0–1.0`) levels on release.
  - [Notifs] / [Settings] / [Collapse]: Expands notifications, opens
    Quick Settings, or collapses the status bar (`cmd statusbar`).
  - [Prev] / [Play/II] / [Next]: Media transport keys (`88`, `85`, `87`).

B. Touch & Swipe Gestures:
  - [Scroll Up] / [Scroll Down] / [Swipe Left] / [Swipe Right]:
    Executes proportional `250ms` swipes scaled to your screen size.
  - [X] / [Y] + [Tap X,Y]: Taps exact pixel coordinates (`input tap`).
  - [Get Size]: Queries physical resolution via `adb shell wm size`.
  - [DPI/Res]: Opens the Resolution & DPI Spoofer (`wm size` /
    `wm density`) with quick presets (`720p`, `1080p`, `320`,
    `420`) and a 1-click Reset Default button.
  - [Rec Touch] & [Play Touch Macro]: Records every tap and swipe
    performed on the Live Screen Preview (with timing delays)
    into `~/.adb_remote_cfg.json` for 1-click automated replay.

C. Navigation & Physical PC Keyboard Shortcuts:
  - On-Screen D-Pad: Directional arrows, [OK] (`23`), [Back] (`4`),
    [Home] (`3`), and [Recents] (`187`).
  - Physical PC Keyboard Bindings (when not typing in an input box):
      * Up / Down / Left / Right Arrows -> D-Pad Navigation
      * Enter / Return                  -> OK / Select
      * Escape                          -> Back
      * BackSpace                       -> Delete Character

D. Text Input & Clipboard:
  - Text Box + [Send] (or press Enter): Escapes spaces (`%s`) and
    shell metacharacters (`&`, `|`, `$`, `'`, `"`, `(`, `)`, `;`,
    `<`, `>`, `*`, `?`, `~`, `!`) before running `input text`.
  - [Paste Clip]: Types the first line of your PC clipboard onto the
    phone in one click.
  - [Enter] / [Backspace] / [Ctrl + S]: Sends keycodes `66`, `67`, or
    `keycombination 113 47` (Android 13+).

====================================================================
4. LIVE SCREEN PREVIEW & DRAGGABLE SPLIT DIVIDER
====================================================================
* Draggable Split Divider: Grab and drag the vertical separator
  between the left tabs and the Live Screen pane to resize either
  side. Your custom divider position is saved automatically.
* [Refresh] & [UI Inspect]: [Refresh] streams raw PNG bytes into
  PC RAM. [UI Inspect] dumps the live `uiautomator` XML tree,
  listing every clickable button/label with its center `(X, Y)`
  coordinates (double-click any row to tap it immediately).
  `adb exec-out screencap -p` and scales dynamically to fit the pane
  (including automatic wide scaling in landscape mode).
* [Stream (15fps)]: Pipes raw H.264 frames from `screenrecord`
  through `ffmpeg` (if installed) for smooth ~15 FPS live video
  inside the preview pane.
* [Auto (1.2s)]: Continuously refreshes PNG snapshots every 1.2s using an
  `is_capturing` lock so slow Wi-Fi frames never pile up.
* Direct Mouse Interaction on Preview:
  - Quick Click (< 25px drag): Taps that exact coordinate on phone.
  - Click & Drag (>= 25px drag): Swipes from press point to release.
  - [Crop]: Check [Crop] and drag a rectangular selection box on
    the preview to save a cropped high-resolution PNG screenshot
    (`phone_crop_<timestamp>.png`) of only what is inside the box.
  - [Draw] & [Clear Ink]: Check [Draw] to sketch freehand paths on
    the preview canvas; sends a continuous `motionevent` touch
    stroke (`DOWN -> MOVE -> UP`) to the phone upon release.

====================================================================
5. APPS & FILES TAB: RECORDING, PORTS, APK MANAGER & SHELL
====================================================================
A. Media, Port Tunneling & File Transfer:
  - [Mirror]: Launches external `scrcpy -s <device>` if installed.
  - [Save PNG]: Saves a lossless screenshot to `./phone_screen.png`.
  - [Record MP4]: Records video to `/sdcard/adb_rec.mp4`. Click
    [Stop & Pull] to finalize, pull `phone_rec_<timestamp>.mp4` to
    `~/pyProjects/adbCtrl/`, and clean up the temporary phone file.
  - [Ports]: Opens the Port Tunneling manager (`adb reverse` to
    expose Kali local servers to the phone, or `adb forward` to
    access phone ports from PC) with live tunnel listing & removal.
  - [Send File]: Pushes any PC file to `/sdcard/Download/` on phone.
  - [Pull File]: Lists the 30 newest files in `/sdcard/Download` or
    `/sdcard/DCIM/Camera` (`ls -1t`) to download directly to PC.
  - [Proxy]: Auto-detects your PC LAN IP and toggles Android's
    global Wi-Fi HTTP proxy (`settings put global http_proxy
    <IP>:<Port>` or `:0` to clear).
  - [Reboot]: Restarts the connected device (`adb reboot`).

B. Package & APK Manager:
  - [+Sys] & [Load] + Live Search Filter: Loads 3rd-party apps (`-3`)
    or all system + user apps when [+Sys] is checked. Type any
    partial name into the box to filter matching packages live.
  - [Launch] / [Stop]: Starts the app (`monkey`) or force-closes it
    (`am force-stop`).
  - [Info]: Dumps version numbers, install path, and granted runtime
    permissions (`dumpsys package <pkg>`) into the Output box.
  - [Pull]: Backs up the selected app's base `.apk` to PC (`pm path`).
  - [Remove]: Uninstalls the selected package (`adb uninstall`).
  - [Install] & Drag-and-Drop: Browse for an `.apk` or drag and drop
    any `.apk` file onto the window to sideload/update (`install -r`).

C. Quick Macros & Interactive ADB Shell:
  - Built-in Macros: [Dev Options], [Toggle Wi-Fi], [Clear App Data],
    [Battery Info], [Wi-Fi IP], and [Restart UI].
  - [+ Macro] / [Reset Macros]: Add up to 6 persistent custom `adb
    shell` shortcut buttons saved in `~/.adb_remote_cfg.json`.
  - Custom Shell Bar (`$`): Run any `adb shell` command and view,
    [Copy], or [Clear] the output below.

====================================================================
6. LOGCAT TAB: REAL-TIME SYSTEM LOG FILTERING
====================================================================
* [Start] / [Stop] / [Clear]: Stream `adb logcat -v time` in real time.
* [Filter]: Live case-insensitive keyword filter. Buffer auto-trims
  at 400 lines so long sessions never consume excess memory.

====================================================================
7. REFERENCE: ANDROID KEYCODES & ADB COMMANDS USED
====================================================================
Common Keycodes (`adb shell input keyevent <CODE>`):
  3   -> HOME                 66  -> ENTER
  4   -> BACK                 67  -> DEL (Backspace)
  19  -> DPAD_UP              85  -> MEDIA_PLAY_PAUSE
  20  -> DPAD_DOWN            87  -> MEDIA_NEXT
  21  -> DPAD_LEFT            88  -> MEDIA_PREVIOUS
  22  -> DPAD_RIGHT           113 -> CTRL_LEFT
  23  -> DPAD_CENTER (OK)     164 -> VOLUME_MUTE
  24  -> VOLUME_UP            187 -> APP_SWITCH (Recents)
  25  -> VOLUME_DOWN          224 -> WAKEUP
  26  -> POWER

====================================================================
8. CONFIGURATION FILES, SHORTCUT & PYINSTALLER BUILD
====================================================================
* Project Directory:   ~/pyProjects/adbCtrl/
* Main Script:         ~/pyProjects/adbCtrl/phone_remote.py
* Manual File:         ~/pyProjects/adbCtrl/USER_MANUAL.md
* Saved Config:        ~/.adb_remote_cfg.json
* Desktop Shortcut:    ~/.local/share/applications/adb-remote.desktop

Rebuilding the Standalone Executable:
  Run inside ~/pyProjects/adbCtrl with .venv active:
    pyinstaller --noconfirm --onefile --windowed \
      --name adb-remote \
      --collect-all tkinterdnd2 \
      --collect-all sv_ttk \
      --hidden-import PIL._tkinter_finder \
      --add-data "USER_MANUAL.md:." \
      phone_remote.py

====================================================================
9. TROUBLESHOOTING & SECURITY BEST PRACTICES
====================================================================
* Device shows "unauthorized": Unlock your phone and tap "Allow" on
  the RSA prompt, or click [Restart ADB] in the bottom-right corner.
* Wireless ADB disconnects on reboot: Android resets `adbd` to USB
  mode on reboot; connect via USB briefly and click [Auto Wi-Fi].
* Black screen in Live Preview: Apps using `FLAG_SECURE` (banking
  apps, DRM video, lock screens) block OS screenshot capture.
====================================================================
