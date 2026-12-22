"""Verify the exact packaged speech worker with no Python or pip on PATH.

Run with a release ZIP and a test clip containing speech. The small model
must already be cached for the offline run. No input files are changed.
"""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from urllib.parse import urlsplit
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile


@contextmanager
def model_server():
    """Serve the four cached Whisper files only, using the Hub download protocol."""
    from huggingface_hub.constants import HF_HUB_CACHE
    model = "Systran/faster-whisper-small"
    snapshots = Path(HF_HUB_CACHE)/"models--Systran--faster-whisper-small"/"snapshots"
    names = ("vocabulary.txt", "model.bin", "config.json", "tokenizer.json")
    source = next(d for d in snapshots.iterdir() if all((d/n).is_file() for n in names))
    received = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.reply(False)

        def do_GET(self):
            self.reply(True)

        def reply(self, body):
            path = urlsplit(self.path).path
            if path.startswith("/api/models/" + model):
                data = json.dumps({"id": model, "modelId": model, "sha": source.name, "private": False,
                                   "siblings": [{"rfilename": n} for n in names], "tags": []}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if body:
                    self.wfile.write(data)
                return
            name = path.rsplit("/", 1)[-1]
            if name not in names or not path.startswith("/" + model + "/resolve/"):
                self.send_error(404)
                return
            file = source/name
            self.send_response(200)
            self.send_header("Content-Length", str(file.stat().st_size))
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("ETag", '"fixture-' + name + '"')
            self.send_header("X-Repo-Commit", source.name)
            self.end_headers()
            if body:
                received.add(name)
                with file.open("rb") as stream:
                    shutil.copyfileobj(stream, self.wfile, 1024*1024)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", received
            assert received == set(names), received
        finally:
            server.shutdown()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("portable", type=Path)
    parser.add_argument("clip", type=Path)
    parser.add_argument("--language", default="ja")
    parser.add_argument("--expect", default="図書館")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="OmniTrans-speech-") as tmp, model_server() as (url, received):
        base = Path(tmp)
        with zipfile.ZipFile(args.portable) as archive:
            exe = archive.extract("OmniTrans.exe", base)
        root = Path(os.environ["SystemRoot"])
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("HF_", "HUGGING", "PYTHON", "TRANSFORMERS", "VIRTUAL_ENV"))}
        env.update(PATH=os.pathsep.join(map(str, (root/"System32", root))), PYTHONNOUSERSITE="1",
                   HF_HOME=str(base/"new-cache"), HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                   HF_ENDPOINT=url, NO_PROXY="127.0.0.1")
        assert not shutil.which("python", path=env["PATH"])
        assert not shutil.which("pip", path=env["PATH"])
        (base/".env").write_text("MT_ASR_MODEL=small\n", encoding="utf-8")
        for output in (base, base/"mt_work"/"queue"/"test"):
            output.mkdir(parents=True, exist_ok=True)
            name = "日本語 " + output.name
            media = base / (name + args.clip.suffix)
            shutil.copyfile(args.clip, media)
            cmd = [exe, "--speech-worker", str(media), "--source-language", args.language,
                   "--target-language", "zh-CN"]
            for cached in (False, True):
                proc = subprocess.run(cmd, cwd=output, env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      encoding="utf-8", errors="replace", timeout=150)
                if proc.returncode:
                    print(proc.stdout[-1700:], flush=True)
                elif not cached:
                    print("ASR", output.name, "offline" if "HF_HUB_OFFLINE" in env else "first download",
                          sorted(received), flush=True)
                env["HF_HUB_OFFLINE"] = "1"
                assert proc.returncode == 0, proc.returncode
                assert "pip install" not in proc.stdout and "WinError 1314" not in proc.stdout
                assert ("直接复用" if cached else "加载听译模型 small") in proc.stdout
                srt = media.with_suffix(".srt").read_text(encoding="utf-8")
                assert "-->" in srt and args.expect in srt, srt
                data = json.loads((output/(name + "_extracted.json")).read_text(encoding="utf-8"))
                assert any(args.expect in line for line in data)
                assert (output/(name + "_subs.json")).is_file()
                if output != base:
                    assert not (base/(name + "_subs.json")).exists()
        print("PASS packaged ASR, queue output isolation, SRT reuse, no Python on PATH")
        if media.suffix.lower() == ".mp4":
            from _test_video_export import digest, lum, subs, tracks
            translation = output / (name + "_extracted_translated.json")
            translation.write_text(json.dumps(dict.fromkeys(data, "你好，图书馆。")), encoding="utf-8")
            assert not shutil.which("ffmpeg", path=env["PATH"])
            before = digest(media)
            for mode, suffix in (("external", ".zh.srt"), ("hard", ".zh.hard.mp4"), ("soft", ".zh.soft.mkv")):
                cmd = [exe, "--export-subtitles", str(media), str(translation),
                       "--mode", mode, "--target-language", "zh-CN"]
                proc = subprocess.run(cmd, cwd=output, env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      encoding="utf-8", errors="replace", timeout=150)
                assert proc.returncode == 0, proc.stdout[-1500:]
                result = media.with_suffix(suffix)
                assert result.is_file() and digest(media) == before, proc.stdout[-1500:]
                if mode == "external":
                    assert "你好，图书馆。" in result.read_text(encoding="utf-8")
                elif mode == "hard":
                    assert tracks(result) == ["h264", "aac"]
                    assert len(lum(result)) == len(lum(media))
                else:
                    assert tracks(result) == ["h264", "aac", "srt"]
                    assert "你好，图书馆。" in subs(result)[0][2]
                print("PASS packaged", mode, result.stat().st_size, "bytes, original intact")


if __name__ == "__main__":
    main()
