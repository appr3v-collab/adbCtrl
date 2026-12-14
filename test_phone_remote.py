import os
import tkinter as tk
import unittest
from unittest.mock import MagicMock, patch
from phone_remote import ADBPhoneRemote, HAS_DND, TkinterDnD

class TestADBPhoneRemote(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
        cls.root.withdraw()  # Keep window hidden during automated tests

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        with patch.object(ADBPhoneRemote, "refresh_devices"), \
             patch.object(ADBPhoneRemote, "poll_telemetry"):
            self.app = ADBPhoneRemote(self.root)
            self.app.selected_device.set("emulator-5554")

    def test_shell_text_escaping(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.send_raw_string("pass&word $123 (test)")
            mock_adb.assert_called_once()
            args = mock_adb.call_args[0][0]
            self.assertEqual(args[:3], ["shell", "input", "text"])
            self.assertIn(r"\&", args[3])
            self.assertIn(r"\$", args[3])
            self.assertIn("%s", args[3])

    def test_swipe_proportional_math(self):
        self.app.screen_w = 1000
        self.app.screen_h = 2000
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.send_swipe("scroll_down")
            args = mock_adb.call_args[0][0]
            # Center X=500, Y goes from 1500 -> 500
            self.assertEqual(args, ["shell", "input", "swipe", "500", "1500", "500", "500", "250"])

    def test_tap_coordinate_validation(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.tap_x.set("320")
            self.app.tap_y.set("640")
            self.app.send_tap()
            mock_adb.assert_called_with(["shell", "input", "tap", "320", "640"])

            mock_adb.reset_mock()
            self.app.tap_x.set("invalid")
            self.app.send_tap()
            mock_adb.assert_not_called()

    def test_package_filtering(self):
        self.app.all_packages = [
            "com.android.chrome",
            "com.whatsapp",
            "org.mozilla.firefox",
        ]
        self.app.selected_pkg.set("fire")
        self.app.filter_packages()
        self.assertEqual(list(self.app.pkg_combo["values"]), ["org.mozilla.firefox"])

    def test_preview_click_vs_drag(self):
        self.app.preview_photo = MagicMock()
        self.app.screen_w, self.app.screen_h = 1080, 2400
        self.app.disp_w, self.app.disp_h = 270, 600  # 4x scale factor

        with patch.object(self.app, "run_adb") as mock_adb:
            # Short click -> Tap at (400, 800)
            self.app.on_preview_press(MagicMock(x=100, y=200))
            self.app.on_preview_release(MagicMock(x=102, y=202))
            mock_adb.assert_called_with(["shell", "input", "tap", "400", "800"])

            # Long drag -> Swipe from (400, 2000) to (400, 400)
            mock_adb.reset_mock()
            self.app.on_preview_press(MagicMock(x=100, y=500))
            self.app.on_preview_release(MagicMock(x=100, y=100))
            mock_adb.assert_called_with(["shell", "input", "swipe", "400", "2000", "400", "400", "250"])

    def test_manual_file_loaded(self):
        text = self.app.manual_text.get("1.0", "end")
        self.assertIn("ADB PHONE CONTROLLER", text)
        self.assertGreater(len(text), 1000)


    def test_battery_telemetry_parsing(self):
        sample_dumpsys = (
            "Current Battery Service state:\n"
            "  AC powered: false\n"
            "  USB powered: true\n"
            "  level: 84\n"
            "  temperature: 315\n"
        )
        # Capture the callback passed to run_adb inside poll_telemetry
        def fake_run_adb(args, use_device=True, callback=None):
            if callback:
                callback(sample_dumpsys)

        with patch.object(self.app, "run_adb", side_effect=fake_run_adb), \
             patch.object(self.app.root, "after"):
            self.app.poll_telemetry()
            self.assertEqual(self.app.telemetry_var.get(), "Bat: 84% [Chg] | 31.5°C")

    def test_uiautomator_xml_bounds_parsing(self):
        sample_xml = (
            "UI hierchary dumped to: /dev/tty\n"
            "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
            "<hierarchy rotation='0'>"
            "<node text='Wi-Fi' content-desc='' resource-id='android:id/title' "
            "clickable='true' bounds='[100,200][500,400]' />"
            "</hierarchy>"
        )
        def fake_run_adb(args, use_device=True, callback=None):
            if callback:
                callback(sample_xml)

        with patch.object(self.app, "run_adb", side_effect=fake_run_adb):
            self.app.ui_inspector_dialog()
            # Find the opened Toplevel inspector window and verify its Listbox item
            insp_win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            lb = insp_win.winfo_children()[1].winfo_children()[1]
            self.assertEqual(lb.size(), 1)
            self.assertIn("( 300, 300) | Wi-Fi", lb.get(0))
            insp_win.destroy()

    def test_touch_macro_replay(self):
        self.app.touch_seq = [
            {"type": "tap", "x": 120, "y": 340, "delay": 0.01},
            {"type": "swipe", "x1": 500, "y1": 1500, "x2": 500, "y2": 400, "delay": 0.01},
        ]
        self.app.auto_refresh.set(True)  # Skip post-replay screenshot capture

        with patch("phone_remote.subprocess.run") as mock_sub, \
             patch("phone_remote.threading.Thread") as mock_thr:
            # Execute thread target synchronously for deterministic testing
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.replay_touch_macro()

            self.assertEqual(mock_sub.call_count, 2)
            first_cmd = mock_sub.call_args_list[0][0][0]
            second_cmd = mock_sub.call_args_list[1][0][0]
            self.assertEqual(first_cmd[-4:], ["input", "tap", "120", "340"])
            self.assertEqual(second_cmd[-7:], ["input", "swipe", "500", "1500", "500", "400", "250"])


    def test_wifi_connect_and_history_cap(self):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            self.app.cfg_file = tf.name
        try:
            self.app.ip_history = []
            with patch("phone_remote.threading.Thread") as mock_thr:
                mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=lambda: None)
                for i in range(1, 8):
                    self.app.connect_wifi(f"192.168.1.{i}")
                self.assertEqual(len(self.app.ip_history), 5)
                self.assertEqual(self.app.ip_history[0], "192.168.1.7:5555")
        finally:
            if os.path.exists(self.app.cfg_file):
                os.remove(self.app.cfg_file)

    def test_auto_wifi_ip_extraction(self):
        sample_route = "192.168.1.0/24 dev wlan0 proto kernel scope link src 192.168.1.42\n"
        def fake_adb(args, use_device=True, callback=None):
            if callback:
                callback(sample_route)

        with patch.object(self.app, "run_adb", side_effect=fake_adb), \
             patch("phone_remote.subprocess.run") as mock_sub, \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after") as mock_after:
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.auto_wifi_setup()
            mock_sub.assert_called_once()
            self.assertEqual(mock_sub.call_args[0][0][-2:], ["tcpip", "5555"])
            self.assertTrue(any(c.args[0] == 1200 for c in mock_after.call_args_list))

    def test_brightness_and_rotation_toggle(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.set_brightness(128)
            cmd_str = mock_adb.call_args[0][0][1]
            self.assertIn("screen_brightness_mode 0", cmd_str)
            self.assertIn("screen_brightness 128", cmd_str)
            self.assertIn("cmd display set-brightness 0.502", cmd_str)

        def fake_rot_get(args, use_device=True, callback=None):
            if callback and "get" in args:
                callback("1")

        with patch.object(self.app, "run_adb", side_effect=fake_rot_get) as mock_adb:
            self.app.toggle_rotation_lock()
            self.assertEqual(mock_adb.call_count, 2)
            self.assertEqual(mock_adb.call_args_list[1][0][0], ["shell", "settings", "put", "system", "accelerometer_rotation", "0"])

    def test_clipboard_paste_and_key_navigation(self):
        with patch.object(self.app.root, "clipboard_get", return_value="hello world\nsecond line"), \
             patch.object(self.app, "send_raw_string") as mock_send:
            self.app.paste_pc_clipboard()
            mock_send.assert_called_once_with("hello world")

        with patch.object(self.app, "send_keyevent") as mock_key:
            # Should ignore keys when focused inside an Entry widget
            ent = tk.Entry(self.root)
            self.app.on_key_nav(MagicMock(widget=ent, keysym="Up"))
            mock_key.assert_not_called()

            # Should send keyevent when focused on main frame
            self.app.on_key_nav(MagicMock(widget=self.root, keysym="Escape"))
            mock_key.assert_called_once_with(4)

    def test_logcat_buffer_trim_and_manual_search(self):
        for i in range(410):
            self.app.append_log(f"Line {i}\n")
        line_count = int(self.app.log_text.index("end-1c").split(".")[0])
        self.assertLessEqual(line_count, 370)

        self.app.manual_search_var.set("Auto Wi-Fi")
        self.app.search_manual()
        ranges = self.app.manual_text.tag_ranges("highlight")
        self.assertGreater(len(ranges), 0)

    def test_app_info_and_load_packages(self):
        def fake_pm(args, use_device=True, callback=None):
            if callback:
                callback("package:com.beta\npackage:com.alpha\n")

        self.app.include_system.set(False)
        with patch.object(self.app, "run_adb", side_effect=fake_pm):
            self.app.load_packages()
            self.assertEqual(list(self.app.pkg_combo["values"]), ["com.alpha", "com.beta"])

        sample_dump = "versionName=2.4.1\ncodePath=/data/app/com.alpha\nandroid.permission.CAMERA: granted=true\n"
        def fake_dump(args, use_device=True, callback=None):
            if callback:
                callback(sample_dump)

        with patch.object(self.app, "run_adb", side_effect=fake_dump):
            self.app.inspect_app_info()
            out = self.app.shell_out.get("1.0", "end")
            self.assertIn("versionName=2.4.1", out)
            self.assertIn("PERM: CAMERA", out)

    def test_resolution_parsing_and_custom_shell(self):
        def fake_wm(args, use_device=True, callback=None):
            if callback:
                callback("Physical size: 1440x3200")

        with patch.object(self.app, "run_adb", side_effect=fake_wm):
            self.app.fetch_resolution()
            self.assertEqual((self.app.screen_w, self.app.screen_h), (1440, 3200))
            self.assertEqual(self.app.tap_x.get(), "720")
            self.assertEqual(self.app.tap_y.get(), "1600")


    def test_run_adb_command_assembly_and_errors(self):
        with patch("phone_remote.subprocess.run") as mock_run, \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            mock_run.return_value = MagicMock(stdout="ok\n", stderr="")
            cb = MagicMock()
            self.app.run_adb(["shell", "id"], callback=cb)
            self.assertEqual(mock_run.call_args[0][0], ["adb", "-s", "emulator-5554", "shell", "id"])
            cb.assert_called_once_with("ok")

            mock_run.side_effect = FileNotFoundError()
            self.app.run_adb(["devices"], use_device=False)
            self.assertIn("not found", self.app.status_label.cget("text"))

    def test_refresh_devices_parsing(self):
        sample_out = "List of devices attached\nemulator-5554\tdevice\n192.168.1.50:5555\tdevice\n"
        with patch("phone_remote.subprocess.run", return_value=MagicMock(stdout=sample_out)), \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()), \
             patch.object(self.app, "fetch_resolution"):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.refresh_devices()
            self.assertEqual(list(self.app.device_combo["values"]), ["emulator-5554", "192.168.1.50:5555"])

    def test_apk_drop_and_pull_apk(self):
        with patch.object(self.app, "install_apk_file") as mock_inst:
            self.app.on_apk_drop(MagicMock(data="/tmp/test_app.apk"))
            mock_inst.assert_called_once_with("/tmp/test_app.apk")

            mock_inst.reset_mock()
            self.app.on_apk_drop(MagicMock(data="/tmp/notes.txt"))
            mock_inst.assert_not_called()

        self.app.selected_pkg.set("com.example.demo")
        def fake_pm_path(args, use_device=True, callback=None):
            if callback and "path" in args:
                callback("package:/data/app/demo/base.apk\n")
        with patch.object(self.app, "run_adb", side_effect=fake_pm_path) as mock_adb:
            self.app.pull_apk()
            self.assertEqual(mock_adb.call_count, 2)
            self.assertEqual(mock_adb.call_args_list[1][0][0][0], "pull")

    def test_on_close_terminates_subprocesses(self):
        p1, p2 = MagicMock(), MagicMock()
        self.app.logcat_proc = p1
        self.app.stream_procs = [p2]
        with patch.object(self.app.root, "destroy") as mock_destroy:
            self.app.on_close()
            p1.terminate.assert_called_once()
            p2.terminate.assert_called_once()
            mock_destroy.assert_called_once()


    def test_theme_toggle(self):
        self.app.theme_mode = "dark"
        with patch.object(self.app, "save_config") as mock_save, \
             patch("phone_remote.sv_ttk.set_theme") as mock_set:
            self.app.toggle_theme()
            self.assertEqual(self.app.theme_mode, "light")
            mock_set.assert_called_with("light")

            self.app.toggle_theme()
            self.assertEqual(self.app.theme_mode, "default")

            self.app.toggle_theme()
            self.assertEqual(self.app.theme_mode, "dark")
            mock_set.assert_called_with("dark")
            self.assertEqual(mock_save.call_count, 3)


    def test_port_forward_and_reverse_dialog(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.port_forward_dialog()
            win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            # Initial refresh calls reverse --list
            self.assertEqual(mock_adb.call_args[0][0], ["reverse", "--list"])
            win.destroy()

    def test_http_proxy_manager_dialog(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.proxy_manager_dialog()
            win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            self.assertEqual(mock_adb.call_args[0][0], ["shell", "settings", "get", "global", "http_proxy"])
            win.destroy()

    def test_device_specs_dashboard(self):
        with patch("phone_remote.subprocess.run") as mock_sub, \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            mock_sub.return_value = MagicMock(stdout="Pixel 8\n")
            self.app.device_specs_dialog()
            win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            box = win.winfo_children()[0]
            self.assertIn("Pixel 8", box.get("1.0", "end"))
            win.destroy()

    def test_display_override_dialog_and_reset(self):
        with patch.object(self.app, "run_adb") as mock_adb:
            self.app.display_override_dialog()
            win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            reset_btn = [w for w in win.winfo_children() if isinstance(w, tk.ttk.Button)][-1]
            reset_btn.invoke()
            self.assertEqual(mock_adb.call_args[0][0], ["shell", "wm size reset; wm density reset"])
            win.destroy()

    def test_unlock_dialog_pin_and_pattern(self):
        with patch("phone_remote.subprocess.run") as mock_sub, \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch("phone_remote.time.sleep"), \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.unlock_phone()
            win = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
            # Click dots 1 -> 2 -> 3 in 3x3 grid and invoke Unlock Pattern
            grid_f = [w for w in win.winfo_children() if isinstance(w, tk.ttk.Frame)][1]
            btns = grid_f.winfo_children()
            btns[0].invoke()
            btns[1].invoke()
            btns[2].invoke()
            pat_bar = [w for w in win.winfo_children() if isinstance(w, tk.ttk.Frame)][-1]
            unlock_pat_btn = pat_bar.winfo_children()[1]
            unlock_pat_btn.invoke()
            # Verify wakeup (224) + unlock swipe + 2 pattern segment swipes ran
            self.assertGreaterEqual(mock_sub.call_count, 4)

    def test_custom_macros_render_and_clear(self):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            self.app.cfg_file = tf.name
        try:
            self.app.custom_macros = [{"name": "Airplane", "cmd": "cmd connectivity airplane-mode enable"}]
            self.app.render_custom_macros()
            self.assertEqual(len(self.app.user_macro_row.winfo_children()), 1)
            with patch("phone_remote.messagebox.askyesno", return_value=True):
                self.app.clear_custom_macros()
                self.assertEqual(len(self.app.custom_macros), 0)
        finally:
            if os.path.exists(self.app.cfg_file):
                os.remove(self.app.cfg_file)

    def test_app_launch_stop_and_uninstall(self):
        self.app.selected_pkg.set("com.example.test")
        with patch.object(self.app, "run_adb") as mock_adb, \
             patch("phone_remote.messagebox.askyesno", return_value=True):
            self.app.launch_app()
            self.assertIn("monkey", mock_adb.call_args[0][0])

            self.app.stop_app()
            self.assertEqual(mock_adb.call_args[0][0], ["shell", "am", "force-stop", "com.example.test"])

            self.app.uninstall_app()
            self.assertEqual(mock_adb.call_args[0][0], ["uninstall", "com.example.test"])

    def test_screenrecord_start_and_stop(self):
        fake_proc = MagicMock()
        with patch("phone_remote.subprocess.Popen", return_value=fake_proc), \
             patch("phone_remote.subprocess.run", return_value=MagicMock(returncode=0)), \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch("phone_remote.time.sleep"), \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            # Start recording
            self.app.toggle_screenrecord()
            self.assertEqual(self.app.rec_btn_text.get(), "Stop & Pull")
            # Stop & pull recording
            self.app.toggle_screenrecord()
            fake_proc.terminate.assert_called_once()
            self.assertEqual(self.app.rec_btn_text.get(), "Record MP4")

    def test_sash_position_saved_on_close(self):
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            self.app.cfg_file = tf.name
        try:
            with patch.object(self.app.main_pane, "sashpos", return_value=610), \
                 patch.object(self.app.root, "destroy"):
                self.app.on_close()
                self.assertEqual(self.app.sash_pos, 610)
        finally:
            if os.path.exists(self.app.cfg_file):
                os.remove(self.app.cfg_file)


    def test_mdns_discovery_parsing_and_dropdown(self):
        from adb_core import ADBCore
        sample_mdns = (
            "adb-2A191FDH20048K-9kLmNp._adb-tls-connect._tcp.\t192.168.1.88:41293\n"
            "adb-2A191FDH20048K._adb-tls-pairing._tcp.\t192.168.1.88:37111\n"
        )
        parsed = ADBCore.parse_mdns_services(sample_mdns)
        self.assertEqual(parsed, ["192.168.1.88:41293"])

        with patch("phone_remote.subprocess.run", return_value=MagicMock(stdout=sample_mdns)), \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.discover_mdns_devices()
            self.assertEqual(self.app.ip_var.get(), "192.168.1.88:41293")
            self.assertIn("192.168.1.88:41293", list(self.app.ip_combo["values"]))

    def test_color_coded_status_bar(self):
        with patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            self.app.update_status("Connected: 1 device(s)")
            self.assertEqual(str(self.app.status_label.cget("foreground")), "#51cf66")

            self.app.update_status("Connecting to 192.168.1.50:5555...")
            self.assertEqual(str(self.app.status_label.cget("foreground")), "#ffd166")

            self.app.update_status("Error: ADB command timed out.")
            self.assertEqual(str(self.app.status_label.cget("foreground")), "#ff6b6b")


    def test_multi_device_broadcast_mode(self):
        self.app.device_combo["values"] = ["emulator-5554", "192.168.1.50:5555"]
        self.app.selected_device.set("emulator-5554")
        self.app.broadcast_all.set(True)

        with patch("phone_remote.subprocess.run", return_value=MagicMock(stdout="")) as mock_run, \
             patch("phone_remote.threading.Thread") as mock_thr, \
             patch.object(self.app.root, "after", side_effect=lambda ms, fn: fn()):
            mock_thr.side_effect = lambda target, daemon=True: MagicMock(start=target)
            self.app.run_adb(["shell", "input", "keyevent", "3"])
            self.assertEqual(mock_run.call_count, 2)
            self.assertEqual(mock_run.call_args_list[0][0][0][:3], ["adb", "-s", "emulator-5554"])
            self.assertEqual(mock_run.call_args_list[1][0][0][:3], ["adb", "-s", "192.168.1.50:5555"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
