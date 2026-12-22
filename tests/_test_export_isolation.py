"""Offline regressions for project, language and endpoint isolation."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mt_config
import mt_gui
from engines import subtitle_apply as sa, comic_apply as ca


class IsolationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        base = patch.object(mt_config, "base_dir", return_value=tmp.name)
        base.start()
        self.addCleanup(base.stop)
        self.a, self.b = self.root / "A", self.root / "B"
        for folder in (self.a, self.b):
            folder.mkdir()
            (folder / "ep.srt").write_text(
                "1\n00:00:00,000 --> 00:00:02,000\nHello.\n\n", encoding="utf-8")
        self.tr = self.root / "A_extracted_translated.json"
        self.tr.write_text(json.dumps({"Hello.": "こんにちは。"}), encoding="utf-8")
        self.app = mt_gui.App.__new__(mt_gui.App)
        self.app.game_path = str(self.a)
        self.app.src_file = str(self.root / "A_extracted.json")
        Path(self.app.src_file).write_text('{"Hello.": ""}', encoding="utf-8")

    def invoke(self, module, *extra):
        with patch.object(sys, "argv", ["apply.py", str(self.a), str(self.tr), *extra]):
            module.main()

    def manifest(self, name, **data):
        (self.root / name).write_text(json.dumps(data), encoding="utf-8")

    def test_missing_subtitle_manifest_reparses_only_the_selected_directory(self):
        _, entries, _ = sa.sx.extract(str(self.b))
        self.manifest("B_subs.json", files=entries)
        self.invoke(sa, "--target-language", "ja")
        self.assertIn("こんにちは。", (self.a / "ep.ja.srt").read_text(encoding="utf-8"))
        self.assertEqual(list(self.b.glob("ep.*.srt")), [])
        self.assertFalse((self.a / "ep.zh.srt").exists())
        self.assertEqual(sa.sx.collect(str(self.a), "ja"), [str(self.a / "ep.srt")])

    def test_language_switch_never_overwrites_inputs_or_earlier_exports(self):
        original = self.a / "ep.en.srt"
        original.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nOriginal.\n\n")
        before = original.read_bytes()
        _, entries, _ = sa.sx.extract(str(self.a), "zh-CN")
        self.assertEqual(len(entries), 2)
        self.manifest("A_subs.json", src=str(self.a), files=entries)
        self.invoke(sa, "--target-language", "en")
        self.assertEqual(original.read_bytes(), before)
        self.assertIn("こんにちは。", (self.a / "ep.2.en.srt").read_text(encoding="utf-8"))
        (self.a / "ep.2.en.srt").write_bytes(b"reviewed")
        self.invoke(sa, "--target-language", "en")
        self.assertEqual((self.a / "ep.2.en.srt").read_bytes(), b"reviewed")
        self.assertTrue((self.a / "ep.3.en.srt").is_file())

    def test_traditional_chinese_bubble_remains_vertical(self):
        with patch.object(ca.lib, "border_color", return_value=(255, 255, 255)), \
                patch.object(ca.lib, "find_font", return_value=Mock()), \
                patch.object(ca.lib, "_v_fits", return_value=True), \
                patch.object(ca.lib, "_draw_v") as vertical:
            ca.lib.draw_region(Mock(), Mock(), (0, 0, 40, 180), "繁體中文", sa.sx.tl_suffix("zh-TW"))
            vertical.assert_called_once()

    def test_stale_subtitle_manifest_rejected_before_writing_first_file(self):
        entries = [sa.sx.extract(str(folder))[1][0] for folder in (self.a, self.b)]
        for metadata in ({}, {"src": str(self.b)}, {"src": str(self.a)}):
            self.manifest("A_subs.json", files=entries, **metadata)
            with self.assertRaises(SystemExit):
                self.invoke(sa)
        self.assertFalse(list(self.root.glob("*/*.zh.srt")))

    def test_comic_requires_its_own_source_and_pages(self):
        pages = [{"kind": "file", "ref": str(self.b / "p.png"), "regions": []}]
        self.manifest("B_comic.json", src=str(self.b), pages=pages)
        self.assertIsNone(ca.find_sidecar(str(self.tr)))
        with self.assertRaises(SystemExit):
            self.invoke(ca)
        for folder in (self.b, self.a):
            self.manifest("A_comic.json", src=str(folder), pages=pages)
            with self.assertRaisesRegex(SystemExit, "mismatch|outside project"):
                self.invoke(ca)
        self.assertFalse(list(self.root.glob("*.zh")))

    def pipe(self, sl="en", tl="zh-CN"):
        work = self.app._translation_workdir(sl, tl)
        return mt_gui.Pipe(self.app.src_file, work, sl, tl, threading.Event(),
                           Mock(), Mock(), auto_names=False, api_type="openai",
                           endpoint="https://example.invalid")

    def test_cache_isolated_but_resume_works(self):
        p = self.pipe()
        p.clean()
        p._save({"Hello.": "你好。"})
        self.assertEqual(self.pipe().clean()[0]["Hello."], "你好。")
        self.assertEqual(self.pipe(tl="ja").clean()[0]["Hello."], "")
        self.assertEqual(self.pipe(sl="auto").clean()[0]["Hello."], "")
        self.app.game_path = str(self.b)
        self.assertEqual(self.pipe().clean()[0]["Hello."], "")

    def test_export_uses_completed_task_language_even_if_selection_changed(self):
        app = self.app
        app.log = Mock()
        app._run_engine_script = Mock()
        app.video_mode = Mock(get=Mock(return_value="hard"))
        app.out_file = str(self.tr)
        app.output_languages = ("en", "ja")
        app._languages = Mock(return_value=("auto", "zh-CN"))
        for script in ("engines/subtitle_apply.py", "engines/comic_apply.py"):
            app._run_applier(str(self.a), str(self.tr), script)
            self.assertEqual(app._run_engine_script.call_args.args[1][-2:], ["--target-language", "ja"])
        self.assertEqual(sa.sx.tl_suffix("zh-CN"), "zh")
        self.assertEqual(sa.sx.tl_suffix("zh-TW"), "zh-tw")
        with self.assertRaises(SystemExit):
            sa.sx.tl_suffix("../bad")

    def test_no_keys_for_builtin_service_or_invalid_post(self):
        opener = Mock()
        for endpoint in ("", mt_config.DEFAULT_ENDPOINT, "https://example.invalid/{q}"):
            with self.assertRaises(mt_config.ApiError):
                mt_config.translate_once("Hi", "en", "ja", endpoint, "fixture", api_type="openai", opener=opener)
            with self.assertRaises(mt_config.ApiError):
                mt_config.translate_batch_openai(["Hi"], "en", "ja", endpoint, api_key="fixture", opener=opener)
        opener.assert_not_called()
        pipe = mt_gui.Pipe("", "", "en", "ja", threading.Event(), Mock(), Mock(), api_key="fixture")
        self.assertFalse(pipe.headers)
        self.assertIsNone(pipe.api_key)
        with patch("urllib.request.urlopen") as http:
            http.return_value.__enter__.return_value.read.return_value = b'["Hello"]'
            mt_config.translate_once("Hi","en","ja",api_key="fixture",api_header="X-Token")
            self.assertEqual(http.call_args.args[0].headers, {})

    def test_default_and_disabled_setting_do_not_forward_text(self):
        for env in ({}, {"MT_FALLBACK": "0"}):
            with patch.object(mt_config, "load_env", return_value=env), \
                    patch.object(mt_config, "translate_once",
                                 side_effect=mt_config.ApiError("skip", "declined")) as send:
                self.assertEqual(self.pipe().mt_one("Hello."), "")
                self.assertEqual(send.call_count, 1)
                self.assertEqual(send.call_args.kwargs["endpoint"], "https://example.invalid")


if __name__ == "__main__":
    unittest.main(verbosity=2)
