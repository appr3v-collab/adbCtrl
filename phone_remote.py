import sys
import io
import json
import os
import re
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
from adb_core import ADBCore
from ui_dialogs import ToolTip, open_add_macro_dialog, open_popout_manual

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

try:
    import sv_ttk
    HAS_SV_TTK = True
except ImportError:
    HAS_SV_TTK = False


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_win = None
        self.after_id = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, event=None):
        self.hide()
        self.after_id = self.widget.after(450, self.show)

    def show(self):
        if self.tip_win or not self.text:
            return
        x = self.widget.winfo_rootx() + 14
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip_win = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw, text=self.text, justify="left", background="#252526",
            foreground="#f5f5f5", relief="solid", borderwidth=1,
            font=("DejaVu Sans", 9), padx=8, pady=4, wraplength=280
        )
        lbl.pack()

    def hide(self, event=None):
        if self.after_id:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.tip_win:
            self.tip_win.destroy()
            self.tip_win = None


class ADBPhoneRemote:

    def __init__(self, root):
        self.root = root
        self.root.title("ADB Phone Controller")
        self.root.geometry("1000x700")
        self.root.minsize(860, 620)



        self.cfg_file = os.path.expanduser("~/.adb_remote_cfg.json")
        self.ip_history = ["192.168.1.100:5555"]
        self.custom_macros = []
        self.saved_pin = ""
        self.theme_mode = "dark"
        self.sash_pos = 575
        self.touch_seq = []
        self.rec_touch_var = tk.BooleanVar(value=False)
        self.last_touch_time = 0.0
        if os.path.exists(self.cfg_file):
            try:
                with open(self.cfg_file, encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("history"):
                    self.ip_history = data["history"]
                elif data.get("ip"):
                    self.ip_history = [data["ip"]]
                self.custom_macros = data.get("macros", [])
                self.saved_pin = data.get("pin", "")
                self.theme_mode = data.get("theme", "dark")
                self.sash_pos = int(data.get("sash_pos", 575))
                self.touch_seq = data.get("touch_seq", [])
            except Exception:
                pass

        self.selected_device = tk.StringVar()
        self.ip_var = tk.StringVar(value=self.ip_history[0])
        self.stay_awake = tk.BooleanVar(value=False)
        self.broadcast_all = tk.BooleanVar(value=False)
        self.telemetry_var = tk.StringVar(value="Bat: --% | --°C")
        self.text_var = tk.StringVar()
        self.brightness_var = tk.IntVar(value=128)
        self.screen_w, self.screen_h = 1080, 2400
        self.res_var = tk.StringVar(value="1080x2400")
        self.tap_x = tk.StringVar(value="540")
        self.tap_y = tk.StringVar(value="1200")
        self.auto_refresh = tk.BooleanVar(value=False)
        self.preview_photo = None
        self.disp_w, self.disp_h = 340, 560
        self.drag_start = None
        self.is_capturing = False
        self.draw_mode = tk.BooleanVar(value=False)
        self.crop_mode = tk.BooleanVar(value=False)
        self.crop_rect_id = None
        self.draw_points = []
        self.canvas_img_id = None
        self.live_stream = tk.BooleanVar(value=False)
        self.stream_procs = []
        self.selected_pkg = tk.StringVar(value="Click Load ->")
        self.all_packages = []
        self.include_system = tk.BooleanVar(value=False)
        self.shell_cmd_var = tk.StringVar()
        self.rec_proc = None
        self.rec_btn_text = tk.StringVar(value="Record MP4")
        self.logcat_proc = None
        self.log_filter = tk.StringVar()

        self.native_theme = ttk.Style().theme_use()
        self.apply_theme(self.theme_mode)
        self.setup_ui()
        self.refresh_devices()
        self.root.bind("<Key>", self.on_key_nav)
        self.root.after(2000, self.poll_telemetry)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)


    def on_close(self):
        try:
            self.sash_pos = self.main_pane.sashpos(0)
            self.save_config()
        except Exception:
            pass
        self.live_stream.set(False)
        self.auto_refresh.set(False)
        for pr in [self.logcat_proc, self.rec_proc] + list(self.stream_procs):
            if pr:
                try:
                    pr.terminate()
                except Exception:
                    pass
        self.root.destroy()

    def get_target_devices(self):
        vals = [d for d in self.device_combo["values"] if d and d != "No devices found"]
        if self.broadcast_all.get() and vals:
            return vals
        dev = self.selected_device.get()
        return [dev] if dev and dev != "No devices found" else []

    def run_adb(self, args, use_device=True, callback=None):
        def task():
            targets = self.get_target_devices() if use_device else [None]
            if use_device and not targets:
                targets = [None]
            last_out = ""
            try:
                for dev in targets:
                    cmd = ["adb"]
                    if dev:
                        cmd.extend(["-s", dev])
                    cmd.extend(args)
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
                    last_out = res.stdout.strip() or res.stderr.strip()
                prefix = f"[ALL x{len(targets)}] " if (use_device and self.broadcast_all.get() and len(targets) > 1) else ""
                self.update_status(prefix + (last_out if last_out else f"OK: {' '.join(args)}"))
                if callback:
                    self.root.after(0, lambda o=last_out: callback(o))
            except FileNotFoundError:
                self.update_status("Error: 'adb' not found in PATH.")
            except subprocess.TimeoutExpired:
                self.update_status("Error: ADB command timed out.")
            except Exception as e:
                self.update_status(f"Error: {e}")
        threading.Thread(target=task, daemon=True).start()

    def update_status(self, message):
        msg = message[:95]
        low = msg.lower()
        if any(k in low for k in ("error", "failed", "not found", "invalid", "unauthorized", "timed out")):
            fg = "#ff6b6b"
        elif any(k in low for k in ("recording", "streaming", "pairing", "connecting", "detecting", "pulling", "installing")):
            fg = "#ffd166"
        else:
            fg = "#51cf66"
        self.root.after(0, lambda: self.status_label.config(text=msg, foreground=fg))

    def refresh_devices(self):
        def task():
            try:
                res = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=5)
                lines = res.stdout.strip().splitlines()[1:]
                devices = [l.split()[0] for l in lines if l.strip() and "device" in l]
                def update_dd():
                    if devices:
                        self.device_combo["values"] = devices
                        if self.selected_device.get() not in devices:
                            self.selected_device.set(devices[0])
                        self.update_status(f"Connected: {len(devices)} device(s)")
                        self.fetch_resolution()
                    else:
                        self.device_combo["values"] = ["No devices found"]
                        self.selected_device.set("No devices found")
                        self.update_status("No active ADB devices found.")
                self.root.after(0, update_dd)
            except Exception as e:
                self.update_status(f"ADB Error: {e}")
        threading.Thread(target=task, daemon=True).start()

    def save_config(self):
        ADBCore(self.cfg_file).save_config({
            "history": self.ip_history,
            "macros": self.custom_macros,
            "pin": self.saved_pin,
            "touch_seq": self.touch_seq,
            "theme": self.theme_mode,
            "sash_pos": self.sash_pos,
        })

    def connect_wifi(self, custom_target=None):
        target = (custom_target or self.ip_var.get()).strip()
        if not target:
            return
        if ":" not in target:
            target += ":5555"
        self.ip_var.set(target)
        if target in self.ip_history:
            self.ip_history.remove(target)
        self.ip_history.insert(0, target)
        self.ip_history = self.ip_history[:5]
        self.ip_combo["values"] = self.ip_history
        self.save_config()
        self.update_status(f"Connecting to {target}...")
        def task():
            res = subprocess.run(["adb", "connect", target], capture_output=True, text=True)
            self.update_status(res.stdout.strip() or res.stderr.strip())
            self.refresh_devices()
        threading.Thread(target=task, daemon=True).start()

    def auto_wifi_setup(self):
        self.update_status("Detecting phone Wi-Fi IP...")
        def on_route(output):
            match = re.search(r"src\s+(\d+\.\d+\.\d+\.\d+)", output)
            if not match:
                self.update_status("Could not detect Wi-Fi IP (is Wi-Fi enabled?).")
                return
            ip = f"{match.group(1)}:5555"
            self.update_status(f"Found {ip}, enabling TCP/IP...")
            def switch():
                cmd = ["adb"]
                dev = self.selected_device.get()
                if dev and dev != "No devices found":
                    cmd.extend(["-s", dev])
                subprocess.run(cmd + ["tcpip", "5555"], capture_output=True, text=True)
                self.root.after(1200, lambda: self.connect_wifi(ip))
            threading.Thread(target=switch, daemon=True).start()
        self.run_adb(["shell", "ip", "route"], callback=on_route)

    def discover_mdns_devices(self):
        def task():
            try:
                res = subprocess.run(["adb", "mdns", "services"], capture_output=True, text=True, timeout=4)
                found = ADBCore.parse_mdns_services(res.stdout)
                if found:
                    def apply_found():
                        merged = list(dict.fromkeys(found + self.ip_history))[:8]
                        self.ip_history = merged
                        self.ip_combo["values"] = merged
                        self.ip_var.set(found[0])
                        self.update_status(f"mDNS found {len(found)} wireless device(s): {found[0]}")
                    self.root.after(0, apply_found)
                else:
                    self.update_status("No mDNS Wireless Debugging services found.")
            except Exception as e:
                self.update_status(f"mDNS scan error: {e}")

        threading.Thread(target=task, daemon=True).start()

    def pair_wifi_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Android 11+ Wireless Pairing")
        win.geometry("340x185")
        win.resizable(False, False)
        ttk.Label(win, text="IP:Pairing_Port:").pack(anchor="w", padx=12, pady=(10, 2))
        pair_addr = tk.StringVar(value=self.ip_var.get().split(":")[0] + ":")
        addr_ent = ttk.Entry(win, textvariable=pair_addr, width=32)
        addr_ent.pack(padx=12, fill="x")
        addr_ent.focus()
        ttk.Label(win, text="6-Digit Pairing Code:").pack(anchor="w", padx=12, pady=(8, 2))
        pair_code = tk.StringVar()
        code_ent = ttk.Entry(win, textvariable=pair_code, width=32)
        code_ent.pack(padx=12, fill="x")
        def do_pair():
            addr, code = pair_addr.get().strip(), pair_code.get().strip()
            if not addr or not code:
                return
            win.destroy()
            self.update_status(f"Pairing with {addr}...")
            def task():
                res = subprocess.run(["adb", "pair", addr, code], capture_output=True, text=True, timeout=10)
                self.update_status(f"Pair: {res.stdout.strip() or res.stderr.strip()}")
            threading.Thread(target=task, daemon=True).start()
        code_ent.bind("<Return>", lambda e: do_pair())
        ttk.Button(win, text="Pair Device", command=do_pair).pack(pady=12)


    def apply_theme(self, mode):
        style = ttk.Style()
        if mode in ("dark", "light") and HAS_SV_TTK:
            sv_ttk.set_theme(mode)
        else:
            style.theme_use(self.native_theme)
        style.configure("TButton", padding=(4, 4))

    def toggle_theme(self):
        order = ["dark", "light", "default"] if HAS_SV_TTK else ["default"]
        nxt = order[(order.index(self.theme_mode) + 1) % len(order)] if self.theme_mode in order else order[0]
        self.theme_mode = nxt
        self.apply_theme(self.theme_mode)
        self.save_config()
        self.update_status(f"Theme switched to {self.theme_mode.title()} mode.")

    def toggle_stay_awake(self):
        self.run_adb(["shell", "svc", "power", "stayon", "true" if self.stay_awake.get() else "false"])

    def poll_telemetry(self):
        dev = self.selected_device.get()
        if dev and dev != "No devices found":
            def parse_bat(out):
                lvl = re.search(r"level:\s*(\d+)", out)
                temp = re.search(r"temperature:\s*(\d+)", out)
                chg = " [Chg]" if any(k in out for k in ("AC powered: true", "USB powered: true", "Wireless powered: true", "AC: true", "USB: true")) else ""
                if lvl:
                    t_str = f"{int(temp.group(1)) / 10:.1f}°C" if temp else "--°C"
                    self.telemetry_var.set(f"Bat: {lvl.group(1)}%{chg} | {t_str}")
            self.run_adb(["shell", "dumpsys", "battery"], callback=parse_bat)
        self.root.after(20000, self.poll_telemetry)

    def fetch_resolution(self):
        def parse_res(output):
            match = re.search(r"(\d+)x(\d+)", output)
            if match:
                self.screen_w, self.screen_h = int(match.group(1)), int(match.group(2))
                self.res_var.set(f"{self.screen_w}x{self.screen_h}")
                self.tap_x.set(str(self.screen_w // 2))
                self.tap_y.set(str(self.screen_h // 2))
        self.run_adb(["shell", "wm", "size"], callback=parse_res)


    def unlock_phone(self):
        win = tk.Toplevel(self.root)
        win.title("Unlock Device (PIN or Pattern)")
        win.geometry("330x420")
        win.resizable(False, False)

        ttk.Label(win, text="Option 1: PIN / Password").pack(anchor="w", padx=12, pady=(10, 2))
        pin_var = tk.StringVar(value=self.saved_pin)
        rem_var = tk.BooleanVar(value=bool(self.saved_pin))
        p_ent = ttk.Entry(win, textvariable=pin_var, show="*")
        p_ent.pack(fill="x", padx=12)
        p_ent.focus()

        p_opts = ttk.Frame(win)
        p_opts.pack(fill="x", padx=12, pady=4)
        ttk.Checkbutton(p_opts, text="Remember PIN", variable=rem_var).pack(side="left")

        def wake_and_swipe(cmd):
            subprocess.run(cmd + ["shell", "input", "keyevent", "224"], capture_output=True)
            time.sleep(0.4)
            cx = self.screen_w // 2
            subprocess.run(cmd + ["shell", "input", "swipe", str(cx), str(int(self.screen_h * 0.8)), str(cx), str(int(self.screen_h * 0.3)), "250"], capture_output=True)
            time.sleep(0.4)

        def run_pin_unlock():
            pin = pin_var.get()
            if not pin:
                return
            self.saved_pin = pin if rem_var.get() else ""
            self.save_config()
            win.destroy()
            def task():
                cmd = ["adb"] + (["-s", self.selected_device.get()] if self.selected_device.get() not in ("", "No devices found") else [])
                wake_and_swipe(cmd)
                self.send_raw_string(pin)
                time.sleep(0.3)
                subprocess.run(cmd + ["shell", "input", "keyevent", "66"], capture_output=True)
                self.update_status("Sent PIN unlock sequence.")
            threading.Thread(target=task, daemon=True).start()

        ttk.Button(p_opts, text="Unlock with PIN", command=run_pin_unlock).pack(side="right")
        p_ent.bind("<Return>", lambda e: run_pin_unlock())

        ttk.Separator(win, orient="horizontal").pack(fill="x", padx=12, pady=8)
        ttk.Label(win, text="Option 2: 3x3 Pattern Grid (Click Dots in Order)").pack(anchor="w", padx=12)

        seq = []
        seq_var = tk.StringVar(value="Pattern: (none)")
        ttk.Label(win, textvariable=seq_var, font=("DejaVu Sans Mono", 9)).pack(anchor="w", padx=12, pady=2)

        grid_f = ttk.Frame(win)
        grid_f.pack(pady=4)
        dot_btns = {}
        def pick_dot(n):
            if n not in seq:
                seq.append(n)
                dot_btns[n].config(text=f"[{n}]")
                seq_var.set("Pattern: " + " -> ".join(map(str, seq)))

        for i in range(1, 10):
            b = ttk.Button(grid_f, text=f"  {i}  ", width=6, command=lambda n=i: pick_dot(n))
            b.grid(row=(i - 1) // 3, column=(i - 1) % 3, padx=6, pady=4)
            dot_btns[i] = b

        def clear_pat():
            seq.clear()
            seq_var.set("Pattern: (none)")
            for i, b in dot_btns.items():
                b.config(text=f"  {i}  ")

        def run_pattern_unlock():
            if len(seq) < 2:
                return
            pat = list(seq)
            win.destroy()
            def task():
                cmd = ["adb"] + (["-s", self.selected_device.get()] if self.selected_device.get() not in ("", "No devices found") else [])
                wake_and_swipe(cmd)
                # Map 1-9 dots onto standard Android lockscreen pattern bounds
                xs = [int(self.screen_w * f) for f in (0.25, 0.50, 0.75)]
                ys = [int(self.screen_h * f) for f in (0.50, 0.62, 0.74)]
                pts = {i: (xs[(i - 1) % 3], ys[(i - 1) // 3]) for i in range(1, 10)}
                for idx in range(len(pat) - 1):
                    x1, y1 = pts[pat[idx]]
                    x2, y2 = pts[pat[idx + 1]]
                    subprocess.run(cmd + ["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "180"], capture_output=True)
                self.update_status("Sent 3x3 pattern unlock.")
            threading.Thread(target=task, daemon=True).start()

        pat_bar = ttk.Frame(win)
        pat_bar.pack(fill="x", padx=12, pady=8)
        ttk.Button(pat_bar, text="Clear Dots", command=clear_pat).pack(side="left")
        ttk.Button(pat_bar, text="Unlock Pattern", command=run_pattern_unlock).pack(side="right")

    def set_brightness(self, val=None):
        level = int(float(val if val is not None else self.brightness_var.get()))
        norm = round(level / 255.0, 3)
        cmd = f"settings put system screen_brightness_mode 0; settings put system screen_brightness {level}; cmd display set-brightness {norm}"
        self.run_adb(["shell", cmd])

    def toggle_rotation_lock(self):
        def check_rot(out):
            new_val = "0" if out.strip() == "1" else "1"
            self.run_adb(["shell", "settings", "put", "system", "accelerometer_rotation", new_val])
            self.update_status(f"Auto-Rotate: {'Enabled' if new_val == '1' else 'Locked'}")
        self.run_adb(["shell", "settings", "get", "system", "accelerometer_rotation"], callback=check_rot)

    def send_tap(self):
        x, y = self.tap_x.get().strip(), self.tap_y.get().strip()
        if x.isdigit() and y.isdigit():
            self.run_adb(["shell", "input", "tap", x, y])
        else:
            self.update_status("Invalid X/Y coordinates.")

    def send_swipe(self, direction):
        cx, cy = self.screen_w // 2, self.screen_h // 2
        dx, dy = int(self.screen_w * 0.35), int(self.screen_h * 0.25)
        coords = {
            "scroll_down": (cx, cy + dy, cx, cy - dy),
            "scroll_up": (cx, cy - dy, cx, cy + dy),
            "swipe_left": (cx + dx, cy, cx - dx, cy),
            "swipe_right": (cx - dx, cy, cx + dx, cy),
        }
        x1, y1, x2, y2 = coords[direction]
        self.run_adb(["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "250"])

    def send_keyevent(self, keycode):
        self.run_adb(["shell", "input", "keyevent", str(keycode)])

    def send_raw_string(self, raw_text):
        escaped = ADBCore.escape_shell_text(raw_text)
        if escaped:
            self.run_adb(["shell", "input", "text", escaped])

    def send_text(self):
        raw = self.text_var.get()
        if raw:
            self.send_raw_string(raw)
            self.text_var.set("")

    def paste_pc_clipboard(self):
        try:
            clip = self.root.clipboard_get()
            if clip:
                self.send_raw_string(clip.splitlines()[0])
                self.update_status("Pasted PC clipboard to phone.")
        except tk.TclError:
            self.update_status("PC clipboard is empty.")

    def send_ctrl_s(self):
        self.run_adb(["shell", "input", "keycombination", "113", "47"])

    def on_key_nav(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
            return
        keymap = {"Up": 19, "Down": 20, "Left": 21, "Right": 22, "Return": 23, "Escape": 4, "BackSpace": 67}
        if event.keysym in keymap:
            self.send_keyevent(keymap[event.keysym])


    def toggle_live_stream(self):
        if not self.live_stream.get():
            for pr in self.stream_procs:
                try:
                    pr.terminate()
                except Exception:
                    pass
            self.stream_procs.clear()
            self.update_status("Live H.264 stream stopped.")
            return

        self.auto_refresh.set(False)
        self.update_status("Starting H.264 stream (requires ffmpeg)...")

        def stream_worker():
            dev = self.selected_device.get()
            adb_cmd = ["adb"] + (["-s", dev] if dev and dev != "No devices found" else [])
            # Downscale on device to 540x1200 for low-latency Wi-Fi streaming
            rec_cmd = adb_cmd + ["exec-out", "screenrecord", "--output-format=h264", "--bit-rate", "2000000", "-"]
            ff_cmd = ["ffmpeg", "-loglevel", "quiet", "-i", "pipe:0", "-vf", "fps=15", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"]

            try:
                p_adb = subprocess.Popen(rec_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                p_ff = subprocess.Popen(ff_cmd, stdin=p_adb.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.stream_procs = [p_adb, p_ff]
                buf = bytearray()
                while self.live_stream.get() and p_ff.poll() is None:
                    chunk = p_ff.stdout.read(4096)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    a = buf.find(b"\xff\xd8")
                    b = buf.find(b"\xff\xd9")
                    if a != -1 and b != -1 and b > a:
                        jpg = bytes(buf[a:b + 2])
                        del buf[:b + 2]
                        try:
                            img = Image.open(io.BytesIO(jpg))
                            avail_w = max(280, self.right_col.winfo_width() - 24)
                            avail_h = max(420, self.right_col.winfo_height() - 60)
                            ratio = min(avail_w / self.screen_w, avail_h / self.screen_h)
                            self.disp_w = int(self.screen_w * ratio)
                            self.disp_h = int(self.screen_h * ratio)
                            img = img.resize((self.disp_w, self.disp_h), Image.Resampling.BILINEAR)
                            photo = ImageTk.PhotoImage(img)
                            self.root.after(0, lambda ph=photo: self.render_preview_image(ph))
                        except Exception:
                            pass
            except FileNotFoundError:
                self.root.after(0, lambda: (self.live_stream.set(False), self.update_status("ffmpeg not found (install via: sudo apt install ffmpeg)")))
            except Exception as e:
                self.update_status(f"Stream ended: {e}")
            finally:
                for pr in self.stream_procs:
                    try:
                        pr.terminate()
                    except Exception:
                        pass
                self.stream_procs.clear()

        threading.Thread(target=stream_worker, daemon=True).start()

    def capture_preview(self):
        if self.is_capturing:
            return
        self.is_capturing = True
        def task():
            cmd = ["adb"]
            dev = self.selected_device.get()
            if dev and dev != "No devices found":
                cmd.extend(["-s", dev])
            cmd.extend(["exec-out", "screencap", "-p"])
            try:
                res = subprocess.run(cmd, capture_output=True, timeout=6)
                if res.returncode == 0 and res.stdout:
                    img = Image.open(io.BytesIO(res.stdout))
                    self.screen_w, self.screen_h = img.size
                    avail_w = max(280, self.right_col.winfo_width() - 24)
                    avail_h = max(420, self.right_col.winfo_height() - 60)
                    ratio = min(avail_w / self.screen_w, avail_h / self.screen_h)
                    self.disp_w = int(self.screen_w * ratio)
                    self.disp_h = int(self.screen_h * ratio)
                    img = img.resize((self.disp_w, self.disp_h), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img)
                    def update_img():
                        self.render_preview_image(photo)
                        self.res_var.set(f"{self.screen_w}x{self.screen_h}")
                        if self.auto_refresh.get():
                            self.root.after(1200, self.capture_preview)
                    self.root.after(0, update_img)
            except Exception as e:
                self.update_status(f"Preview error: {e}")
            finally:
                self.is_capturing = False
        self.draw_mode = tk.BooleanVar(value=False)
        self.crop_mode = tk.BooleanVar(value=False)
        self.crop_rect_id = None
        self.draw_points = []
        self.canvas_img_id = None
        self.live_stream = tk.BooleanVar(value=False)
        self.stream_procs = []
        threading.Thread(target=task, daemon=True).start()


    def render_preview_image(self, photo):
        self.preview_photo = photo
        if self.canvas_text_id:
            self.screen_canvas.delete(self.canvas_text_id)
            self.canvas_text_id = None
        if self.canvas_img_id is None:
            self.canvas_img_id = self.screen_canvas.create_image(0, 0, anchor="nw", image=photo)
        else:
            self.screen_canvas.itemconfig(self.canvas_img_id, image=photo)
        self.screen_canvas.tag_lower(self.canvas_img_id)
        self.screen_canvas.tag_raise("ink")

    def on_preview_drag(self, event):
        if not self.drag_start:
            return
        if self.crop_mode.get():
            x0, y0 = self.drag_start
            if self.crop_rect_id:
                self.screen_canvas.delete(self.crop_rect_id)
            self.crop_rect_id = self.screen_canvas.create_rectangle(
                x0, y0, event.x, event.y,
                outline="#ffcc00", width=3, dash=(6, 4), tags="ink"
            )
            self.screen_canvas.tag_raise(self.crop_rect_id)
            return
        if self.draw_mode.get() and self.draw_points:
            lx, ly = self.draw_points[-1]
            if abs(event.x - lx) >= 3 or abs(event.y - ly) >= 3:
                line_id = self.screen_canvas.create_line(
                    lx, ly, event.x, event.y,
                    fill="#00e5ff", width=3, capstyle="round", tags="ink"
                )
                self.screen_canvas.tag_raise(line_id)
                self.draw_points.append((event.x, event.y))

    def send_drawn_path(self, pts):
        if len(pts) < 2:
            return
        # Downsample path to max 18 segments so ADB executes smoothly
        step = max(1, len(pts) // 18)
        sampled = pts[::step]
        if sampled[-1] != pts[-1]:
            sampled.append(pts[-1])
        scaled = [(int(x * (self.screen_w / self.disp_w)), int(y * (self.screen_h / self.disp_h))) for x, y in sampled]

        def worker():
            cmd = ["adb"] + (["-s", self.selected_device.get()] if self.selected_device.get() not in ("", "No devices found") else [])
            # Batch DOWN -> MOVE -> UP into one single adb shell invocation for smooth strokes
            x0, y0 = scaled[0]
            xe, ye = scaled[-1]
            cmds = [f"input motionevent DOWN {x0} {y0}"]
            cmds.extend(f"input motionevent MOVE {mx} {my}" for mx, my in scaled[1:-1])
            cmds.append(f"input motionevent UP {xe} {ye}")
            subprocess.run(cmd + ["shell", "; ".join(cmds)], capture_output=True)
            self.update_status(f"Sent freehand stroke ({len(scaled)} points).")
            if not self.auto_refresh.get() and not self.live_stream.get():
                self.root.after(500, self.capture_preview)

        threading.Thread(target=worker, daemon=True).start()


    def capture_cropped_region(self, left, top, right, bottom):
        if right - left < 10 or bottom - top < 10:
            self.update_status("Crop area too small.")
            return
        self.update_status(f"Capturing cropped PNG ({right-left}x{bottom-top})...")

        def worker():
            cmd = ["adb"] + (["-s", self.selected_device.get()] if self.selected_device.get() not in ("", "No devices found") else [])
            try:
                res = subprocess.run(cmd + ["exec-out", "screencap", "-p"], capture_output=True, timeout=6)
                if res.returncode == 0 and res.stdout:
                    img = Image.open(io.BytesIO(res.stdout))
                    # Clamp coordinates within native image dimensions
                    box = (max(0, left), max(0, top), min(img.width, right), min(img.height, bottom))
                    cropped = img.crop(box)
                    out_file = os.path.join(os.getcwd(), f"phone_crop_{int(time.time())}.png")
                    cropped.save(out_file, "PNG")
                    self.update_status(f"Saved crop: {os.path.basename(out_file)}")
            except Exception as e:
                self.update_status(f"Crop error: {e}")

        threading.Thread(target=worker, daemon=True).start()

    def on_preview_press(self, event):
        if self.preview_photo or self.crop_mode.get():
            self.drag_start = (event.x, event.y)
            if self.crop_mode.get():
                x0, y0 = self.drag_start
                self.drag_start = None
                self.crop_rect_id = None
                rx1, rx2 = sorted([x0, event.x])
                ry1, ry2 = sorted([y0, event.y])
                sx1 = int(rx1 * (self.screen_w / self.disp_w))
                sy1 = int(ry1 * (self.screen_h / self.disp_h))
                sx2 = int(rx2 * (self.screen_w / self.disp_w))
                sy2 = int(ry2 * (self.screen_h / self.disp_h))
                self.capture_cropped_region(sx1, sy1, sx2, sy2)
                return
        if self.draw_mode.get():
                self.draw_points = [(event.x, event.y)]

    def on_preview_release(self, event):
        if not self.preview_photo or not self.drag_start:
            return
        if self.crop_mode.get():
            x0, y0 = self.drag_start
            self.drag_start = None
            self.crop_rect_id = None
            rx1, rx2 = sorted([x0, event.x])
            ry1, ry2 = sorted([y0, event.y])
            sx1 = int(rx1 * (self.screen_w / self.disp_w))
            sy1 = int(ry1 * (self.screen_h / self.disp_h))
            sx2 = int(rx2 * (self.screen_w / self.disp_w))
            sy2 = int(ry2 * (self.screen_h / self.disp_h))
            self.capture_cropped_region(sx1, sy1, sx2, sy2)
            return
        if self.draw_mode.get():
            pts = list(self.draw_points)
            if not pts or pts[-1] != (event.x, event.y):
                pts.append((event.x, event.y))
            self.draw_points = []
            self.drag_start = None
            if len(pts) >= 2:
                self.send_drawn_path(pts)
            return

        x1 = int(self.drag_start[0] * (self.screen_w / self.disp_w))
        y1 = int(self.drag_start[1] * (self.screen_h / self.disp_h))
        x2 = int(event.x * (self.screen_w / self.disp_w))
        y2 = int(event.y * (self.screen_h / self.disp_h))
        self.drag_start = None
        now = time.time()
        delay = round(min(5.0, now - self.last_touch_time), 2) if self.last_touch_time else 0.5
        self.last_touch_time = now

        if abs(x2 - x1) < 25 and abs(y2 - y1) < 25:
            self.tap_x.set(str(x1))
            self.tap_y.set(str(y1))
            self.run_adb(["shell", "input", "tap", str(x1), str(y1)])
            if self.rec_touch_var.get():
                self.touch_seq.append({"type": "tap", "x": x1, "y": y1, "delay": delay})
                self.save_config()
                self.update_status(f"Recorded step #{len(self.touch_seq)}: Tap ({x1},{y1})")
        else:
            self.run_adb(["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "250"])
            if self.rec_touch_var.get():
                self.touch_seq.append({"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "delay": delay})
                self.save_config()
                self.update_status(f"Recorded step #{len(self.touch_seq)}: Swipe")

        if not self.auto_refresh.get():
            self.root.after(650, self.capture_preview)

    def load_packages(self):
        cmd = ["shell", "pm", "list", "packages"]
        if not self.include_system.get():
            cmd.append("-3")
        def parse_pkgs(output):
            pkgs = sorted([l.replace("package:", "").strip() for l in output.splitlines() if l.startswith("package:")])
            if pkgs:
                self.all_packages = pkgs
                self.pkg_combo["values"] = pkgs
                if self.selected_pkg.get() not in pkgs:
                    self.selected_pkg.set(pkgs[0])
                self.update_status(f"Loaded {len(pkgs)} {'total' if self.include_system.get() else '3rd-party'} apps.")
            else:
                self.update_status("No matching apps found.")
        self.run_adb(cmd, callback=parse_pkgs)

    def filter_packages(self, event=None):
        if not self.all_packages:
            return
        q = self.selected_pkg.get().strip().lower()
        if not q or q.startswith("click"):
            self.pkg_combo["values"] = self.all_packages
            return
        matches = [p for p in self.all_packages if q in p.lower()]
        self.pkg_combo["values"] = matches if matches else self.all_packages

    def launch_app(self):
        pkg = self.selected_pkg.get().strip()
        if pkg and not pkg.startswith("Click"):
            self.run_adb(["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"])

    def stop_app(self):
        pkg = self.selected_pkg.get().strip()
        if pkg and not pkg.startswith("Click"):
            self.run_adb(["shell", "am", "force-stop", pkg])

    def inspect_app_info(self):
        pkg = self.selected_pkg.get().strip()
        if not pkg or pkg.startswith("Click"):
            self.update_status("Select an app package first.")
            return
        def on_dump(out):
            lines = []
            for line in out.splitlines():
                s = line.strip()
                if any(s.startswith(k) for k in ("versionName=", "versionCode=", "codePath=", "firstInstallTime=")):
                    lines.append(s)
                elif "granted=true" in s and "android.permission." in s:
                    lines.append("PERM: " + s.split(":")[0].replace("android.permission.", ""))
            self.shell_out.delete("1.0", "end")
            self.shell_out.insert("end", f"=== {pkg} ===\n" + ("\n".join(lines[:40]) if lines else "No details found."))
        self.run_adb(["shell", "dumpsys", "package", pkg], callback=on_dump)

    def pull_apk(self):
        pkg = self.selected_pkg.get().strip()
        if not pkg or pkg.startswith("Click"):
            return
        def on_path(output):
            lines = [l.replace("package:", "").strip() for l in output.splitlines() if l.startswith("package:")]
            if lines:
                self.run_adb(["pull", lines[0], os.path.join(os.getcwd(), f"{pkg}.apk")])
        self.run_adb(["shell", "pm", "path", pkg], callback=on_path)

    def uninstall_app(self):
        pkg = self.selected_pkg.get().strip()
        if pkg and not pkg.startswith("Click") and messagebox.askyesno("Confirm", f"Uninstall {pkg}?"):
            self.run_adb(["uninstall", pkg], callback=lambda _: self.load_packages())

    def install_apk_dialog(self):
        apk_path = filedialog.askopenfilename(title="Select APK", filetypes=[("Android Package", "*.apk"), ("All Files", "*.*")])
        if apk_path:
            self.install_apk_file(apk_path)

    def on_apk_drop(self, event):
        for f in self.root.tk.splitlist(event.data):
            if f.lower().endswith(".apk"):
                self.install_apk_file(f)
                return
        self.update_status("Dropped file is not an .apk")

    def install_apk_file(self, apk_path):
        self.update_status(f"Installing {os.path.basename(apk_path)}...")
        def task():
            targets = self.get_target_devices() or [None]
            try:
                last_msg = ""
                for dev in targets:
                    cmd = ["adb"] + (["-s", dev] if dev else [])
                    res = subprocess.run(cmd + ["install", "-r", apk_path], capture_output=True, text=True, timeout=60)
                    last_msg = res.stdout.strip() or res.stderr.strip()
                prefix = f"[ALL x{len(targets)}] " if (self.broadcast_all.get() and len(targets) > 1) else ""
                self.update_status(f"{prefix}APK: {last_msg}")
            except Exception as e:
                self.update_status(f"APK Error: {e}")
        threading.Thread(target=task, daemon=True).start()

    def launch_scrcpy(self):
        dev = self.selected_device.get()
        cmd = ["scrcpy"] + (["-s", dev] if dev and dev != "No devices found" else [])
        try:
            subprocess.Popen(cmd)
            self.update_status("Launched scrcpy mirror.")
        except FileNotFoundError:
            messagebox.showinfo("scrcpy Not Found", "Install 'scrcpy' for external hardware mirroring.")

    def pull_screenshot(self):
        out_path = os.path.join(os.getcwd(), "phone_screen.png")
        def task():
            cmd = ["adb"]
            dev = self.selected_device.get()
            if dev and dev != "No devices found":
                cmd.extend(["-s", dev])
            res = subprocess.run(cmd + ["exec-out", "screencap", "-p"], capture_output=True, timeout=6)
            if res.returncode == 0 and res.stdout:
                open(out_path, "wb").write(res.stdout)
                self.update_status(f"Saved: {out_path}")
        threading.Thread(target=task, daemon=True).start()

    def toggle_screenrecord(self):
        if not self.rec_proc:
            cmd = ["adb"]
            dev = self.selected_device.get()
            if dev and dev != "No devices found":
                cmd.extend(["-s", dev])
            self.rec_proc = subprocess.Popen(cmd + ["shell", "screenrecord", "/sdcard/adb_rec.mp4"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.rec_btn_text.set("Stop & Pull")
            self.update_status("Recording screen on phone...")
        else:
            self.rec_btn_text.set("Pulling...")
            proc, self.rec_proc = self.rec_proc, None
            def stop_and_pull():
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except Exception:
                    proc.kill()
                time.sleep(1.2)
                cmd = ["adb"]
                dev = self.selected_device.get()
                if dev and dev != "No devices found":
                    cmd.extend(["-s", dev])
                out_file = os.path.join(os.getcwd(), f"phone_rec_{int(time.time())}.mp4")
                res = subprocess.run(cmd + ["pull", "/sdcard/adb_rec.mp4", out_file], capture_output=True, text=True)
                subprocess.run(cmd + ["shell", "rm", "-f", "/sdcard/adb_rec.mp4"], capture_output=True)
                self.root.after(0, lambda: self.rec_btn_text.set("Record MP4"))
                self.update_status(f"Saved: {os.path.basename(out_file)}" if res.returncode == 0 else "Failed to pull video.")
            threading.Thread(target=stop_and_pull, daemon=True).start()

    def push_file_dialog(self):
        local_path = filedialog.askopenfilename(title="Select File to Send to Phone")
        if local_path:
            self.run_adb(["push", local_path, f"/sdcard/Download/{os.path.basename(local_path)}"])

    def pull_file_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Pull File from Phone")
        win.geometry("460x360")
        folder_var = tk.StringVar(value="/sdcard/Download")
        top = ttk.Frame(win)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Radiobutton(top, text="Downloads", variable=folder_var, value="/sdcard/Download", command=lambda: load_dir()).pack(side="left", padx=4)
        ttk.Radiobutton(top, text="Camera", variable=folder_var, value="/sdcard/DCIM/Camera", command=lambda: load_dir()).pack(side="left", padx=4)
        lst_frame = ttk.Frame(win)
        lst_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        sc = ttk.Scrollbar(lst_frame)
        sc.pack(side="right", fill="y")
        lb = tk.Listbox(lst_frame, yscrollcommand=sc.set, bg="#1e1e1e", fg="#f5f5f5", font=("DejaVu Sans Mono", 9))
        lb.pack(side="left", fill="both", expand=True)
        sc.config(command=lb.yview)
        def load_dir():
            lb.delete(0, "end")
            lb.insert("end", "Loading files...")
            def on_ls(out):
                lb.delete(0, "end")
                files = [f.strip() for f in out.splitlines() if f.strip() and not f.startswith("ls:")]
                for f in (files[:30] if files else ["(No files found)"]):
                    lb.insert("end", f)
            self.run_adb(["shell", "ls", "-1t", folder_var.get()], callback=on_ls)
        def do_pull():
            sel = lb.curselection()
            if sel:
                fname = lb.get(sel[0])
                if not fname.startswith("(") and fname != "Loading files...":
                    win.destroy()
                    self.run_adb(["pull", f"{folder_var.get()}/{fname}", os.path.join(os.getcwd(), fname)])
        ttk.Button(win, text="Download Selected File to PC", command=do_pull).pack(pady=(0, 10))
        load_dir()

    def run_custom_shell(self, custom_cmd=None):
        raw = (custom_cmd or self.shell_cmd_var.get()).strip()
        if not raw:
            return
        if not custom_cmd:
            self.shell_cmd_var.set("")
        def on_out(output):
            self.shell_out.delete("1.0", "end")
            self.shell_out.insert("end", output if output else "(Executed with no output)")
        self.run_adb(["shell"] + raw.split(), callback=on_out)

    def clear_selected_app_data(self):
        pkg = self.selected_pkg.get().strip()
        if pkg and not pkg.startswith("Click"):
            self.run_custom_shell(f"pm clear {pkg}")

    def toggle_phone_wifi(self):
        def check(out):
            self.run_custom_shell(f"cmd wifi set-wifi-enabled {'disabled' if 'enabled' in out.lower() else 'enabled'}")
        self.run_adb(["shell", "cmd", "wifi", "status"], callback=check)

    def add_custom_macro_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Add Custom Macro")
        win.geometry("360x185")
        win.resizable(False, False)
        ttk.Label(win, text="Button Label:").pack(anchor="w", padx=12, pady=(10, 2))
        lbl_var = tk.StringVar()
        ttk.Entry(win, textvariable=lbl_var, width=34).pack(padx=12, fill="x")
        ttk.Label(win, text="ADB Shell Command:").pack(anchor="w", padx=12, pady=(8, 2))
        cmd_var = tk.StringVar()
        c_ent = ttk.Entry(win, textvariable=cmd_var, width=34)
        c_ent.pack(padx=12, fill="x")
        def save_macro():
            name, cmd = lbl_var.get().strip(), cmd_var.get().strip()
            if name and cmd:
                self.custom_macros.append({"name": name, "cmd": cmd})
                self.save_config()
                self.render_custom_macros()
                win.destroy()
        c_ent.bind("<Return>", lambda e: save_macro())
        ttk.Button(win, text="Save Macro", command=save_macro).pack(pady=12)

    def render_custom_macros(self):
        for w in self.user_macro_row.winfo_children():
            w.destroy()
        for c in range(3):
            self.user_macro_row.columnconfigure(c, weight=1, uniform="um")
        for idx, m in enumerate(self.custom_macros[-6:]):
            ttk.Button(self.user_macro_row, text=m["name"], command=lambda c=m["cmd"]: self.run_custom_shell(c)).grid(row=idx // 3, column=idx % 3, sticky="ew", padx=2, pady=2)

    def copy_shell_output(self):
        out = self.shell_out.get("1.0", "end").strip()
        if out:
            self.root.clipboard_clear()
            self.root.clipboard_append(out)
            self.update_status("Copied shell output to clipboard.")

    def clear_custom_macros(self):
        if messagebox.askyesno("Reset Macros", "Remove all custom macro buttons?"):
            self.custom_macros = []
            self.save_config()
            self.render_custom_macros()

    def start_logcat(self):
        if self.logcat_proc:
            return
        cmd = ["adb"]
        dev = self.selected_device.get()
        if dev and dev != "No devices found":
            cmd.extend(["-s", dev])
        self.logcat_proc = subprocess.Popen(cmd + ["logcat", "-v", "time"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        self.update_status("Logcat started.")
        def reader():
            for line in self.logcat_proc.stdout:
                if not self.logcat_proc:
                    break
                flt = self.log_filter.get().strip().lower()
                if not flt or flt in line.lower():
                    self.root.after(0, lambda l=line: self.append_log(l))
        threading.Thread(target=reader, daemon=True).start()

    def stop_logcat(self):
        if self.logcat_proc:
            self.logcat_proc.terminate()
            self.logcat_proc = None
            self.update_status("Logcat stopped.")

    def append_log(self, line):
        self.log_text.insert("end", line)
        if int(self.log_text.index("end-1c").split(".")[0]) > 400:
            self.log_text.delete("1.0", "50.0")
        self.log_text.see("end")

    def search_manual(self):
        query = self.manual_search_var.get().strip()
        self.manual_text.tag_remove("highlight", "1.0", "end")
        if not query:
            return
        start, first = "1.0", None
        while True:
            pos = self.manual_text.search(query, start, stopindex="end", nocase=True)
            if not pos:
                break
            if not first:
                first = pos
            end = f"{pos}+{len(query)}c"
            self.manual_text.tag_add("highlight", pos, end)
            start = end
        self.manual_text.tag_config("highlight", background="#ffcc00", foreground="#000000")
        if first:
            self.manual_text.see(first)

    def popout_manual(self):
        open_popout_manual(self.root, self.manual_text.get("1.0", "end"))


    def port_forward_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("ADB Port Tunneling (Reverse / Forward)")
        win.geometry("420x310")
        win.resizable(False, False)

        mode_var = tk.StringVar(value="reverse")
        phone_port = tk.StringVar(value="8000")
        pc_port = tk.StringVar(value="8000")

        top = ttk.Frame(win)
        top.pack(fill="x", padx=12, pady=8)
        ttk.Radiobutton(top, text="Reverse (Phone -> PC Server)", variable=mode_var, value="reverse").pack(side="left", padx=4)
        ttk.Radiobutton(top, text="Forward (PC -> Phone Port)", variable=mode_var, value="forward").pack(side="left", padx=4)

        p_row = ttk.Frame(win)
        p_row.pack(fill="x", padx=12, pady=4)
        ttk.Label(p_row, text="Phone Port:").pack(side="left")
        ttk.Entry(p_row, textvariable=phone_port, width=7).pack(side="left", padx=(4, 10))
        ttk.Label(p_row, text="PC Port:").pack(side="left")
        ttk.Entry(p_row, textvariable=pc_port, width=7).pack(side="left", padx=(4, 10))

        out_box = tk.Text(win, height=8, font=("DejaVu Sans Mono", 9), bg="#1e1e1e", fg="#66d9ef", padx=8, pady=8)
        out_box.pack(fill="both", expand=True, padx=12, pady=6)

        def refresh_tunnels():
            def show_list(res_rev):
                def show_fwd(res_fwd):
                    out_box.delete("1.0", "end")
                    out_box.insert("end", "=== REVERSE (Phone -> PC) ===\n" + (res_rev or "(none)") + "\n\n=== FORWARD (PC -> Phone) ===\n" + (res_fwd or "(none)"))
                self.run_adb(["forward", "--list"], use_device=False, callback=show_fwd)
            self.run_adb(["reverse", "--list"], callback=show_list)

        def add_tunnel():
            m = mode_var.get()
            p1, p2 = phone_port.get().strip(), pc_port.get().strip()
            if not (p1.isdigit() and p2.isdigit()):
                return
            args = ["reverse", f"tcp:{p1}", f"tcp:{p2}"] if m == "reverse" else ["forward", f"tcp:{p2}", f"tcp:{p1}"]
            self.run_adb(args, callback=lambda _: refresh_tunnels())

        def clear_tunnels():
            self.run_adb(["reverse", "--remove-all"], callback=lambda _: self.run_adb(["forward", "--remove-all"], use_device=False, callback=lambda __: refresh_tunnels()))

        ttk.Button(p_row, text="Map Port", command=add_tunnel).pack(side="right")
        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(bot, text="Refresh List", command=refresh_tunnels).pack(side="left")
        ttk.Button(bot, text="Remove All Tunnels", command=clear_tunnels).pack(side="right")
        refresh_tunnels()


    def proxy_manager_dialog(self):
        import socket
        win = tk.Toplevel(self.root)
        win.title("Android Global HTTP Proxy")
        win.geometry("360x210")
        win.resizable(False, False)

        # Auto-detect Kali local LAN IP
        local_ip = "127.0.0.1"
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
        except Exception:
            pass

        host_var = tk.StringVar(value=local_ip)
        port_var = tk.StringVar(value="8080")
        cur_var = tk.StringVar(value="Current Proxy: Checking...")

        ttk.Label(win, textvariable=cur_var, font=("DejaVu Sans Mono", 9)).pack(anchor="w", padx=12, pady=(10, 6))

        row = ttk.Frame(win)
        row.pack(fill="x", padx=12, pady=4)
        ttk.Label(row, text="PC IP:").pack(side="left")
        ttk.Entry(row, textvariable=host_var, width=16).pack(side="left", padx=(4, 8))
        ttk.Label(row, text="Port:").pack(side="left")
        ttk.Entry(row, textvariable=port_var, width=6).pack(side="left", padx=4)

        def refresh_proxy():
            self.run_adb(["shell", "settings", "get", "global", "http_proxy"], callback=lambda out: cur_var.set(f"Current Proxy: {out if out and out != 'null' else 'None (:0)'}"))

        def set_proxy():
            h, pt = host_var.get().strip(), port_var.get().strip()
            if h and pt.isdigit():
                self.run_adb(["shell", "settings", "put", "global", "http_proxy", f"{h}:{pt}"], callback=lambda _: refresh_proxy())

        def clear_proxy():
            self.run_adb(["shell", "settings", "put", "global", "http_proxy", ":0"], callback=lambda _: refresh_proxy())

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=12, pady=14)
        ttk.Button(btns, text="Enable Proxy", command=set_proxy).pack(side="left", padx=2)
        ttk.Button(btns, text="Clear Proxy (:0)", command=clear_proxy).pack(side="right", padx=2)
        refresh_proxy()


    def ui_inspector_dialog(self):
        import xml.etree.ElementTree as ET
        win = tk.Toplevel(self.root)
        win.title("UI Element Inspector (uiautomator)")
        win.geometry("540x400")

        top = ttk.Frame(win)
        top.pack(fill="x", padx=10, pady=8)
        status_lbl = ttk.Label(top, text="Dumping screen UI hierarchy...")
        status_lbl.pack(side="left")

        lst_frame = ttk.Frame(win)
        lst_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        sc = ttk.Scrollbar(lst_frame)
        sc.pack(side="right", fill="y")
        lb = tk.Listbox(lst_frame, yscrollcommand=sc.set, bg="#1e1e1e", fg="#f5f5f5", font=("DejaVu Sans Mono", 9))
        lb.pack(side="left", fill="both", expand=True)
        sc.config(command=lb.yview)

        nodes = []

        def dump_ui():
            lb.delete(0, "end")
            nodes.clear()
            status_lbl.config(text="Querying uiautomator...")
            def on_xml(out):
                xml_start = out.find("<?xml")
                xml_end = out.rfind("</hierarchy>")
                if xml_start == -1 or xml_end == -1:
                    status_lbl.config(text="Failed to dump UI XML (screen may be locked/secure).")
                    return
                try:
                    root_xml = ET.fromstring(out[xml_start:xml_end + 12])
                    for elem in root_xml.iter("node"):
                        text = elem.attrib.get("text", "").strip()
                        desc = elem.attrib.get("content-desc", "").strip()
                        res_id = elem.attrib.get("resource-id", "").split("/")[-1]
                        clickable = elem.attrib.get("clickable") == "true"
                        bounds = elem.attrib.get("bounds", "")
                        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
                        if m and (text or desc or clickable):
                            x1, y1, x2, y2 = map(int, m.groups())
                            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                            label = text or desc or res_id or "(clickable)"
                            tag = "[Click]" if clickable else "[Text] "
                            nodes.append((cx, cy, label))
                            lb.insert("end", f"{tag} ({cx:4d},{cy:4d}) | {label[:45]}")
                    status_lbl.config(text=f"Found {len(nodes)} UI elements (Double-click to Tap)")
                except Exception as e:
                    status_lbl.config(text=f"XML Parse Error: {e}")
            self.run_adb(["exec-out", "uiautomator", "dump", "/dev/tty"], callback=on_xml)

        def tap_selected(event=None):
            sel = lb.curselection()
            if not sel or sel[0] >= len(nodes):
                return
            cx, cy, label = nodes[sel[0]]
            self.tap_x.set(str(cx))
            self.tap_y.set(str(cy))
            self.run_adb(["shell", "input", "tap", str(cx), str(cy)])
            self.update_status(f"Tapped '{label[:25]}' at ({cx},{cy})")
            if not self.auto_refresh.get():
                self.root.after(650, self.capture_preview)

        lb.bind("<Double-Button-1>", tap_selected)
        ttk.Button(top, text="Re-Scan Screen", command=dump_ui).pack(side="right")
        ttk.Button(win, text="Tap Selected Element", command=tap_selected).pack(pady=(0, 8))
        dump_ui()


    def device_specs_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Device Hardware & System Specs")
        win.geometry("460x360")

        box = tk.Text(win, font=("DejaVu Sans Mono", 10), bg="#1e1e1e", fg="#f5f5f5", relief="flat", padx=12, pady=12)
        box.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        box.insert("1.0", "Querying device specifications...")

        def gather():
            cmd = ["adb"]
            dev = self.selected_device.get()
            if dev and dev != "No devices found":
                cmd.extend(["-s", dev])

            def sh(c):
                r = subprocess.run(cmd + ["shell"] + c, capture_output=True, text=True, timeout=5)
                return r.stdout.strip()

            model = sh(["getprop", "ro.product.model"]) or "Unknown"
            brand = sh(["getprop", "ro.product.manufacturer"]) or ""
            android_ver = sh(["getprop", "ro.build.version.release"]) or "?"
            sdk = sh(["getprop", "ro.build.version.sdk"]) or "?"
            abi = sh(["getprop", "ro.product.cpu.abi"]) or "?"
            serial = sh(["getprop", "ro.serialno"]) or dev
            res = sh(["wm", "size"]).replace("Physical size:", "").strip()
            dens = sh(["wm", "density"]).replace("Physical density:", "").strip()
            mem = next((l for l in sh(["cat", "/proc/meminfo"]).splitlines() if "MemTotal" in l), "MemTotal: ?")
            avail = next((l for l in sh(["cat", "/proc/meminfo"]).splitlines() if "MemAvailable" in l), "MemAvailable: ?")
            disk_lines = sh(["df", "-h", "/data"]).splitlines()
            disk = disk_lines[-1] if len(disk_lines) > 1 else "N/A"
            ip_out = sh(["ip", "-f", "inet", "addr", "show", "wlan0"])
            ip_m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", ip_out)
            wlan_ip = ip_m.group(1) if ip_m else "Disconnected"

            report = (
                f"Device:       {brand} {model}\n"
                f"Serial / ID:  {serial}\n"
                f"Android OS:   Android {android_ver} (API {sdk})\n"
                f"CPU Arch:     {abi}\n"
                f"Display:      {res} @ {dens} dpi\n"
                f"Wi-Fi IP:     {wlan_ip}\n"
                f"RAM Total:    {mem.split(':')[-1].strip()}\n"
                f"RAM Free:     {avail.split(':')[-1].strip()}\n"
                f"--------------------------------------------\n"
                f"Storage (/data):\n{disk}"
            )
            def show():
                box.delete("1.0", "end")
                box.insert("1.0", report)
            self.root.after(0, show)

        threading.Thread(target=gather, daemon=True).start()

        def copy_rep():
            self.root.clipboard_clear()
            self.root.clipboard_append(box.get("1.0", "end").strip())
            self.update_status("Device specs copied to clipboard.")

        ttk.Button(win, text="Copy Report to Clipboard", command=copy_rep).pack(pady=(0, 10))


    def display_override_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Screen Resolution & DPI Spoofer")
        win.geometry("360x260")
        win.resizable(False, False)

        res_in = tk.StringVar(value=f"{self.screen_w}x{self.screen_h}")
        dpi_in = tk.StringVar(value="420")

        ttk.Label(win, text="Resolution (e.g. 720x1600 or 1080x2400):").pack(anchor="w", padx=12, pady=(10, 2))
        r_row = ttk.Frame(win)
        r_row.pack(fill="x", padx=12)
        ttk.Entry(r_row, textvariable=res_in, width=16).pack(side="left")
        ttk.Button(r_row, text="720p", width=6, command=lambda: res_in.set("720x1600")).pack(side="left", padx=4)
        ttk.Button(r_row, text="1080p", width=6, command=lambda: res_in.set("1080x2400")).pack(side="left")
        ttk.Button(r_row, text="Apply", width=7, command=lambda: self.run_adb(["shell", "wm", "size", res_in.get().strip()], callback=lambda _: self.fetch_resolution())).pack(side="right")

        ttk.Label(win, text="Display Density / DPI (e.g. 320, 420, 480):").pack(anchor="w", padx=12, pady=(12, 2))
        d_row = ttk.Frame(win)
        d_row.pack(fill="x", padx=12)
        ttk.Entry(d_row, textvariable=dpi_in, width=16).pack(side="left")
        ttk.Button(d_row, text="320", width=5, command=lambda: dpi_in.set("320")).pack(side="left", padx=3)
        ttk.Button(d_row, text="420", width=5, command=lambda: dpi_in.set("420")).pack(side="left", padx=3)
        ttk.Button(d_row, text="Apply", width=7, command=lambda: self.run_adb(["shell", "wm", "density", dpi_in.get().strip()])).pack(side="right")

        ttk.Separator(win, orient="horizontal").pack(fill="x", padx=12, pady=14)
        def reset_all():
            self.run_adb(["shell", "wm size reset; wm density reset"], callback=lambda _: self.fetch_resolution())
            self.update_status("Reset resolution & DPI to physical defaults.")

        ttk.Button(win, text="Reset Both to Physical Default", command=reset_all).pack(pady=4)


    def toggle_touch_rec(self):
        if self.rec_touch_var.get():
            self.touch_seq = []
            self.last_touch_time = 0.0
            self.save_config()
            self.update_status("Recording touch gestures on preview...")
        else:
            self.update_status(f"Saved {len(self.touch_seq)} touch step(s).")

    def replay_touch_macro(self):
        if not self.touch_seq:
            self.update_status("No touch macro recorded yet (check Rec Touch first).")
            return
        steps = list(self.touch_seq)
        self.update_status(f"Replaying {len(steps)} touch step(s)...")
        def worker():
            cmd = ["adb"] + (["-s", self.selected_device.get()] if self.selected_device.get() not in ("", "No devices found") else [])
            for idx, st in enumerate(steps):
                if idx > 0:
                    time.sleep(st.get("delay", 0.6))
                if st["type"] == "tap":
                    subprocess.run(cmd + ["shell", "input", "tap", str(st["x"]), str(st["y"])], capture_output=True)
                else:
                    subprocess.run(cmd + ["shell", "input", "swipe", str(st["x1"]), str(st["y1"]), str(st["x2"]), str(st["y2"]), "250"], capture_output=True)
            self.update_status("Touch macro replay finished.")
            if not self.auto_refresh.get() and not self.live_stream.get():
                self.root.after(500, self.capture_preview)
        threading.Thread(target=worker, daemon=True).start()

    def setup_ui(self):
        if HAS_DND and hasattr(self.root, "drop_target_register"):
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self.on_apk_drop)

        top_bar = ttk.Frame(self.root)
        top_bar.pack(fill="x", padx=8, pady=(6, 2))
        self.device_combo = ttk.Combobox(top_bar, textvariable=self.selected_device, state="readonly", width=20)
        self.device_combo.pack(side="left", padx=(0, 4))
        ttk.Button(top_bar, text="Refresh", width=8, command=self.refresh_devices).pack(side="left", padx=2)
        ttk.Checkbutton(top_bar, text="All", variable=self.broadcast_all).pack(side="left", padx=2)
        ttk.Separator(top_bar, orient="vertical").pack(side="left", fill="y", padx=6)
        self.ip_combo = ttk.Combobox(top_bar, textvariable=self.ip_var, values=self.ip_history, width=18)
        self.ip_combo.pack(side="left", padx=2)
        ttk.Button(top_bar, text="Connect", width=8, command=self.connect_wifi).pack(side="left", padx=2)
        ttk.Button(top_bar, text="Auto Wi-Fi", width=10, command=self.auto_wifi_setup).pack(side="left", padx=2)
        ttk.Button(top_bar, text="Pair", width=6, command=self.pair_wifi_dialog).pack(side="left", padx=2)
        ttk.Button(top_bar, text="📡 Scan", width=6, command=self.discover_mdns_devices).pack(side="left", padx=2)
        ttk.Button(top_bar, text="Specs", width=7, command=self.device_specs_dialog).pack(side="left", padx=2)
        ttk.Button(top_bar, text="Theme", width=7, command=self.toggle_theme).pack(side="right", padx=(4, 0))
        ttk.Checkbutton(top_bar, text="Awake", variable=self.stay_awake, command=self.toggle_stay_awake).pack(side="right", padx=(6, 0))
        ttk.Label(top_bar, textvariable=self.telemetry_var, font=("DejaVu Sans Mono", 9)).pack(side="right", padx=6)

        self.main_pane = ttk.PanedWindow(self.root, orient="horizontal")
        self.main_pane.pack(fill="both", expand=True, padx=8, pady=4)
        left_col = ttk.Frame(self.main_pane, width=self.sash_pos)
        self.right_col = ttk.LabelFrame(self.main_pane, text="Live Screen (Click: Tap | Drag: Swipe)")
        self.main_pane.add(left_col, weight=1)
        self.main_pane.add(self.right_col, weight=1)
        self.root.after(150, lambda: self.main_pane.sashpos(0, self.sash_pos))
        p_ctrl = ttk.Frame(self.right_col)
        p_ctrl.pack(fill="x", padx=6, pady=4)
        ttk.Button(p_ctrl, text="Refresh", command=self.capture_preview).pack(side="left", padx=(0, 4))
        ttk.Button(p_ctrl, text="🔍 Inspect", command=self.ui_inspector_dialog).pack(side="left")
        ttk.Checkbutton(p_ctrl, text="Auto (1.2s)", variable=self.auto_refresh, command=self.capture_preview).pack(side="right")
        ttk.Checkbutton(p_ctrl, text="Stream (15fps)", variable=self.live_stream, command=self.toggle_live_stream).pack(side="right", padx=4)
        ttk.Checkbutton(p_ctrl, text="Draw", variable=self.draw_mode, command=lambda: self.crop_mode.set(False) if self.draw_mode.get() else None).pack(side="right", padx=3)
        ttk.Checkbutton(p_ctrl, text="Crop", variable=self.crop_mode, command=lambda: self.draw_mode.set(False) if self.crop_mode.get() else None).pack(side="right", padx=3)
        ttk.Button(p_ctrl, text="Clear Ink", width=9, command=lambda: self.screen_canvas.delete("ink")).pack(side="left", padx=4)
        self.screen_canvas = tk.Canvas(self.right_col, bg="#141414", highlightthickness=0, cursor="crosshair")
        self.screen_canvas.pack(expand=True, fill="both", padx=6, pady=6)
        self.canvas_text_id = self.screen_canvas.create_text(
            180, 260, text="Click 'Refresh'\nto stream phone display",
            fill="#888888", font=("DejaVu Sans", 10), justify="center"
        )
        self.screen_canvas.bind("<ButtonPress-1>", self.on_preview_press)
        self.screen_canvas.bind("<B1-Motion>", self.on_preview_drag)
        self.screen_canvas.bind("<ButtonRelease-1>", self.on_preview_release)

        notebook = ttk.Notebook(left_col)
        notebook.pack(fill="both", expand=True)
        tab_remote, tab_apps, tab_logs, tab_help = ttk.Frame(notebook), ttk.Frame(notebook), ttk.Frame(notebook), ttk.Frame(notebook)
        notebook.add(tab_remote, text="  Remote  ")
        notebook.add(tab_apps, text="  Apps & Files  ")
        notebook.add(tab_logs, text="  Logcat  ")
        notebook.add(tab_help, text="  Manual  ")
        pad = {"padx": 6, "pady": 4}

        hw_frame = ttk.LabelFrame(tab_remote, text="Hardware & Display")
        hw_frame.pack(fill="x", **pad)
        btn_grid = ttk.Frame(hw_frame)
        btn_grid.pack(fill="x", padx=6, pady=4)
        for c in range(6):
            btn_grid.columnconfigure(c, weight=1, uniform="hw")
        for idx, (lbl, cmd) in enumerate([("⏻ Power", lambda: self.send_keyevent(26)), ("Vol -", lambda: self.send_keyevent(25)), ("Vol +", lambda: self.send_keyevent(24)), ("Mute", lambda: self.send_keyevent(164)), ("Rotate", self.toggle_rotation_lock), ("🔓 Unlock", self.unlock_phone)]):
            ttk.Button(btn_grid, text=lbl, command=cmd).grid(row=0, column=idx, sticky="ew", padx=2)
        b_row = ttk.Frame(hw_frame)
        b_row.pack(fill="x", padx=8, pady=(2, 4))
        ttk.Label(b_row, text="Brightness:").pack(side="left")
        scale = ttk.Scale(b_row, from_=5, to=255, variable=self.brightness_var)
        scale.pack(side="left", fill="x", expand=True, padx=8)
        scale.bind("<ButtonRelease-1>", lambda e: self.set_brightness())

        sm_grid = ttk.Frame(hw_frame)
        sm_grid.pack(fill="x", padx=6, pady=(0, 6))
        for c in range(6):
            sm_grid.columnconfigure(c, weight=1, uniform="sm")
        for idx, (lbl, cmd) in enumerate([("Notifs", lambda: self.run_adb(["shell", "cmd", "statusbar", "expand-notifications"])), ("Settings", lambda: self.run_adb(["shell", "cmd", "statusbar", "expand-settings"])), ("Collapse", lambda: self.run_adb(["shell", "cmd", "statusbar", "collapse"])), ("Prev", lambda: self.send_keyevent(88)), ("Play/II", lambda: self.send_keyevent(85)), ("Next", lambda: self.send_keyevent(87))]):
            ttk.Button(sm_grid, text=lbl, command=cmd).grid(row=0, column=idx, sticky="ew", padx=1)

        touch_frame = ttk.LabelFrame(tab_remote, text="Touch & Swipe Gestures")
        touch_frame.pack(fill="x", **pad)
        sw_grid = ttk.Frame(touch_frame)
        sw_grid.pack(fill="x", padx=6, pady=4)
        for c in range(4):
            sw_grid.columnconfigure(c, weight=1, uniform="sw")
        for idx, (lbl, d) in enumerate([("Scroll Up", "scroll_up"), ("Scroll Down", "scroll_down"), ("Swipe Left", "swipe_left"), ("Swipe Right", "swipe_right")]):
            ttk.Button(sw_grid, text=lbl, command=lambda dir=d: self.send_swipe(dir)).grid(row=0, column=idx, sticky="ew", padx=2)
        tap_row = ttk.Frame(touch_frame)
        tap_row.pack(fill="x", padx=8, pady=(2, 6))
        ttk.Label(tap_row, text="X:").pack(side="left")
        ttk.Entry(tap_row, textvariable=self.tap_x, width=6).pack(side="left", padx=(2, 6))
        ttk.Label(tap_row, text="Y:").pack(side="left")
        ttk.Entry(tap_row, textvariable=self.tap_y, width=6).pack(side="left", padx=(2, 6))
        ttk.Button(tap_row, text="Tap X,Y", width=8, command=self.send_tap).pack(side="left", padx=4)
        ttk.Button(tap_row, text="DPI/Res", width=8, command=self.display_override_dialog).pack(side="right", padx=(2, 0))
        ttk.Button(tap_row, text="Get Size", width=8, command=self.fetch_resolution).pack(side="right", padx=2)
        ttk.Label(tap_row, textvariable=self.res_var, font=("DejaVu Sans Mono", 8)).pack(side="right", padx=6)

        rec_row = ttk.Frame(touch_frame)
        rec_row.pack(fill="x", padx=8, pady=(0, 6))
        ttk.Checkbutton(rec_row, text="Rec Touch", variable=self.rec_touch_var, command=self.toggle_touch_rec).pack(side="left")
        ttk.Button(rec_row, text="Play Touch Macro", command=self.replay_touch_macro).pack(side="right")

        nav_frame = ttk.LabelFrame(tab_remote, text="Navigation (PC Arrows / Enter / Esc Supported)")
        nav_frame.pack(fill="x", **pad)
        dpad = ttk.Frame(nav_frame)
        dpad.pack(pady=4)
        for c in range(3):
            dpad.columnconfigure(c, weight=1, uniform="dp")
        ttk.Button(dpad, text="▲", width=7, command=lambda: self.send_keyevent(19)).grid(row=0, column=1, padx=2, pady=2)
        ttk.Button(dpad, text="◀", width=7, command=lambda: self.send_keyevent(21)).grid(row=1, column=0, padx=2, pady=2)
        ttk.Button(dpad, text="OK", width=7, command=lambda: self.send_keyevent(23)).grid(row=1, column=1, padx=2, pady=2)
        ttk.Button(dpad, text="▶", width=7, command=lambda: self.send_keyevent(22)).grid(row=1, column=2, padx=2, pady=2)
        ttk.Button(dpad, text="▼", width=7, command=lambda: self.send_keyevent(20)).grid(row=2, column=1, padx=2, pady=2)
        sys_nav = ttk.Frame(nav_frame)
        sys_nav.pack(fill="x", padx=6, pady=(2, 6))
        for c in range(3):
            sys_nav.columnconfigure(c, weight=1, uniform="sn")
        ttk.Button(sys_nav, text="Back", command=lambda: self.send_keyevent(4)).grid(row=0, column=0, sticky="ew", padx=2)
        ttk.Button(sys_nav, text="Home", command=lambda: self.send_keyevent(3)).grid(row=0, column=1, sticky="ew", padx=2)
        ttk.Button(sys_nav, text="Recents", command=lambda: self.send_keyevent(187)).grid(row=0, column=2, sticky="ew", padx=2)

        text_frame = ttk.LabelFrame(tab_remote, text="Text Input & Clipboard")
        text_frame.pack(fill="x", **pad)
        t_row = ttk.Frame(text_frame)
        t_row.pack(fill="x", padx=6, pady=4)
        entry = ttk.Entry(t_row, textvariable=self.text_var)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        entry.bind("<Return>", lambda e: self.send_text())
        ttk.Button(t_row, text="Send", width=7, command=self.send_text).pack(side="left", padx=2)
        ttk.Button(t_row, text="Paste Clip", width=10, command=self.paste_pc_clipboard).pack(side="left", padx=2)
        s_row = ttk.Frame(text_frame)
        s_row.pack(fill="x", padx=6, pady=(0, 6))
        for c in range(3):
            s_row.columnconfigure(c, weight=1, uniform="kb")
        ttk.Button(s_row, text="Enter", command=lambda: self.send_keyevent(66)).grid(row=0, column=0, sticky="ew", padx=2)
        ttk.Button(s_row, text="Backspace", command=lambda: self.send_keyevent(67)).grid(row=0, column=1, sticky="ew", padx=2)
        ttk.Button(s_row, text="Ctrl + S", command=self.send_ctrl_s).grid(row=0, column=2, sticky="ew", padx=2)

        tool_frame = ttk.LabelFrame(tab_apps, text="Media & File Transfer")
        tool_frame.pack(fill="x", **pad)
        t_grid = ttk.Frame(tool_frame)
        t_grid.pack(fill="x", padx=6, pady=4)
        for c in range(4):
            t_grid.columnconfigure(c, weight=1, uniform="tl")
        ttk.Button(t_grid, text="🖥 Mirror", command=self.launch_scrcpy).grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="📸 Save PNG", command=self.pull_screenshot).grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, textvariable=self.rec_btn_text, command=self.toggle_screenrecord).grid(row=0, column=2, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="Ports", command=self.port_forward_dialog).grid(row=0, column=3, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="Send File", command=self.push_file_dialog).grid(row=1, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="Pull File", command=self.pull_file_dialog).grid(row=1, column=1, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="Proxy", command=self.proxy_manager_dialog).grid(row=1, column=2, sticky="ew", padx=2, pady=2)
        ttk.Button(t_grid, text="Reboot", command=lambda: self.run_adb(["reboot"])).grid(row=1, column=3, sticky="ew", padx=2, pady=2)

        app_frame = ttk.LabelFrame(tab_apps, text="Package & APK Manager (Drop .apk Anywhere)")
        app_frame.pack(fill="x", **pad)
        a_row1 = ttk.Frame(app_frame)
        a_row1.pack(fill="x", padx=6, pady=4)
        self.pkg_combo = ttk.Combobox(a_row1, textvariable=self.selected_pkg)
        self.pkg_combo.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.pkg_combo.bind("<KeyRelease>", self.filter_packages)
        ttk.Checkbutton(a_row1, text="+Sys", variable=self.include_system).pack(side="left", padx=2)
        ttk.Button(a_row1, text="Load", width=7, command=self.load_packages).pack(side="right")
        a_row2 = ttk.Frame(app_frame)
        a_row2.pack(fill="x", padx=6, pady=(0, 6))
        for c in range(6):
            a_row2.columnconfigure(c, weight=1, uniform="ap")
        for idx, (lbl, cmd) in enumerate([("Launch", self.launch_app), ("Stop", self.stop_app), ("Info", self.inspect_app_info), ("Pull", self.pull_apk), ("Remove", self.uninstall_app), ("Install", self.install_apk_dialog)]):
            ttk.Button(a_row2, text=lbl, command=cmd).grid(row=0, column=idx, sticky="ew", padx=1)

        macro_frame = ttk.LabelFrame(tab_apps, text="Quick Macros & Interactive ADB Shell")
        macro_frame.pack(fill="both", expand=True, **pad)
        m_grid = ttk.Frame(macro_frame)
        m_grid.pack(fill="x", padx=6, pady=4)
        for c in range(3):
            m_grid.columnconfigure(c, weight=1, uniform="mc")
        macros = [
            ("Dev Options", lambda: self.run_custom_shell("am start -a android.settings.APPLICATION_DEVELOPMENT_SETTINGS")),
            ("Toggle Wi-Fi", self.toggle_phone_wifi),
            ("Clear App Data", self.clear_selected_app_data),
            ("Battery Info", lambda: self.run_custom_shell("dumpsys battery")),
            ("Wi-Fi IP", lambda: self.run_custom_shell("ip -f inet addr show wlan0")),
            ("Restart UI", lambda: self.run_custom_shell("pkill -f com.android.systemui")),
        ]
        for idx, (lbl, cmd) in enumerate(macros):
            ttk.Button(m_grid, text=lbl, command=cmd).grid(row=idx // 3, column=idx % 3, sticky="ew", padx=2, pady=2)
        self.user_macro_row = ttk.Frame(macro_frame)
        self.user_macro_row.pack(fill="x", padx=6, pady=(0, 2))
        self.render_custom_macros()
        sh_row = ttk.Frame(macro_frame)
        sh_row.pack(fill="x", padx=6, pady=4)
        ttk.Button(sh_row, text="+ Macro", width=8, command=self.add_custom_macro_dialog).pack(side="left", padx=(0, 4))
        ttk.Label(sh_row, text="$").pack(side="left", padx=2)
        sh_entry = ttk.Entry(sh_row, textvariable=self.shell_cmd_var)
        sh_entry.pack(side="left", fill="x", expand=True, padx=4)
        sh_entry.bind("<Return>", lambda e: self.run_custom_shell())
        ttk.Button(sh_row, text="Run", width=6, command=self.run_custom_shell).pack(side="right")
        sh_tools = ttk.Frame(macro_frame)
        sh_tools.pack(fill="x", padx=6, pady=(0, 2))
        ttk.Label(sh_tools, text="Output:", font=("TkDefaultFont", 8)).pack(side="left")
        ttk.Button(sh_tools, text="Reset Macros", width=11, command=self.clear_custom_macros).pack(side="right", padx=2)
        ttk.Button(sh_tools, text="Clear", width=6, command=lambda: self.shell_out.delete("1.0", "end")).pack(side="right", padx=2)
        ttk.Button(sh_tools, text="Copy", width=6, command=self.copy_shell_output).pack(side="right", padx=2)
        self.shell_out = tk.Text(macro_frame, height=6, font=("DejaVu Sans Mono", 9), bg="#141414", fg="#66d9ef", relief="flat", padx=6, pady=6)
        self.shell_out.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        l_ctrl = ttk.Frame(tab_logs)
        l_ctrl.pack(fill="x", padx=6, pady=6)
        ttk.Button(l_ctrl, text="Start", width=7, command=self.start_logcat).pack(side="left", padx=2)
        ttk.Button(l_ctrl, text="Stop", width=7, command=self.stop_logcat).pack(side="left", padx=2)
        ttk.Button(l_ctrl, text="Clear", width=7, command=lambda: self.log_text.delete("1.0", "end")).pack(side="left", padx=2)
        ttk.Label(l_ctrl, text="Filter:").pack(side="left", padx=(8, 4))
        ttk.Entry(l_ctrl, textvariable=self.log_filter).pack(side="left", fill="x", expand=True)
        self.log_text = tk.Text(tab_logs, wrap="none", font=("DejaVu Sans Mono", 9), bg="#141414", fg="#00ff66", relief="flat", padx=6, pady=6)
        self.log_text.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        m_top = ttk.Frame(tab_help)
        m_top.pack(fill="x", padx=6, pady=6)
        ttk.Label(m_top, text="Find:").pack(side="left", padx=(0, 4))
        self.manual_search_var = tk.StringVar()
        m_entry = ttk.Entry(m_top, textvariable=self.manual_search_var)
        m_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        m_entry.bind("<Return>", lambda e: self.search_manual())
        ttk.Button(m_top, text="Pop-out", width=8, command=self.popout_manual).pack(side="right", padx=(4, 0))
        ttk.Button(m_top, text="Go", width=5, command=self.search_manual).pack(side="right")
        m_body = ttk.Frame(tab_help)
        m_body.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        m_scroll = ttk.Scrollbar(m_body)
        m_scroll.pack(side="right", fill="y")
        self.manual_text = tk.Text(m_body, wrap="word", yscrollcommand=m_scroll.set, font=("DejaVu Sans Mono", 10), bg="#1e1e1e", fg="#f5f5f5", insertbackground="#ffffff", selectbackground="#264f78", relief="flat", borderwidth=0, padx=10, pady=10)
        self.manual_text.pack(side="left", fill="both", expand=True)
        m_scroll.config(command=self.manual_text.yview)
        base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        manual_path = os.path.join(base_dir, "USER_MANUAL.md")
        content = "USER_MANUAL.md not found."
        if os.path.exists(manual_path):
            with open(manual_path, encoding="utf-8") as mf:
                content = mf.read()
        self.manual_text.insert("1.0", content)
        self.manual_text.config(bg="#1e1e1e", fg="#f5f5f5", state="disabled")

        bot_bar = ttk.Frame(self.root)
        bot_bar.pack(side="bottom", fill="x", padx=8, pady=(2, 6))
        self.status_label = ttk.Label(bot_bar, text="Ready", relief="sunken", anchor="w", padding=(6, 2))
        self.status_label.pack(side="left", fill="x", expand=True)
        ttk.Button(bot_bar, text="Restart ADB", width=11, command=lambda: self.run_adb(["kill-server"], use_device=False, callback=lambda _: self.refresh_devices())).pack(side="right", padx=(6, 0))
        if hasattr(self, "screen_lbl") and not hasattr(self, "screen_canvas"):
            parent = self.screen_lbl.master
            self.screen_lbl.destroy()
            self.screen_canvas = tk.Canvas(parent, bg="#141414", highlightthickness=0, cursor="crosshair")
            self.screen_canvas.pack(expand=True, fill="both", padx=6, pady=6)
            self.canvas_text_id = self.screen_canvas.create_text(
                180, 260, text="Click 'Refresh'\nto stream phone display",
                fill="#888888", font=("DejaVu Sans", 10), justify="center"
            )
            self.screen_canvas.bind("<ButtonPress-1>", self.on_preview_press)
            self.screen_canvas.bind("<B1-Motion>", self.on_preview_drag)
            self.screen_canvas.bind("<ButtonRelease-1>", self.on_preview_release)
        self.attach_tooltips()


    def attach_tooltips(self):
        hints = {
            "All": "Broadcast taps, swipes, text inputs, shell commands, and APK installs to ALL connected devices simultaneously.",
            "Refresh": "Scan for connected USB and Wi-Fi ADB devices.",
            "Connect": "Connect wirelessly to the selected IP:Port (defaults to :5555).",
            "Auto Wi-Fi": "Detect USB phone IP, enable TCP/IP 5555, and connect over Wi-Fi.",
            "📡 Scan": "Auto-discover Android 11+ Wireless Debugging devices via mDNS (adb mdns services).",
            "Pair": "Pair an Android 11+ device using a 6-digit Wireless Debugging code.",
            "Specs": "View device model, Android API, CPU, RAM, storage, and Wi-Fi IP.",
            "Awake": "Keep the phone display awake while connected (svc power stayon).",
            "Theme": "Cycle UI theme: Dark -> Light -> Default system theme.",
            "Refresh Screen": "Capture a fresh screenshot from the phone into the preview pane.",
            "🔍 Inspect": "Dump screen UI hierarchy and double-click any element to tap it.",
            "Auto (1.2s)": "Automatically refresh the screen preview every 1.2 seconds.",
            "Crop": "Drag a rectangular box on the live preview to save a cropped PNG screenshot of that region.",
            "Draw": "Toggle freehand drawing mode on the live screen preview (sends continuous touch stroke to phone).",
            "Clear Ink": "Erase local cyan drawing lines from the preview canvas.",
            "Stream (15fps)": "Stream live H.264 video via ffmpeg for smooth ~15 FPS preview.",
            "⏻ Power": "Wake or lock the phone screen (KEYCODE_POWER).",
            "Vol -": "Decrease media/ring volume.",
            "Vol +": "Increase media/ring volume.",
            "Mute": "Mute or unmute device audio.",
            "Rotate": "Toggle Auto-Rotate lock on or off (accelerometer_rotation).",
            "🔓 Unlock": "Unlock phone via PIN/Password or clickable 3x3 Pattern Grid.",
            "Notifs": "Pull down the Android notification shade.",
            "Settings": "Expand the Android Quick Settings panel.",
            "Collapse": "Collapse the notification shade / Quick Settings.",
            "Prev": "Skip to previous media track.",
            "Play/II": "Play or pause active media playback.",
            "Next": "Skip to next media track.",
            "Scroll Up": "Swipe downward on screen to scroll content up.",
            "Scroll Down": "Swipe upward on screen to scroll content down.",
            "Swipe Left": "Swipe right-to-left across the screen.",
            "Swipe Right": "Swipe left-to-right across the screen.",
            "Tap X,Y": "Send a tap at the exact X and Y pixel coordinates.",
            "Get Size": "Query and update the phone physical screen resolution.",
            "DPI/Res": "Temporarily override screen resolution or DPI density for testing.",
            "Rec Touch": "Record taps and swipes on the live preview to replay later.",
            "Play Touch Macro": "Replay your recorded sequence of preview taps and swipes.",
            "▲": "D-Pad Up (also bound to PC Up Arrow key).",
            "▼": "D-Pad Down (also bound to PC Down Arrow key).",
            "◀": "D-Pad Left (also bound to PC Left Arrow key).",
            "▶": "D-Pad Right (also bound to PC Right Arrow key).",
            "OK": "Select / Center D-Pad click (also bound to PC Enter key).",
            "Back": "Navigate back (also bound to PC Escape key).",
            "Home": "Return to the Android Home screen.",
            "Recents": "Open the Recent Apps switcher.",
            "Send": "Type text into the focused phone input field (escapes symbols).",
            "Paste Clip": "Send the first line of your PC clipboard directly to the phone.",
            "Enter": "Send Android Enter keycode (66).",
            "Backspace": "Delete character on phone (also bound to PC Backspace).",
            "Ctrl + S": "Send Ctrl+S shortcut combination (Android 13+).",
            "🖥 Mirror": "Launch external scrcpy window for 60fps hardware mirroring.",
            "📸 Save PNG": "Save a full-resolution screenshot to ./phone_screen.png.",
            "Record MP4": "Record phone screen video and pull MP4 to PC when stopped.",
            "Stop & Pull": "Stop recording and download the MP4 video to PC.",
            "Ports": "Configure adb reverse (Phone->PC) or adb forward (PC->Phone) ports.",
            "Send File": "Push a local PC file to /sdcard/Download/ on the phone.",
            "Pull File": "Browse and download files from /sdcard/Download or Camera.",
            "Proxy": "Set or clear global Wi-Fi HTTP proxy on the phone (e.g. for Burp).",
            "Reboot": "Restart the connected Android device.",
            "+Sys": "Include built-in system packages when loading the app list.",
            "Load": "Fetch installed app packages from the device.",
            "Launch": "Start the selected app package on the phone.",
            "Stop": "Force-stop the selected app package.",
            "Info": "Inspect version info, path, and granted permissions of selected app.",
            "Pull": "Download a backup copy of the selected app APK to PC.",
            "Remove": "Uninstall the selected app package from the phone.",
            "Install": "Browse and install an .apk file (or drag-and-drop .apk anywhere).",
            "Dev Options": "Open Android Developer Options screen on the phone.",
            "Toggle Wi-Fi": "Turn phone Wi-Fi radio on or off.",
            "Clear App Data": "Wipe app data and cache (pm clear) for the selected package.",
            "Battery Info": "Print detailed battery health and voltage diagnostics.",
            "Wi-Fi IP": "Show wlan0 network interface IPv4 details.",
            "Restart UI": "Restart com.android.systemui on the phone.",
            "+ Macro": "Create and save a custom adb shell shortcut button.",
            "Run": "Execute the custom adb shell command in the output box.",
            "Copy": "Copy shell output text to your PC clipboard.",
            "Clear": "Clear the terminal or logcat text output.",
            "Reset Macros": "Delete all saved custom macro buttons.",
            "Start": "Start streaming real-time Android logcat output.",
            "Stop": "Stop the active logcat stream.",
            "Go": "Highlight and jump to matching text in the User Manual.",
            "Pop-out": "Open the User Manual in a large standalone reader window.",
            "Restart ADB": "Kill and restart the local ADB server (adb kill-server)."
        }
        def walk(widget):
            for child in widget.winfo_children():
                try:
                    label = str(child.cget("text")).strip()
                    if label in hints:
                        ToolTip(child, hints[label])
                except Exception:
                    pass
                walk(child)
        walk(self.root)

if __name__ == "__main__":
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    app = ADBPhoneRemote(root)
    root.mainloop()
