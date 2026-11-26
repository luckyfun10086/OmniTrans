"""Native Tk feedback checks for the worker queue and available actions."""

import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mt_config
import mt_gui


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.storage = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="automt-feedback-")))
        stack.enter_context(patch.object(mt_config, "base_dir", return_value=str(self.storage)))
        for method in ("showinfo", "showwarning", "askyesno"):
            stack.enter_context(patch.object(mt_gui.messagebox, method, return_value=False))
        self.showerror = stack.enter_context(patch.object(mt_gui.messagebox, "showerror"))
        self.root = mt_gui.TkinterDnD.Tk() if mt_gui.HAS_DND else mt_gui.tk.Tk()
        self.addCleanup(self.close_window)
        self.app = mt_gui.App(self.root)
        self.root.update()

    def close_window(self):
        for callback in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(callback)
        self.root.destroy()

    def select_game(self):
        game = self.storage / "feedback game"
        data = game / "data"
        data.mkdir(parents=True)
        (data / "Map001.json").write_text('{"displayName": "Demo map"}', encoding="utf-8")
        self.app.on_drop(str(game))
        self.assertEqual(self.app.game_engine, "rpg_mvmz")
        return game

    def simulate_task(self, task):
        self.app.task = task
        self.app._update_actions()

    def fire(self, event, payload=None):
        self.app.q.put((event, payload))
        deadline = time.monotonic() + 2
        while self.app.task is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertIsNone(self.app.task)

    def assert_stage(self, key, palette_tone):
        self.assertIn(self.app.T(key).split("{}")[0], self.app.stage_var.get())
        self.assertEqual(str(self.app.lbl_stage.cget("foreground")), self.app.pal[palette_tone])

    def test_failed_extract_enables_retry_without_enabling_translation(self):
        self.select_game()
        self.simulate_task("extract")
        self.assertTrue(self.app.g_extract_btn.instate(["disabled"]))
        self.fire("error", "Simulated extraction failure")
        self.assert_stage("error", "err")
        self.assertTrue(self.app.stage_var.get().startswith("❌"))
        self.assertTrue(self.app.g_extract_btn.instate(["!disabled"]))
        self.assertTrue(self.app.start_btn.instate(["disabled"]))
        self.assertTrue(self.app.g_translate_btn.instate(["disabled"]))
        self.assertTrue(self.app.mtool_btn.instate(["!disabled"]))
        self.showerror.assert_called_once()

    def test_extracted_source_enables_game_and_quick_translation(self):
        self.select_game()
        source = self.storage / "feedback_extracted.json"
        source.write_text('{"Hello": ""}', encoding="utf-8")
        self.simulate_task("extract")
        self.fire("extracted", str(source))
        self.assert_stage("g_extracted", "ok")
        self.assertEqual(self.app.src_file, str(source))
        self.assertTrue(self.app.g_extract_btn.instate(["!disabled"]))
        self.assertTrue(self.app.g_translate_btn.instate(["!disabled"]))
        self.assertTrue(self.app.start_btn.instate(["!disabled"]))

    def test_cancellation_and_done_restore_quick_controls(self):
        source = self.storage / "quick.json"
        source.write_text('{"Hello": ""}', encoding="utf-8")
        self.app.on_drop(str(source))
        self.simulate_task("translate")
        self.fire("cancelled")
        self.assert_stage("cancelled", "hint")
        self.assertTrue(self.app.start_btn.instate(["!disabled"]))
        self.assertTrue(self.app.g_translate_btn.instate(["disabled"]))
        self.assertTrue(self.app.cancel_btn.instate(["disabled"]))

        output = self.storage / "quick_translated.json"
        output.write_text('{"Hello": "你好"}', encoding="utf-8")
        self.simulate_task("translate")
        self.fire("done", (str(output), 1, 0))
        self.assert_stage("done_stage", "ok")
        self.assertEqual(self.app.barvar.get(), 100)
        self.assertTrue(self.app.start_btn.instate(["!disabled"]))
        self.assertTrue(self.app.g_translate_btn.instate(["disabled"]))
        self.assertTrue(self.app.open_btn.instate(["!disabled"]))

    def test_applied_updates_the_library_and_restores_game_controls(self):
        game = self.select_game()
        output = self.storage / "feedback_translated.json"
        output.write_text('{"Hello": "你好"}', encoding="utf-8")
        self.app.library_add(str(output), 1, 0)
        self.simulate_task("apply")
        self.assertTrue(self.app.apply_btn.instate(["disabled"]))
        self.fire("applied", str(game))
        self.assert_stage("applied", "ok")
        self.assertTrue(self.app.library["games"][0]["applied"])
        for button in (self.app.apply_btn, self.app.g_extract_btn, self.app.mtool_btn):
            self.assertTrue(button.instate(["!disabled"]))
        self.showerror.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
