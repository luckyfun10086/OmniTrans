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
        stack.enter_context(patch.object(self.app.components, "scan"))
        self.app.component_table = self.app.components.tree
        self.app.queue_table = self.app.tasks.tree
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
            ("media_extract_btn", "media_translate_btn", "media_apply_btn", "media_dep_lbl", "subtitle_edit_btn", "result_btn"),
            ("comic_extract_btn", "comic_translate_btn", "comic_apply_btn", "comic_dep_lbl", "comic_edit_btn"),
            ("it_shelf_btn", "it_scan_btn", "it_kind_cmb", "it_rules_btn", "it_cand_btn", "ck_it_adult",
             "it_tag_tree", "it_works_btn", "it_online_btn", "it_work_tree", "it_add_btn", "it_del_btn",
             "it_go_btn", "it_hint_lbl"),
            ("type_cmb", "save_btn"),
            ("lib_tree", "lib_open_game_btn", "lib_open_out_btn", "lib_del_btn"),
            ("rv_tree", "rv_search", "rv_load_btn", "rv_pick_btn", "rv_save_btn"),
            ("component_table",),
            ("queue_table",),
        )
        sizes = [(self.root.winfo_width(), self.root.winfo_height()), self.root.minsize()]
        if mt_gui.interest is None:
            pages = pages[:4] + pages[5:]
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
                            if page in (app._page_index("tab_media"), app._page_index("tab_tasks")):
                                owner = app if page == app._page_index("tab_media") else app.tasks
                                for button in owner.video_buttons:
                                    self.assert_control_visible(button)
                            if page == app._page_index("tab_cfg"):
                                settings = self.root.nametowidget(app.nb.select())
                                for key in ("bg_pick", "bg_clear"):
                                    self.assert_control_visible(self.button_named(settings, key))

    def test_preferences_survive_theme_and_language_switches(self):
        app = self.app
        self.select_page(app._page_index("tab_cfg"))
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
                self.send_key(f"<Control-Key-{(page + 1) % 10}>")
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
        self.assertTrue(app.g_extract_btn.instate(["disabled"]))
        self.assertTrue(app.comic_extract_btn.instate(["disabled"]))
        self.assertEqual(app.media_apply_btn.cget("text"), app.T("media_apply"))

        app.recognition_language_cmb.set("日本語")
        self.assertEqual(app.sl_var.get(), "日本語")
        with patch.object(app, "_check_and_install_fw", return_value=True), \
                patch.object(app, "_run_engine_script") as launch:
            app.media_extract_btn.invoke()
        self.assertEqual(launch.call_args.args[:3], ("engines/media_extract.py",
                         [str(media), "--source-language", "ja", "--target-language", "zh-CN"], "extract"))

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
        self.assertTrue(app.g_extract_btn.instate(["disabled"]))
        self.assertTrue(app.media_extract_btn.instate(["disabled"]))
        self.assertEqual(app.comic_apply_btn.cget("text"), app.T("comic_apply"))
        self.assert_control_visible(app.recognition_language_cmb)
        app.recognition_language_cmb.set("日本語")
        with patch.object(app, "_check_and_install_comic", return_value=True), \
                patch.object(app, "_run_engine_script") as launch:
            app.comic_extract_btn.invoke()
        self.assertEqual(launch.call_args.args[:3], ("engines/comic_extract.py",
                         [str(comic), "--source-language", "ja"], "extract"))

    def test_standalone_subtitle_uses_media_page_without_requiring_whisper(self):
        app = self.app
        subtitle = self.storage / "video.srt"
        subtitle.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
        app.on_drop(str(subtitle))
        self.root.update()
        self.assertEqual(app.game_engine, "subtitle")
        self.assertTrue(app.video_buttons[2].instate(["selected", "disabled"]))
        self.assertEqual(app.nb.index(app.nb.select()), 2)
        self.assertTrue(app.media_extract_btn.instate(["!disabled"]))
        self.assertTrue(app.apply_btn.instate(["disabled"]))
        self.assertTrue(app.comic_apply_btn.instate(["disabled"]))
        self.assertFalse(app.recognition_language_cmb.winfo_ismapped())
        self.assertEqual(app._input_labels["media"][1].get(), str(subtitle))
        self.assertEqual(app._input_labels["game"][1].get(), app.T("game_empty"))
        with patch.object(app, "_check_and_install_fw") as dependency, \
                patch.object(app, "_run_engine_script") as launch:
            app.media_extract_btn.invoke()
        dependency.assert_not_called()
        self.assertEqual(launch.call_args.args[:3], ("engines/subtitle_extract.py",
                         [str(subtitle), "--target-language", "zh-CN"], "extract"))
        media = subtitle.with_suffix(".mp4")
        media.touch()
        app.on_drop(str(media))
        with patch.object(app, "_check_and_install_fw") as dependency, \
                patch.object(app, "_run_engine_script") as launch:
            app.media_extract_btn.invoke()
        dependency.assert_not_called()
        self.assertEqual(launch.call_args.args[:3], ("engines/subtitle_extract.py",
                         [str(subtitle), "--target-language", "zh-CN"], "extract"))

    def test_three_video_exports_show_actual_output_and_keep_translation(self):
        from _test_video_export import sample, digest
        bundle = str(Path(mt_gui.__file__).resolve().parent)
        for attr, value in (("frozen", True), ("_MEIPASS", bundle)):
            flag = patch.object(sys, attr, value, create=True)
            flag.start()
            self.addCleanup(flag.stop)
        movie = self.storage / "episode.mp4"
        sample(movie)
        before = digest(movie)
        movie.with_suffix(".srt").write_text("1\n00:00:00,240 --> 00:00:01,640\nこんにちは。\n", encoding="utf-8")
        app = self.app
        app.on_drop(str(movie))
        app.media_extract_btn.invoke()
        self.wait_for(lambda: app.task is None)
        with patch.object(mt_gui.Pipe, "mt_batch", return_value=["你好。"]):
            app.media_translate_btn.invoke()
            self.wait_for(lambda: app.task is None)
        tr = app.out_file
        self.assertTrue(tr, self.dialogs["showerror"].call_args)
        self.assertEqual(app.video_mode.get(), "hard")
        self.assertTrue(app.video_buttons[0].instate(["selected", "!disabled"]))
        self.dialogs["askyesno"].return_value = True
        movie.with_suffix(".srt").unlink()
        for mode, suffix in (("hard", ".zh.hard.mp4"), ("soft", ".zh.soft.mkv"), ("external", ".zh.srt")):
            app.video_buttons[("hard", "soft", "external").index(mode)].invoke()
            app.media_apply_btn.invoke()
            self.wait_for(lambda: app.task is None)
            self.dialogs["showerror"].assert_not_called()
            path = movie.with_suffix(suffix)
            self.assertEqual(app.media_output, str(path))
            self.assertEqual(self.dialogs["showinfo"].call_args.args[1], str(path))
            self.assertTrue(path.is_file())
            self.assertEqual(app.out_file, tr)
            with patch("os.startfile", create=True) as show:
                app.result_btn.invoke()
                show.assert_called_once_with(str(self.storage))
        self.assertEqual(digest(movie), before)

    def test_single_srt_translation_and_language_switch(self):
        # Match the frozen app: bundled scripts and writable user data live separately.
        bundle = str(Path(mt_gui.__file__).resolve().parent)
        for attr, value in (("frozen", True), ("_MEIPASS", bundle)):
            flag = patch.object(sys, attr, value, create=True)
            flag.start()
            self.addCleanup(flag.stop)
        source = self.storage / "日本語 sample.srt"
        original = "1\n00:00:01,200 --> 00:00:02,300\nこんにちは。\n\n"
        source.write_text(original, encoding="utf-8")
        app = self.app
        app.on_drop(str(source))
        self.root.update()
        app.sl_var.set("日本語")
        app.tl_var.set("English")
        app.save_env()
        self.assertEqual(mt_config.load_env()["MT_TL"], "en")
        self.assertEqual(mt_config.load_env()["MT_SL"], "ja")
        app.media_extract_btn.invoke()
        self.wait_for(lambda: app.task is None)
        self.assertTrue(app.src_file, self.dialogs["showerror"].call_args)
        with patch.object(mt_gui.Pipe, "mt_batch", return_value=["Hello."]) as translate:
            app.media_translate_btn.invoke()
            app.tl_var.set("中文(简)")
            self.wait_for(lambda: app.task is None)
            translate.assert_called_once()
        self.assertEqual(app.output_languages, ("ja", "en"))
        self.assertEqual(app.library["games"][0]["tl"], "en")
        self.dialogs["askyesno"].return_value = True
        app.media_apply_btn.invoke()
        self.wait_for(lambda: app.task is None)
        self.dialogs["showerror"].assert_not_called()
        self.assertEqual(source.read_text(encoding="utf-8"), original)
        text = source.with_suffix(".en.srt").read_text(encoding="utf-8")
        self.assertIn("00:00:01,200 --> 00:00:02,300\nHello.", text)
        self.assertFalse(source.with_suffix(".zh.srt").exists())

    def test_japanese_comic_checks_optional_ocr_even_with_required_packages_present(self):
        app = self.app
        app.sl_var.set("日本語")
        with patch.object(mt_config, "check_rapidocr", return_value=True), \
                patch.object(mt_config, "check_pillow", return_value=True), \
                patch.object(mt_config, "check_mangaocr", return_value=False), \
                patch.object(app.components, "start", return_value=True) as install:
            self.assertFalse(app._check_and_install_comic())
            self.assertEqual(install.call_args.args[0], ["japanese"])
            mt_config.save_env({"MT_COMIC_OCR": "rapid"})
            self.assertTrue(app._check_and_install_comic())
            install.assert_called_once()


    def test_packaged_speech_runs_without_external_python(self):
        app = self.app
        path = self.storage / "試験.mp4"
        path.touch()
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(mt_config, "check_fasterwhisper", return_value=True), \
                patch.object(app.components, "start") as install, \
                patch.object(app, "_run_external_engine", side_effect=AssertionError), \
                patch.object(app, "_run_speech_worker") as worker:
            self.assertTrue(app._check_and_install_fw())
            app._execute_engine("engines/media_extract.py", "unused", [str(path)],
                                mt_gui._StreamCap(app.q))
            worker.assert_called_once()
            self.assertEqual(worker.call_args.args[0], [str(path)])
            install.assert_not_called()
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(mt_config, "check_fasterwhisper", return_value=True), \
                patch.object(app.components, "_work") as work:
            self.assertFalse(app.components.start(["speech"]))
            work.assert_not_called()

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
        self.select_page(app._page_index("tab_cfg"))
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

        self.select_page(app._page_index("tab_cfg"))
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
        self.select_page(app._page_index("tab_review"))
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

    # ---------- 感兴趣：标签 / 作品 / 站点推荐 ----------

    def write_rule(self, tag="迷宫", keywords=("迷宫",), search=None):
        mt_config.save_env({})                       # 确保 storage 是当前 base_dir
        import interest
        rules = interest.load_rules()
        rules.append({"tag": tag, "keywords": list(keywords),
                      "search": search or tag, "kinds": ["game"]})
        interest.save_rules(rules)
        return rules

    def translated_entry(self, name="迷宫物语"):
        """给 app.library 塞一条已翻译记录：译文文件里有两次关键词，能被规则命中"""
        source = self.storage / f"{name}_extracted_translated.json"
        source.write_text(json.dumps({"欢迎来到迷宫。": "", "迷宫的出口": ""},
                                     ensure_ascii=False), encoding="utf-8")
        app = self.app
        app.game_path = str(self.storage / name)
        app.game_engine = "kirikiri"
        app.sl_var.set("日本語")
        app.library_add(str(source), 2, 0)
        app.game_path = app.game_engine = None
        return app.library["games"][0]

    def select_tag_row(self, app, category, tag):
        for iid in app.it_tag_tree.get_children():
            values = app.it_tag_tree.item(iid, "values")
            if values[0] == tag and values[1] == app.T("cat_" + category):
                app.it_tag_tree.selection_set(iid)
                app.it_tag_tree.focus(iid)
                app.root.update()
                return iid
        self.fail(f"no tag row {category}/{tag}")

    def test_interest_page_tags_tagging_and_manual_edit(self):
        app = self.app
        self.write_rule()
        entry = self.translated_entry()
        self.assertEqual(entry["kind"], "game")
        self.assertEqual(entry["sl"], "ja")
        self.assertEqual(entry["tl"], "zh-CN")

        shelf = self.storage / "shelf"
        (shelf / "迷宫新坑" / "data").mkdir(parents=True)
        (shelf / "迷宫新坑" / "data" / "Map001.json").write_text("{}", encoding="utf-8")
        with patch.object(mt_gui.filedialog, "askdirectory", return_value=str(shelf)):
            app.it_shelf_btn.invoke()
        self.assertEqual(app.shelf_root, str(shelf))
        self.assertEqual(mt_config.load_env().get("MT_SHELF"), str(shelf))

        app.nb.select(app._page_index("tab_interest"))
        self.root.update()
        self.assertTrue(app.g_extract_btn.instate(["disabled"]))      # 游戏页按钮让位给兴趣页
        tags = {app.it_tag_tree.item(i, "values")[0]
                for i in app.it_tag_tree.get_children() if i != "itempty"}
        self.assertIn("迷宫", tags)

        row = self.select_tag_row(app, "content", "迷宫")
        works = {app.it_work_tree.item(i, "values")[0]: (i, app.it_work_tree.item(i, "values"))
                 for i in app.it_work_tree.get_children() if i != "wempty"}
        self.assertIn("迷宫物语", works)                               # 图书馆里的作品
        self.assertEqual(works["迷宫物语"][1][2], app.T("it_st_done"))
        self.assertIn("迷宫新坑", works)                              # 素材库里未翻译的同类
        self.assertEqual(works["迷宫新坑"][1][2], app.T("it_st_new"))
        self.assertEqual(works["迷宫新坑"][1][3], "迷宫")       # 未翻译素材按规则命中标签

        app.it_work_tree.selection_set(works["迷宫物语"][0])            # 选中图书馆作品这一行
        app.root.update()
        with patch.object(mt_gui.simpledialog, "askstring", return_value="手动标签"):
            app.it_add_btn.invoke()
        self.assertIn("手动标签", app.library["games"][0]["tags"])
        self.assertEqual(app.library["games"][0]["tags"]["手动标签"], "manual")

        app._interest_retag(force=True)                               # 重算不得覆盖手动标签
        self.assertEqual(app.library["games"][0]["tags"]["手动标签"], "manual")

        # 添加标签的处理里会恢复标签行选中，其 <<TreeviewSelect>> 事件在 update 时
        # 才分发并触发作品表重绘——先泵掉队列，再重新选中作品行
        self.root.update()
        app.it_work_tree.selection_set(works["迷宫物语"][0])
        app.root.update()
        app.it_del_btn.invoke()                                       # 标签行 + 作品行都选中 → 移除
        self.root.update()
        tags = app.library["games"][0]["tags"]
        self.assertEqual(tags.get("迷宫"), "off")
        works_now = [app.it_work_tree.item(i, "values")[0] for i in app.it_work_tree.get_children()
                     if i != "wempty"]
        self.assertNotIn("迷宫物语", works_now)                        # 移除后不再出现在该标签下
        app._interest_retag(force=True)
        self.assertEqual(app.library["games"][0]["tags"]["迷宫"], "off")   # 重算也不回加

    def test_interest_online_fetch_cache_and_browser(self):
        app = self.app
        self.write_rule()
        self.translated_entry()
        app.nb.select(app._page_index("tab_interest"))
        self.root.update()
        self.select_tag_row(app, "content", "迷宫")
        app._interest_set_view("online")
        self.assertEqual(len(app.it_reco_tree.get_children()), 1)     # 空态提示

        calls = []
        fixture = ('<dl class="work_img_main">'
                   '<dd class="work_name"><div><a href="https://www.dlsite.com/home/work/'
                   '=/product_id/RJ00000001.html">迷宫冒险</a></div></dd>'
                   '<dd class="maker_name"><a href="#">社团X</a></dd>'
                   '<span class="work_price_base">880</span><span class="work_price_suffix">円</span>'
                   '<div class="star_rating star_45 mini">(12)</div></dl>')

        def fake_open(url):
            calls.append(url)
            return fixture

        with patch.object(mt_gui.catalog, "_open", fake_open):
            app.it_fetch_btn.invoke()
            self.wait_for(lambda: app.task is None and app.it_reco_tree.get_children()
                          and app.it_reco_tree.get_children()[0] != "rcempty")
        self.assertEqual(len(calls), 1)
        self.assertIn("/home/fsr/=/keyword/", calls[0])               # 默认全年龄楼层
        self.assertIn("work_type_category/game", calls[0])
        self.assertEqual(app.it_reco_tree.item(app.it_reco_tree.get_children()[0], "values")[0],
                         "迷宫冒险")
        self.assertEqual(app.stage_var.get(), app.T("reco_done").format(1))

        with patch.object(mt_gui.catalog, "_open", fake_open):
            app.it_fetch_btn.invoke()
            self.root.update()
        self.assertEqual(len(calls), 1)                               # 第二次命中缓存，不再联网

        app.it_reco_tree.selection_set(app.it_reco_tree.get_children()[0])
        self.root.update()
        with patch.object(mt_gui.webbrowser, "open") as browser:
            app.it_open_btn.invoke()                                  # 选中条目 → 作品页
        browser.assert_called_once_with("https://www.dlsite.com/home/work/=/product_id/RJ00000001.html")
        app.it_reco_tree.selection_remove(app.it_reco_tree.get_children())
        with patch.object(mt_gui.webbrowser, "open") as browser:
            app.it_open_btn.invoke()                                  # 未选中 → 检索页
        self.assertIn("fsr/=/keyword/", browser.call_args.args[0])

        app.ck_it_adult.invoke()
        self.assertEqual(mt_config.load_env().get("MT_ADULT"), "1")   # 开关持久化到 .env
        with patch.object(mt_gui.catalog, "_open", fake_open):
            app.it_fetch_btn.invoke()
            # 成人模式的游戏会同时取同人 + 商业两个分类 → 共 3 次请求
            self.wait_for(lambda: app.task is None and len(calls) == 3)
        self.assertIn("/maniax/", calls[1])                           # 成人开关切到商业楼层
        self.assertIn("/maniax/", calls[2])
        self.assertIn("work_category%5B0%5D/pc", calls[2])
        self.assertEqual(app.it_reco_tree.item(app.it_reco_tree.get_children()[0], "values")[0],
                         "迷宫冒险")                                    # 同编号作品跨分类去重

        app.it_order_cmb.current(1)
        app.it_order_cmb.event_generate("<<ComboboxSelected>>")
        self.assertEqual(app.it_order, "sales")

        app.it_kind_cmb.current(app.it_kinds.index((app.T("kind_video"), "video")))
        app.it_kind_cmb.event_generate("<<ComboboxSelected>>")
        self.root.update()
        # 游戏专属的「迷宫」标签按设计隐藏（不适用于视频）→ 选中被清空 → 听译提示
        self.assertEqual(len(app.it_reco_tree.get_children()), 1)
        self.assertEqual(app.it_reco_tree.item(app.it_reco_tree.get_children()[0], "values")[0],
                         app.T("it_reco_offline"))

        import interest
        rules = interest.load_rules()
        rules.append({"tag": "航海", "keywords": ["航海"], "kinds": ["video"]})
        interest.save_rules(rules)
        app.rules = None                                              # 强制重读词表
        app._interest_refresh()
        self.root.update()
        self.assertEqual(app.it_reco_tree.item(app.it_reco_tree.get_children()[0], "values")[0],
                         app.T("it_reco_offline"))                     # 仍未选中标签
        for iid in app.it_tag_tree.get_children():
            if app.it_tag_tree.item(iid, "values")[0] == "航海":
                app.it_tag_tree.selection_set(iid)
        self.root.update()
        self.assertEqual(app.it_reco_tree.item(app.it_reco_tree.get_children()[0], "values")[0],
                         app.T("it_reco_empty"))                       # 有检索词、还没抓取
        self.assertTrue(app.it_fetch_btn.instate(["disabled"]))       # 视频没有应用内列表
        self.assertTrue(app.it_site_cmb.winfo_ismapped())             # 站点下拉框只在视频类型出现
        with patch.object(mt_gui.webbrowser, "open") as browser:
            app.it_open_btn.invoke()                                  # 默认 YouTube（通用内容）
        self.assertIn("youtube.com/results?search_query=", browser.call_args.args[0])
        self.assertIn("%E8%88%AA%E6%B5%B7", browser.call_args.args[0])  # 检索词 = 航海

        app.it_site_cmb.current(app.it_sites.index(("FANZA · 18+", "fanza")))
        app.it_site_cmb.event_generate("<<ComboboxSelected>>")
        with patch.object(mt_gui.webbrowser, "open") as browser:
            app.it_open_btn.invoke()                                  # 显式选 FANZA → 成人向目录
        self.assertIn("video.dmm.co.jp", browser.call_args.args[0])

        app.ck_it_adult.invoke()                                      # 关掉成人开关
        self.assertNotIn("MT_ADULT", mt_config.load_env())
        self.assertEqual(app.it_site, "youtube")                      # FANZA 选项随开关消失
        app.it_kind_cmb.current(app.it_kinds.index((app.T("kind_game"), "game")))
        app.it_kind_cmb.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertFalse(app.it_site_cmb.winfo_ismapped())            # 非视频类型不显示站点框

    def test_interest_translate_routes_untranslated_shelf_item(self):
        app = self.app
        shelf = self.storage / "shelf2"
        (shelf / "data").mkdir(parents=True)
        (shelf / "data" / "Map001.json").write_text("{}", encoding="utf-8")
        app.shelf_root = str(shelf)
        app._interest_scan()
        app.nb.select(app._page_index("tab_interest"))
        self.root.update()
        works = [i for i in app.it_work_tree.get_children() if i != "wempty"]
        app.it_work_tree.selection_set(works[0])
        self.root.update()
        app.it_go_btn.invoke()
        self.root.update()
        self.assertEqual(app.game_engine, "rpg_mvmz")                 # 走既有识别流程
        self.assertEqual(app.nb.index(app.nb.select()), 1)            # 并切到游戏汉化页
        self.assertIsNone(app.task)                                   # 弹窗被自动应答为否，未开任务

    def test_interest_rules_dialog_and_candidates(self):
        app = self.app
        entry = self.translated_entry("气泡物语")
        entry["kind"] = "comic"
        entry["engine"] = "comic"
        (self.storage / "cand comic.a.cbz").write_bytes(b"")
        rules = self.write_rule(tag="旧标签", keywords=("旧",), search="old")
        app.nb.select(app._page_index("tab_interest"))
        self.root.update()

        app.it_rules_btn.invoke()
        dialogs = [w for w in self.root.winfo_children() if isinstance(w, mt_gui.tk.Toplevel)]
        win = dialogs[-1]
        tree = self._descendant(win, mt_gui.ttk.Treeview)
        self.wait_for(lambda: len(tree.get_children()) == 1)          # 现有规则在表里
        add = next(b for b in self._buttons(win) if b.cget("text") == app.T("it_rule_add"))
        add.invoke()
        form = self._descendant(win, mt_gui.tk.Text).master          # 表单是 win 的子级
        entries = [w for w in form.winfo_children() if isinstance(w, mt_gui.ttk.Entry)]
        tag_entry, search_entry = entries[0], entries[1]
        tag_entry.insert(0, "迷宫")
        text = next(w for w in form.winfo_children() if isinstance(w, mt_gui.tk.Text))
        text.insert("1.0", "迷宫, Labyrinth")
        save = next(b for b in self._buttons(form) if b.cget("text") == app.T("it_save"))
        save.invoke()
        import interest
        saved = {rule["tag"]: rule for rule in interest.load_rules()}
        self.assertIn("迷宫", saved)
        self.assertEqual(saved["迷宫"]["keywords"], ["迷宫", "labyrinth"])   # 规范化：小写、去重
        self.assertEqual(saved["迷宫"]["search"], "迷宫")                    # 检索词缺省取标签
        self.dialogs["showwarning"].assert_not_called()
        form.destroy()
        win.destroy()

        tags = {app.it_tag_tree.item(i, "values")[0] for i in app.it_tag_tree.get_children()
                if i != "itempty"}
        self.assertIn("迷宫", tags)                                   # 采纳后标签表立刻出现

    def _buttons(self, widget):
        pending = [widget]
        while pending:
            current = pending.pop()
            if isinstance(current, mt_gui.ttk.Button):
                yield current
            pending.extend(current.winfo_children())

    def _descendant(self, widget, cls):
        pending = [widget]
        while pending:
            current = pending.pop()
            if isinstance(current, cls):
                return current
            pending.extend(current.winfo_children())
        self.fail(f"no {cls.__name__} under {widget}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
