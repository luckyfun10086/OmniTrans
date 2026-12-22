"""Exercise real Tk queue actions and engine paths with a local translation stub."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest import main, TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mt_config
import mt_gui
import task_center as tc


class QueueTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for obj, name, value in [(sys,"executable",str(self.base/"OmniTrans.exe")),
                                 (sys,"_MEIPASS",str(ROOT)),(sys,"frozen",True)]:
            flag = patch.object(obj,name,value,create=True)
            flag.start()
            self.addCleanup(flag.stop)
        self.root = mt_gui.tk.Tk()
        self.addCleanup(self.close)
        self.app = mt_gui.App(self.root)
        self.app.nb.select(self.app._page_index("tab_tasks"))
        self.root.update()
        self.jobs = self.app.tasks
        self.assertEqual(self.jobs.journal.path.parent,self.base)
        self.rows = self.jobs.journal.rows
        self.app.key_var.set("never-store-this-fixture")
        self.app.sl_var.set("日本語")
        self.app.tl_var.set("English")

    def close(self):
        self.jobs.cancel()
        if self.app.worker:
            self.app.worker.join(timeout=4)
        for name in self.root.tk.splitlist(self.root.tk.call("after","info")):
            self.root.after_cancel(name)
        self.root.destroy()

    def wait(self, check):
        limit = time.monotonic()+12
        while not check():
            self.root.update()
            if time.monotonic()>limit:
                self.fail(str(self.rows))
            time.sleep(.015)

    def test_invalid_ai_never_sends_source_or_credentials(self):
        a = self.base/"A.json"
        a.write_text('{"こんにちは":""}',encoding="utf-8")
        self.app.type_var.set("AI · OpenAI")
        self.jobs.add([a])
        with patch("urllib.request.urlopen") as request, patch.object(self.app,"_batch_item") as execute:
            for i, address in enumerate(("", mt_config.DEFAULT_ENDPOINT, "https://example.invalid/?q={q}")):
                self.app.url_var.set(address)
                (self.jobs.start_btn if i == 0 else self.jobs.retry_btn).invoke()
                self.wait(lambda:self.rows[0]["attempts"] == i+1 and self.rows[0]["status"] == "failed")
                self.assertNotIn("never-store-this-fixture",self.jobs.journal.path.read_text(encoding="utf-8"))
            execute.assert_not_called()
            request.assert_not_called()

    def test_discard_review_can_be_cancelled_during_update_and_exit(self):
        self.app.review_dirty = 1
        with patch.object(mt_gui.messagebox, "askyesnocancel", return_value=None) as confirm:
            self.assertFalse(self.app.confirm_close(updating=True))
            self.app.request_close()
            self.assertTrue(self.root.winfo_exists())
            self.assertEqual(confirm.call_count, 2)

    def test_recovery_after_interrupted_session(self):
        self.jobs.add([self.base/"A.json"])
        self.rows[0]["status"]="working"
        self.jobs.journal.save()
        restored = tc.Journal(self.jobs.journal.path)
        self.assertEqual(restored.next()["status"],"waiting")

    def test_pause_retry_and_history(self):
        a = self.base/"A.json"
        a.write_text('{"こんにちは":""}',encoding="utf-8")
        missing = self.base/"missing.json"
        self.jobs.add([a,missing])
        entered = threading.Event()
        again = threading.Event()
        def translate(group):
            entered.set()
            again.wait(3)
            return ["Hello"]*len(group)
        with patch.object(mt_gui.Pipe,"mt_batch",side_effect=translate):
            self.jobs.start_btn.invoke()
            self.wait(entered.is_set)
            self.jobs.pause_btn.invoke()
            again.set()
            self.assertEqual(self.rows[0]["status"],"paused")
            self.assertFalse(self.jobs.gate.running.is_set())
            self.assertEqual(self.rows[1]["attempts"],0)
            self.jobs.pause_btn.invoke()
            self.wait(lambda:self.rows[1]["status"]=="failed")
            self.assertEqual(self.rows[0]["status"],"done")
            missing.write_text('{"こんにちは":""}',encoding="utf-8")
            self.jobs.retry_btn.invoke()
            self.wait(lambda:self.rows[1]["status"]=="done")
        restored = tc.Journal(self.jobs.journal.path)
        self.assertEqual([j["attempts"] for j in restored.rows],[1,2])
        self.assertNotIn("never-store-this-fixture",self.jobs.journal.path.read_text(encoding="utf-8"))
        self.assertTrue(all(Path(j["output"]).is_file() for j in restored.rows))

    def test_two_folders_same_title_and_auto_export(self):
        paths = []
        for name in ("A","B"):
            path = self.base/name/"same.srt"
            path.parent.mkdir()
            path.write_text(f"1\n00:00:00,000 --> 00:00:01,000\nこんにちは{name}\n",encoding="utf-8")
            paths.append(path)
        self.jobs.export.set(True)
        self.jobs.add(paths)
        with patch.object(mt_gui.Pipe,"mt_batch",side_effect=lambda g:["Hello"+s[-1] for s in g]):
            self.jobs.start()
            self.wait(lambda:all(j["status"] in ("done","failed") for j in self.rows))
        self.assertEqual([j["status"] for j in self.rows], ["done","done"], self.rows)
        self.assertNotEqual(self.rows[0]["output"], self.rows[1]["output"])
        for path in paths:
            self.assertIn("Hello"+path.parent.name,path.with_suffix(".en.srt").read_text(encoding="utf-8"))
        self.assertFalse((self.base/"same_subs.json").exists())

    def test_video_mode_saved_when_added(self):
        from _test_video_export import sample, tracks
        clip = self.base / "example.mp4"
        sample(clip)
        clip.with_suffix(".srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nこんにちは\n", encoding="utf-8")
        self.jobs.export.set(True)
        self.assertEqual(self.jobs.video_mode.get(), "hard")
        self.jobs.add([clip])
        self.jobs.video_mode.set("soft")
        self.jobs.add([clip])
        self.jobs.video_mode.set("external")
        with patch.object(mt_gui.Pipe, "mt_batch", return_value=["Hello"]):
            self.jobs.start()
            self.wait(lambda: all(j["status"] in ("done", "failed") for j in self.rows))
        self.assertEqual([j["status"] for j in self.rows], ["done", "done"], self.rows)
        self.assertEqual(tracks(self.rows[0]["output"]), ["h264", "aac"])
        self.assertEqual(tracks(self.rows[1]["output"]), ["h264", "aac", "srt"])

    def test_cancel_while_paused(self):
        path = self.base/"A.json"
        path.write_text('{"こんにちは":""}',encoding="utf-8")
        self.jobs.add([path])
        with patch.object(mt_gui.Pipe,"mt_batch",return_value=["Hello"]):
            self.jobs.start()
            self.jobs.pause()
            self.app.cancel_now()
            self.wait(lambda:self.rows[0]["status"]=="cancelled")
        self.assertIsNone(self.app.task)


if __name__=="__main__":
    main(verbosity=2)
