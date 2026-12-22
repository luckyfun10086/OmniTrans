import array
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from unittest import TestCase, main
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mt_config
import mt_gui
import subtitle_studio as studio


class StudioTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        patcher = patch.object(mt_config, "base_dir", return_value=tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.srt = self.base / "日本語.srt"
        self.srt.write_text("1\n00:00:00,200 --> 00:00:00,550\nはい\n\n"
                            "2\n00:00:00,700 --> 00:00:01,100\nはい\n", encoding="utf-8")

    def test_separate_repetitions_and_bilingual_roundtrip(self):
        cues = studio.load_cues(self.srt, {"はい":"好的"})
        cues[1].target = "是的"
        cues[1].start += 10
        out = self.base / "edited.vtt"
        studio.export_cues(out,cues)
        result = studio.load_cues(out)
        self.assertEqual([c.source for c in result], ["好的\nはい", "是的\nはい"])
        self.assertEqual(result[1].start, 710)
        with self.assertRaises(FileExistsError):
            studio.export_cues(self.srt,cues)
        cues[1].end = 100
        with self.assertRaises(ValueError):
            studio.export_cues(self.base/"invalid.srt", cues)
        self.assertFalse((self.base/"invalid.srt").exists())

    def test_ass_centiseconds_and_time_validation(self):
        path = self.base/"test.ass"
        path.write_text("[Events]\nDialogue: 0,0:00:02.03,0:00:04.76,Default,,0,0,0,,字幕\n",
                        encoding="utf-8")
        cue = studio.load_cues(path)[0]
        self.assertEqual((cue.start,cue.end), (2030,4760))
        with self.assertRaises(ValueError):
            studio.milliseconds("062:67")

    def test_generated_video_and_pcm_clip(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg required for generated media")
        movie = self.srt.with_suffix(".mp4")
        subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","testsrc2=size=256x144:rate=24",
                        "-f","lavfi","-i","sine=frequency=440:sample_rate=48000",
                        "-t","2","-c:v","libx264","-c:a","aac",str(movie)],check=True,timeout=20)
        frames = list(studio.frames(movie, 200, 550, (160,90)))
        self.assertGreater(len(frames),3)
        self.assertTrue(all(200<=ts<550 and image.size==(160,90) for ts,image in frames))
        self.assertNotEqual(frames[0][1].tobytes(),frames[-1][1].tobytes())
        with wave.open(BytesIO(studio.audio_clip(movie,200,550))) as audio:
            self.assertEqual(audio.getnframes(),8400)
            self.assertGreater(max(array.array("h",audio.readframes(8400))),500)
        root = mt_gui.tk.Tk()
        self.addCleanup(root.destroy)
        app = mt_gui.App(root)
        with patch.object(mt_gui.messagebox, "askyesno", return_value=False):
            app.on_drop(str(movie))
        root.update()
        with patch.object(mt_gui.messagebox, "showerror") as errors:
            app.subtitle_edit_btn.invoke()
            errors.assert_not_called()
        editor = app.subtitle_studio
        root.update()
        editor.show(0)
        until = time.monotonic()+4
        while time.monotonic()<until and not editor.canvas.find_all():
            root.update()
            time.sleep(.02)
        self.assertTrue(editor.canvas.find_all(),editor.status.get())
        editor.fields[1].insert("end","好的")
        editor.shift(100)
        editor.tree.selection_set("1")
        root.update()
        self.assertEqual(editor.cues[0].target,"好的")
        self.assertEqual(editor.cues[0].start,300)
        self.assertEqual(editor.cues[1].target,"")
        self.assertEqual(editor.export_mode.current(), 0)
        with patch.object(studio.messagebox, "showinfo") as success:
            for index, suffix in ((0, ".edited.hard.mp4"), (1, ".edited.soft.mkv")):
                editor.export_mode.current(index)
                editor.export_btn.invoke()
                until = time.monotonic()+15
                while editor.stop_export is not None and time.monotonic()<until:
                    root.update()
                    time.sleep(.02)
                self.assertIsNone(editor.stop_export)
                self.assertTrue(movie.with_suffix(suffix).exists(), editor.status.get())
                self.assertEqual(success.call_args.args[1], str(movie.with_suffix(suffix)))
                self.assertTrue(editor.dirty)
        editor.export_mode.current(2)
        with patch.object(studio.filedialog,"asksaveasfilename",return_value=str(self.base/"out.srt")):
            editor.export()
        self.assertIn("好的\nはい",(self.base/"out.srt").read_text(encoding="utf-8"))
        with patch.object(mt_gui.messagebox, "askyesno", return_value=True):
            editor.close()


if __name__ == "__main__":
    main(verbosity=2)
