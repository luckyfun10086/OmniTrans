# -*- coding: utf-8 -*-
"""回填时按原文保留控制码和换行旁的留白，GUI 与 CLI 使用同一逻辑。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mt_config
import mt_gui


class MarkerSpacingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="marker_spacing_")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "original.json"
        self.work = self.base / "mt_work"
        self.pipe = mt_gui.Pipe(
            str(self.src), str(self.work), "ja", "zh-CN", threading.Event(),
            lambda *_: None, lambda *_: None, auto_names=False
        )
        self.color = mt_gui.stable_tok(r"\C[3]")
        self.newline = mt_gui.stable_tok("\n")
        self.name = mt_gui.stable_tok("ミライ")
        self.cases = [
            (
                "\\C[3]ミライ、図書館へ行こう！\n本を一冊借りよう。",
                f" {self.color}\u00a0{self.name} ，去图书馆吧！ {self.newline}  借一本书吧。",
                "\\C[3]未来，去图书馆吧！\n借一本书吧。",
            ),
            (
                "\\C[3]最初  \\C[3]\t次の行。\n  その下\\C[3]　",
                f"{self.color} 开头 {self.color} 下一行。{self.newline}其下 {self.color}",
                "\\C[3]开头  \\C[3]\t下一行。\n  其下\\C[3]　",
            ),
            (
                "\\C[3] \t\\C[3]\n\nもう一行。",
                f"{self.color} {self.color}\t{self.newline} {self.newline}  又一行。",
                "\\C[3] \t\\C[3]\n\n又一行。",
            ),
            (
                "Open\\C[3]RPG 2 Collection",
                f"打开 {self.color} RPG 2 Collection",
                "打开\\C[3]RPG 2 Collection",
            ),
        ]
        self.src.write_text(json.dumps({original: "" for original, _, _ in self.cases},
                                       ensure_ascii=False), encoding="utf-8")
        (self.base / "names.txt").write_text("ミライ=未来\n", encoding="utf-8")

    def prepare(self):
        masked, tokens = self.pipe.clean()
        self.assertEqual(len(masked), len(self.cases))
        return dict(zip(masked, (translated for _, translated, _ in self.cases))), tokens

    def check_output(self, path):
        self.assertEqual(mt_config.load_loose_json(path),
                         {original: expected for original, _, expected in self.cases})

    def test_gui_pipe_preserves_source_punctuation_and_spacing(self):
        masked, tokens = self.prepare()
        path, ok, dropped = self.pipe.apply(masked, tokens, auto_seg_sweep=False)
        self.assertEqual((ok, dropped), (len(self.cases), 0))
        self.check_output(path)

    def test_cli_applies_same_normalization_to_existing_masked_values(self):
        masked, _ = self.prepare()
        mt_config.dump_json_atomic(str(self.work / "masked.json"), masked)
        for filename in ("mt_apply.py", "mt_config.py"):
            shutil.copy2(ROOT / filename, self.base / filename)
        (self.base / ".env").write_text("MT_TL=zh-CN\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", str(self.base / "mt_apply.py"), str(self.src)],
            cwd=self.base, capture_output=True, encoding="utf-8", timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.check_output(self.base / "original_translated.json")

    def test_preserves_english_target_spacing_and_skips_reordered_controls(self):
        source = f"{self.color}準備"
        translation = f"{self.color} Ready"
        tokens = {self.color: r"\C[3]", self.newline: "\n"}
        self.assertEqual(mt_config.restore_masked_translation(source, translation, tokens, {}, "en"),
                         r"\C[3] Ready")
        source = f"一{self.color}二{self.newline}三"
        reordered = f"甲 {self.newline} 乙 {self.color} 丙"
        self.assertEqual(mt_config.restore_masked_translation(source, reordered, tokens, {}, "zh-CN"),
                         "甲 \n 乙 \\C[3] 丙")


if __name__ == "__main__":
    unittest.main()
