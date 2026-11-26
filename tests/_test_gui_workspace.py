"""Native Tk regression checks for the workspace and its shared task controls."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from shutil import copy2
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mt_config
import mt_gui


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.storage = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="automt-ui-")))
        stack.enter_context(patch.object(mt_config, "base_dir", return_value=str(self.storage)))
        mt_config.save_env({"MT_LANG": "zh", "MT_THEME": "light"})
        self.dialogs = {}
        for method in ("showinfo", "showwarning", "showerror", "askyesno"):
            self.dialogs[method] = stack.enter_context(
                patch.object(mt_gui.messagebox, method, return_value=False)
            )
        self.root = mt_gui.TkinterDnD.Tk() if mt_gui.HAS_DND else mt_gui.tk.Tk()
        self.addCleanup(self.close_window)
        self.app = mt_gui.App(self.root)
        self.root.update()

    def close_window(self):
        if hasattr(self, "app") and self.app.worker:
            self.app.cancel.set()
            self.app.worker.join(timeout=4)
        for callback in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(callback)
        self.root.destroy()

    def wait_for(self, predicate):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            self.root.update()
            if predicate():
                return
            time.sleep(0.01)
        self.fail("The application did not reach the expected state within 4 seconds")

    def select_page(self, index):
        self.app.nb.select(index)
        self.root.update()

    def send_key(self, sequence):
        self.root.focus_force()
        self.root.update()
        self.root.event_generate(sequence)
        self.root.update()

    def assert_control_visible(self, widget):
        self.assertTrue(widget.winfo_viewable(), str(widget))
        width, height = widget.winfo_width(), widget.winfo_height()
        self.assertGreater(width, 1, str(widget))
        self.assertGreater(height, 1, str(widget))
        if isinstance(widget, mt_gui.ttk.Button):
            self.assertGreaterEqual(width, widget.winfo_reqwidth(), widget.cget("text"))
            self.assertGreaterEqual(height, widget.winfo_reqheight(), widget.cget("text"))
        bounds = (
            widget.winfo_rootx(), widget.winfo_rooty(),
            widget.winfo_rootx() + width, widget.winfo_rooty() + height,
        )
        ancestor = widget.master
        while ancestor is not None:
            left, top = ancestor.winfo_rootx(), ancestor.winfo_rooty()
            self.assertGreaterEqual(bounds[0], left, str(widget))
            self.assertGreaterEqual(bounds[1], top, str(widget))
            self.assertLessEqual(bounds[2], left + ancestor.winfo_width(), str(widget))
            self.assertLessEqual(bounds[3], top + ancestor.winfo_height(), str(widget))
            ancestor = ancestor.master

    def button_named(self, page, key):
        pending = [page]
        while pending:
            widget = pending.pop()
            if isinstance(widget, mt_gui.ttk.Button) and widget.cget("text") == self.app.T(key):
                return widget
            pending.extend(widget.winfo_children())
        self.fail(f"No visible page button for {key}")

    def test_all_pages_fit_in_both_languages(self):
        app = self.app
        pages = (
            ("drop", "pick_file_btn", "pick_folder_btn", "start_btn", "cancel_btn", "open_btn"),
            ("g_extract_btn", "g_translate_btn", "apply_btn", "mtool_btn", "engine_tree"),
            ("media_extract_btn", "media_translate_btn", "media_apply_btn", "media_dep_lbl"),
            ("comic_extract_btn", "comic_translate_btn", "comic_apply_btn", "comic_dep_lbl"),
            ("type_cmb", "save_btn"),
            ("lib_tree", "lib_open_game_btn", "lib_open_out_btn", "lib_del_btn"),
            ("rv_tree", "rv_search", "rv_load_btn", "rv_pick_btn", "rv_save_btn"),
        )
        sizes = [(self.root.winfo_width(), self.root.winfo_height()), self.root.minsize()]
        self.assertEqual(len(app.nb.tabs()), len(pages))
        for language in ("zh", "en"):
            if app.lang != language:
                app.lang_btn.invoke()
            for theme in ("light", "dark"):
                if app.theme != theme:
                    app.theme_btn.invoke()
                for width, height in sizes:
                    self.root.geometry(f"{width}x{height}")
                    self.root.update()
                    for page, controls in enumerate(pages):
                        with self.subTest(language=language, theme=theme, size=(width, height), page=page):
                            self.select_page(page)
                            for attr in ("theme_btn", "lang_btn", "bar", "lbl_stage", "cancel_btn",
                                         "log_toggle_btn", "logbox", *controls):
                                self.assert_control_visible(getattr(app, attr))
                            if page == 4:
                                settings = self.root.nametowidget(app.nb.select())
                                for key in ("bg_pick", "bg_clear"):
                                    self.assert_control_visible(self.button_named(settings, key))

    def test_preferences_survive_theme_and_language_switches(self):
        app = self.app
        self.select_page(4)
        selected = app.nb.select()
        self.assertTrue(app.model_entry.instate(["disabled"]))
        app.type_var.set("AI · OpenAI")
        self.assertTrue(app.model_entry.instate(["!disabled"]))
        app.model_var.set("test-model")
        app.url_var.set("http://127.0.0.1/chat/completions")
        app.key_var.set("fixture-token")
        app.hdr_var.set("X-Fixture-Token")
        app.autonames_var.set(False)
        app.theme_btn.invoke()
        app.lang_btn.invoke()
        self.root.update()
        self.assertEqual(app.nb.select(), selected)
        self.assertEqual(app.lang, "en")
        self.assertEqual(app.theme, "dark")
        self.assertEqual(app.page_title.cget("text"), app.T("tab_cfg"))
        self.assertEqual(app.save_btn.cget("text"), app.T("save_env"))
        app.save_btn.invoke()
        cfg = mt_config.load_env()
        for key, value in {
            "MT_LANG": "en",
            "MT_THEME": "dark",
            "MT_API_TYPE": "openai",
            "MT_MODEL": "test-model",
            "MT_ENDPOINT": "http://127.0.0.1/chat/completions",
            "MT_API_KEY": "fixture-token",
            "MT_API_HEADER": "X-Fixture-Token",
            "MT_AUTO_NAMES": "0",
        }.items():
            with self.subTest(key=key):
                self.assertEqual(cfg[key], value)
        self.dialogs["showerror"].assert_not_called()

    def test_navigation_shortcuts_and_shared_activity_log(self):
        app = self.app
        for page, button in enumerate(app.nav_buttons):
            with self.subTest(page=page):
                self.assert_control_visible(button)
                button.invoke()
                self.root.update()
                self.assertEqual(app.nb.index(app.nb.select()), page)
                self.assertTrue(button.instate(["selected"]))
        for page in range(len(app.nav_buttons)):
            with self.subTest(shortcut=page + 1):
                self.send_key(f"<Control-Key-{page + 1}>")
                self.assertEqual(app.nb.index(app.nb.select()), page)

        before = "Log entry before hiding the pane"
        after = "Log entry while the pane is hidden"
        app.log(before)
        self.wait_for(lambda: before in app.logbox.get("1.0", "end"))
        app.log_toggle_btn.invoke()
        self.root.update()
        self.assertFalse(app.logbox.winfo_viewable())
        self.assert_control_visible(app.bar)
        self.assert_control_visible(app.lbl_stage)
        app.log(after)
        self.wait_for(lambda: after in app.logbox.get("1.0", "end"))
        app.nav_buttons[0].invoke()
        app.log_toggle_btn.invoke()
        self.root.update()
        self.assert_control_visible(app.logbox)
        self.assertIn(before, app.logbox.get("1.0", "end"))
        self.assertIn(after, app.logbox.get("1.0", "end"))

    def test_buttons_preserve_tab_space_and_disabled_behavior_in_both_themes(self):
        app = self.app
        for theme in ("light", "dark"):
            with self.subTest(theme=theme):
                if app.theme != theme:
                    app.theme_btn.invoke()
                self.select_page(0)
                first, second = app.nav_buttons[:2]
                first.focus_force()
                self.root.update()
                first.event_generate("<Tab>")
                self.root.update()
                self.assertEqual(self.root.focus_get(), second)
                self.assertTrue(second.instate(["focus"]))
                second.event_generate("<space>")
                self.wait_for(lambda: app.nb.index(app.nb.select()) == 1)
                self.assertTrue(second.instate(["selected"]))

                self.select_page(0)
                calls = []
                app.start_btn.configure(command=lambda: calls.append("start"))
                self.assertTrue(app.start_btn.instate(["disabled"]))
                app.start_btn.invoke()
                self.assertEqual(calls, [])
                app.start_btn.state(["!disabled"])
                app.start_btn.focus_force()
                self.root.update()
                self.assertTrue(app.start_btn.instate(["focus"]))
                app.start_btn.event_generate("<space>")
                self.wait_for(lambda: calls == ["start"])
                app.start_btn.state(["disabled"])

    def test_choosers_route_game_and_reset_context_for_standalone_json(self):
        app = self.app
        game = self.storage / "game folder"
        data = game / "data"
        data.mkdir(parents=True)
        (data / "Map001.json").write_text('{"displayName": "Demo map"}', encoding="utf-8")
        with patch.object(mt_gui.filedialog, "askdirectory", return_value=str(game)) as choose:
            self.send_key("<Control-Shift-Key-O>")
        choose.assert_called_once()
        self.assertEqual(app.game_engine, "rpg_mvmz")
        self.assertEqual(Path(app.game_path), game)
        self.assertTrue(app.g_extract_btn.instate(["!disabled"]))
        self.assertEqual(app.nb.index(app.nb.select()), 1)

        source = self.storage / "standalone sample.json"
        source.write_text('{"Sample text": ""}', encoding="utf-8")
        with patch.object(mt_gui.filedialog, "askopenfilename", return_value=str(source)) as choose:
            self.send_key("<Control-Key-o>")
        choose.assert_called_once()
        self.assertEqual(Path(app.src_file), source)
        self.assertIsNone(app.game_path)
        self.assertIsNone(app.game_engine)
        self.assertIsNone(app.apply_script)
        self.assertTrue(app.g_extract_btn.instate(["disabled"]))
        self.assertTrue(app.apply_btn.instate(["disabled"]))
        self.assertEqual(app.nb.index(app.nb.select()), 0)

    def test_media_language_selector_reaches_the_extractor(self):
        app = self.app
        media = self.storage / "Japanese sample.mp4"
        media.write_bytes(b"routing fixture")
        app.on_drop(str(media))
        self.root.update()
        self.assertEqual(app.game_engine, "media")
        self.assertEqual(app.nb.index(app.nb.select()), 2)
        self.assert_control_visible(app.recognition_language_cmb)
        self.assertIn(app.sl_var.get(), self.dialogs["askyesno"].call_args.args[1])

        app.recognition_language_cmb.set("日本語")
        self.assertEqual(app.sl_var.get(), "日本語")
        with patch.object(app, "_check_and_install_fw", return_value=True), \
                patch.object(app, "_run_engine_script") as launch:
            app.g_extract_btn.invoke()
        self.assertEqual(launch.call_args.args[:3], ("engines/media_extract.py",
                         [str(media), "--source-language", "ja"], "extract"))

        source = self.storage / "translation.json"
        source.write_text("{}", encoding="utf-8")
        app.on_drop(str(source))
        self.root.update()
        self.assertFalse(app.recognition_language_cmb.winfo_ismapped())

    def test_comic_language_selector_reaches_the_extractor(self):
        app = self.app
        comic = self.storage / "Japanese sample.cbz"
        comic.write_bytes(b"routing fixture")
        app.on_drop(str(comic))
        self.root.update()
        self.assertEqual(app.game_engine, "comic")
        self.assertEqual(app.nb.index(app.nb.select()), 3)
        self.assert_control_visible(app.recognition_language_cmb)
        app.recognition_language_cmb.set("日本語")
        with patch.object(app, "_check_and_install_comic", return_value=True), \
                patch.object(app, "_run_engine_script") as launch:
            app.g_extract_btn.invoke()
        self.assertEqual(launch.call_args.args[:3], ("engines/comic_extract.py",
                         [str(comic), "--source-language", "ja"], "extract"))

    def test_japanese_comic_checks_optional_ocr_even_with_required_packages_present(self):
        app = self.app
        app.sl_var.set("日本語")
        with patch.object(mt_config, "check_rapidocr", return_value=True), \
                patch.object(mt_config, "check_pillow", return_value=True), \
                patch.object(mt_config, "check_mangaocr", return_value=False), \
                patch.object(mt_config, "install_mangaocr", return_value=(True, "")) as install:
            self.dialogs["askyesno"].return_value = True
            self.assertTrue(app._check_and_install_comic())
            install.assert_called_once()
            mt_config.save_env({"MT_COMIC_OCR": "rapid"})
            self.assertTrue(app._check_and_install_comic())
            install.assert_called_once()

    def test_optional_worker_uses_app_data_directory_and_streams_unicode(self):
        bundled = self.storage / "bundle"
        engines = bundled / "engines"
        engines.mkdir(parents=True)
        copy2(mt_config.__file__, bundled)
        script = engines / "test_extract.py"
        script.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "import mt_config\n"
            "print('日文提取')\n"
            "Path(mt_config.base_dir(), 'worker-result.txt').write_text(sys.argv[1], encoding='utf-8')\n",
            encoding="utf-8",
        )
        with patch.object(mt_config, "_external_python", return_value=(sys.executable, ())):
            self.app._run_external_engine(str(script), ["例のファイル.mp4"], mt_gui._StreamCap(self.app.q))
        self.assertEqual((self.storage / "worker-result.txt").read_text(encoding="utf-8"),
                         "例のファイル.mp4")
        self.wait_for(lambda: "日文提取" in self.app.logbox.get("1.0", "end"))

    def test_quick_translation_can_cancel_and_restart(self):
        app = self.app
        source = self.storage / "台词 samples.json"
        source.write_text(json.dumps({"こんにちは": ""}, ensure_ascii=False), encoding="utf-8")
        with patch.object(mt_gui.filedialog, "askopenfilename", return_value=str(source)):
            app.pick_file_btn.invoke()
        self.root.update()
        self.assertEqual(Path(app.src_file), source)
        self.assertTrue(app.start_btn.instate(["!disabled"]))

        def wait_for_cancellation(pipe):
            pipe.cb("trans", 1, 2, "mocked progress")
            if pipe.cancel.wait(timeout=3):
                raise mt_gui.Cancel
            raise AssertionError("The UI did not request cancellation")

        with patch.object(mt_gui.Pipe, "run", wait_for_cancellation):
            app.start_btn.invoke()
            self.wait_for(lambda: app.barvar.get() == 50)
            self.assertTrue(app.start_btn.instate(["disabled"]))
            self.assertTrue(app.cancel_btn.instate(["!disabled"]))
            app.cancel_btn.invoke()
            self.wait_for(lambda: app.stage_var.get() == app.T("cancelled"))
        self.assertTrue(app.start_btn.instate(["!disabled"]))
        self.assertTrue(app.cancel_btn.instate(["disabled"]))

        output = self.storage / "台词 samples_translated.json"

        def finish_translation(pipe):
            self.assertFalse(pipe.cancel.is_set())
            output.write_text(json.dumps({"こんにちは": "你好"}, ensure_ascii=False), encoding="utf-8")
            return str(output), 1, 0

        with patch.object(mt_gui.Pipe, "run", finish_translation):
            app.start_btn.invoke()
            self.wait_for(lambda: app.out_file == str(output))
        self.assertEqual(app.barvar.get(), 100)
        self.assertTrue(app.open_btn.instate(["!disabled"]))
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), {"こんにちは": "你好"})
        self.assertIn(str(output), app.logbox.get("1.0", "end"))
        self.dialogs["showerror"].assert_not_called()

    def test_endpoint_validation_and_openai_post_from_quick_page(self):
        requests = []

        class TranslationHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, payload["model"], self.headers.get("Authorization")))
                items = json.loads(payload["messages"][1]["content"])["items"]
                translations = {"items": [{"id": item["id"], "text": "测试译文"} for item in items]}
                data = json.dumps({"choices": [{"message": {"content": json.dumps(translations)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), TranslationHandler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
        app = self.app
        source = self.storage / "AI fixture.json"
        source.write_text('{"Hello from the fixture": ""}', encoding="utf-8")
        app.on_drop(str(source))

        app.type_var.set("MT · GET")
        app.url_var.set(url)
        app.start_btn.invoke()
        self.assertIsNone(app.task)
        app.type_var.set("AI · OpenAI")
        app.url_var.set(url + "?q={q}")
        app.start_btn.invoke()
        self.assertIsNone(app.task)
        self.assertEqual(self.dialogs["showerror"].call_count, 2)
        self.assertEqual(requests, [])

        app.url_var.set(url)
        app.model_var.set("fixture-model")
        app.key_var.set("fixture-token")
        app.autonames_var.set(False)
        app.start_btn.invoke()
        self.wait_for(lambda: app.out_file is not None)
        self.assertEqual(requests, [("/v1/chat/completions", "fixture-model", "Bearer fixture-token")])
        self.assertEqual(json.loads(Path(app.out_file).read_text(encoding="utf-8")),
                         {"Hello from the fixture": "测试译文"})
        self.assertEqual(self.dialogs["showerror"].call_count, 2)

    def test_background_image_can_be_set_and_cleared(self):
        if not mt_config.check_pillow():
            self.skipTest("Pillow is required for background image support")
        from PIL import Image

        app = self.app
        source = self.storage / "fixture background.png"
        Image.new("RGB", (96, 64), (47, 85, 111)).save(source)
        self.select_page(4)
        settings = self.root.nametowidget(app.nb.select())
        with patch.object(mt_gui.filedialog, "askopenfilename", return_value=str(source)):
            self.button_named(settings, "bg_pick").invoke()
        self.select_page(0)
        normalized = Path(mt_config.load_env()["MT_BG"])
        self.assertNotEqual(normalized, source)
        self.assertTrue(normalized.is_file())
        self.assertIsInstance(app.drop, mt_gui.tk.Canvas)
        self.wait_for(lambda: bool(app.drop.find_all()))
        self.assert_control_visible(app.drop)

        self.select_page(4)
        self.button_named(settings, "bg_clear").invoke()
        self.select_page(0)
        self.assertNotIn("MT_BG", mt_config.load_env())
        self.assertFalse(normalized.exists())
        self.assertTrue(source.is_file())
        self.assert_control_visible(app.drop)
        self.dialogs["showerror"].assert_not_called()

    def test_review_edit_can_be_completed_from_keyboard(self):
        app = self.app
        source = self.storage / "review fixture_translated.json"
        source.write_text('{"Morning!": "早上好！", "Evening!": "晚上好！"}', encoding="utf-8")
        unrelated = self.storage / "unrelated fixture_translated.json"
        unrelated.write_text('{"Unrelated entry": "另外的译文"}', encoding="utf-8")
        created = source.stat()
        os.utime(unrelated, ns=(created.st_atime_ns, created.st_mtime_ns + 1_000_000_000))
        app.out_file = str(source)
        self.select_page(6)
        app.rv_load_btn.invoke()
        self.assertEqual(app.review_path, str(source))
        app.rv_search_var.set("morning")
        self.root.update()
        self.assertEqual(len(app.rv_tree.get_children()), 1)
        app.rv_tree.selection_set(app.rv_tree.get_children()[0])
        app.rv_tree.focus_force()
        self.root.update()
        app.rv_tree.event_generate("<Return>")
        self.root.update()
        dialogs = [w for w in self.root.winfo_children() if isinstance(w, mt_gui.tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        dialog = dialogs[0]
        editor, = [w for w in dialog.winfo_children()
                   if isinstance(w, mt_gui.tk.Text) and w.cget("state") == "normal"]
        editor.delete("1.0", "end")
        editor.insert("1.0", "早安！")
        editor.focus_force()
        self.root.update()
        editor.event_generate("<Control-Return>")
        self.root.update()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual(app.review_dirty, 1)
        app.rv_save_btn.invoke()
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")),
                         {"Morning!": "早安！", "Evening!": "晚上好！"})
        self.assertEqual(app.review_dirty, 0)
        with patch.object(mt_gui.filedialog, "askopenfilename", return_value=str(unrelated)) as choose:
            app.rv_pick_btn.invoke()
        choose.assert_called_once()
        self.assertEqual(app.review_path, str(unrelated))
        self.assertEqual(app.review_data, [["Unrelated entry", "另外的译文"]])
        self.dialogs["showerror"].assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
