import json
import os
import re
import subprocess


class ADBCore:
    """Stateless & config-aware helper layer for Android Debug Bridge commands."""

    DEFAULT_CFG = {
        "history": ["192.168.1.100:5555"],
        "macros": [],
        "pin": "",
        "touch_seq": [],
        "theme": "dark",
        "sash_pos": 575,
    }

    def __init__(self, cfg_file=None):
        self.cfg_file = cfg_file or os.path.expanduser("~/.adb_remote_cfg.json")

    def load_config(self):
        cfg = dict(self.DEFAULT_CFG)
        cfg["history"] = list(self.DEFAULT_CFG["history"])
        cfg["macros"] = []
        cfg["touch_seq"] = []
        if os.path.exists(self.cfg_file):
            try:
                with open(self.cfg_file, encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("history"):
                    cfg["history"] = list(data["history"])
                elif data.get("ip"):
                    cfg["history"] = [data["ip"]]
                cfg["macros"] = list(data.get("macros", []))
                cfg["pin"] = data.get("pin", "")
                cfg["touch_seq"] = list(data.get("touch_seq", []))
                cfg["theme"] = data.get("theme", "dark")
                cfg["sash_pos"] = int(data.get("sash_pos", 575))
            except Exception:
                pass
        return cfg

    def save_config(self, data):
        try:
            with open(self.cfg_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    @staticmethod
    def build_cmd(args, device=None):
        cmd = ["adb"]
        if device and device != "No devices found":
            cmd.extend(["-s", device])
        cmd.extend(args)
        return cmd

    @staticmethod
    def escape_shell_text(raw_text):
        if not raw_text:
            return ""
        special = "\\\"'`$&|;<>(){}[]!*?~"
        return "".join(("\\" + c if c in special else c) for c in raw_text).replace(" ", "%s")

    @staticmethod
    def parse_devices(adb_devices_output):
        lines = adb_devices_output.strip().splitlines()[1:]
        return [l.split()[0] for l in lines if l.strip() and "device" in l]

    @staticmethod
    def parse_wifi_ip(ip_route_output):
        match = re.search(r"src\s+(\d+\.\d+\.\d+\.\d+)", ip_route_output)
        return f"{match.group(1)}:5555" if match else None

    @staticmethod
    def parse_battery_telemetry(dumpsys_output):
        lvl = re.search(r"level:\s*(\d+)", dumpsys_output)
        temp = re.search(r"temperature:\s*(\d+)", dumpsys_output)
        chg = " [Chg]" if any(
            k in dumpsys_output
            for k in ("AC powered: true", "USB powered: true", "Wireless powered: true", "AC: true", "USB: true")
        ) else ""
        if not lvl:
            return None
        t_str = f"{int(temp.group(1)) / 10:.1f}°C" if temp else "--°C"
        return f"Bat: {lvl.group(1)}%{chg} | {t_str}"

    @staticmethod
    def parse_mdns_services(mdns_output):
        found = []
        for line in mdns_output.splitlines():
            # Format: <instance>	_adb-tls-connect._tcp.	<ip>:<port>
            if "_adb-tls-connect._tcp" in line:
                m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", line)
                if m and m.group(1) not in found:
                    found.append(m.group(1))
        return found

    @staticmethod
    def exec_sync(args, device=None, timeout=8):
        cmd = ADBCore.build_cmd(args, device=device)
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.returncode, (res.stdout.strip() or res.stderr.strip())
