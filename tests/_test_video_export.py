"""Round trips with generated pictures and tones, never a user's media."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mt_config
from engines import subtitle_apply as apply, media_extract
from video_export import export_video


def sample(path, audio="aac", size="480x270", seconds=2):
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
           f"color=black:size={size}:rate=25"]
    if audio:
        cmd.extend(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-c:a", audio])
    subprocess.run([*cmd, "-t", str(seconds), "-c:v", "libx264", str(path)], check=True, timeout=20)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def lum(path):
    with av.open(str(path)) as c:
        return [(round(f.time * 1000), f.to_ndarray(format="gray")) for f in c.decode(video=0)]


def tracks(path):
    with av.open(str(path)) as c:
        return [s.codec_context.name for s in c.streams]


def subs(path):
    with av.open(str(path)) as c:
        sub = c.streams.subtitles[0]
        assert sub.disposition.value & 1
        return [(round(p.pts*p.time_base*1000), round(p.duration*p.time_base*1000),
                 bytes(p).decode("utf8")) for p in c.demux(sub) if p.size]


class VideoTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        base = patch.object(mt_config, "base_dir", return_value=tmp.name)
        base.start()
        self.addCleanup(base.stop)
        self.clip = self.folder / "第一 话.mp4"
        self.srt = self.clip.with_suffix(".srt")
        self.srt.write_text("1\n00:00:00,200 --> 00:00:00,840\n図書館\n\n"
                            "2\n00:00:01,000 --> 00:00:01,640\nこんにちは\n", encoding="utf-8")
        self.tr = self.folder / "第一 话_extracted_translated.json"
        self.tr.write_text(json.dumps({"図書館": "图书馆", "こんにちは": ""}), encoding="utf-8")

    def export(self, mode, source=None, **kwargs):
        with patch.object(sys, "argv", ["apply", str(source or self.clip), str(self.tr),
                                        "--mode", mode, "--target-language", "zh-CN"]):
            return [Path(p) for p in apply.main(**kwargs)]

    def test_picture_text_audio_repeated_exports(self):
        sample(self.clip)
        before = [digest(p) for p in (self.clip, self.srt, self.tr)]
        progress = []
        hard, = self.export("hard", progress=progress.append)
        self.assertEqual(hard, self.clip.with_suffix(".zh.hard.mp4"))
        self.assertEqual(tracks(hard), ["h264", "aac"])
        self.assertEqual(progress[-1], 100)
        frames = lum(hard)
        self.assertEqual(len(frames), 50)
        for t, plane in frames:
            visible = (200 <= t < 840 or 1000 <= t < 1640)
            self.assertEqual(np.count_nonzero(plane > 140) > 25, visible, t)
            self.assertLess(plane[:130].max(), 15)
        with av.open(str(hard)) as c:
            self.assertGreater(max(np.abs(f.to_ndarray()).max() for f in c.decode(audio=0)), .02)
        saved = digest(hard)
        again, = self.export("hard")
        self.assertEqual(again, self.clip.with_suffix(".2.zh.hard.mp4"))
        self.assertEqual(digest(hard), saved)
        soft, = self.export("soft")
        self.assertEqual(tracks(soft), ["h264", "aac", "srt"])
        self.assertEqual(subs(soft), [(200, 640, "图书馆"), (1000, 640, "こんにちは")])
        self.assertEqual(len(lum(soft)), 50)
        for (t, a), (t2, b) in zip(lum(self.clip), lum(soft)):
            self.assertEqual(t, t2)
            np.testing.assert_array_equal(a, b)
        external, = self.export("external")
        self.assertTrue(external.name.endswith(".zh.srt"))
        self.assertIn("图书馆", external.read_text(encoding="utf-8"))
        self.assertEqual(before, [digest(p) for p in (self.clip, self.srt, self.tr)])
        self.assertEqual(media_extract.collect_media(str(self.folder)), [str(self.clip)])

    def test_orphan_recovery_matches_both_paths(self):
        sample(self.clip, audio=None)
        manifest = self.folder / "第一 话_subs.json"
        _, entries, _ = apply.sx.extract(str(self.clip))
        self.srt.unlink()
        def save(src, entry):
            manifest.write_text(json.dumps({"src": str(src), "files": [entry]}), encoding="utf-8")
        save(self.folder / "other.mp4", entries[0])
        with self.assertRaises(SystemExit):
            self.export("hard")
        save(self.clip, dict(entries[0], file=str(self.folder / "other.srt")))
        with self.assertRaises(SystemExit):
            self.export("hard")
        for path in (self.srt, self.clip):
            save(path, entries[0])
            out, = self.export("soft")
            self.assertEqual(subs(out)[0], (200, 640, "图书馆"))
        self.assertFalse(self.srt.exists())

    def test_mixed_folder_no_audio_and_audio_only(self):
        sample(self.clip, audio=None)
        audio = self.folder/"music.wav"
        audio.touch()
        audio.with_suffix(".srt").write_bytes(self.srt.read_bytes())
        out = self.export("hard", self.folder)
        self.assertCountEqual(out, [self.clip.with_suffix(".zh.hard.mp4"), audio.with_suffix(".zh.srt")])
        self.assertEqual(tracks(self.clip.with_suffix(".zh.hard.mp4")), ["h264"])
        self.assertEqual(self.export("hard", audio), [audio.with_suffix(".2.zh.srt")])
        self.assertEqual(self.export("soft", self.srt), [self.clip.with_suffix(".zh.srt")])

    def test_portrait_pcm_overlap_and_wrapping(self):
        movie = self.clip.with_suffix(".mkv")
        sample(movie, audio="pcm_s16le", size="270x480")
        out = export_video(movie, [(500, 800, "第二句"), (200, 1200, "今天一起去图书馆吧。" * 3)])
        self.assertEqual(tracks(out), ["h264", "aac"])
        frames = lum(out)
        self.assertGreater((frames[14][1] > 120).sum(), (frames[8][1] > 120).sum())
        self.assertLess(frames[35][1].max(), 15)

    def test_cancel_and_error_leave_no_result_or_partial(self):
        sample(self.clip)
        before = list(self.folder.iterdir())
        for mode in ["hard", "soft"]:
            progress = []
            def stop():
                if progress and progress[-1] >= 30:
                    raise InterruptedError()
            with self.assertRaises(InterruptedError):
                self.export(mode, checkpoint=stop, progress=progress.append)
            with self.assertRaises(ValueError):
                export_video(self.clip, [(3000, 4000, "too late")], mode)
        self.assertCountEqual(list(self.folder.iterdir()), before)


if __name__ == "__main__":
    main(verbosity=2)
