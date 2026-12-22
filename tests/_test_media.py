# -*- coding: utf-8 -*-
"""音视频听译引擎测试（离线：伪造 Whisper 模型，不安装不下载任何东西）
覆盖：时间码格式 / 听译→SRT 写出 / 已有字幕复用绝不重听 / 产物与 sidecar 落盘 /
引擎识别优先级（游戏 > 媒体 > 字幕）"""
import io, sys, json, os, tempfile, shutil, importlib.util
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "engines", f"{name}.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

mx = load("media_extract")
sa = load("subtitle_apply")
import mt_config

# ---------- 1) 时间码 ----------
assert mx.fmt_ts(0) == "00:00:00,000"
assert mx.fmt_ts(3661.5) == "01:01:01,500"
assert mx.fmt_ts(3599.999) == "00:59:59,999"
print("时间码 ✓  时:分:秒,毫秒 进位正确")

# ---------- 2) 伪造模型 ----------
class FakeSeg:
    def __init__(self, a, b, t):
        self.start, self.end, self.text = a, b, t

class FakeInfo:
    language, language_probability, duration = "ja", 0.99, 300.0

class FakeModel:
    calls = 0
    options = []

    def transcribe(self, path, **kw):
        FakeModel.calls += 1
        FakeModel.options.append(kw)
        return iter([FakeSeg(0.0, 2.5, " こんにちは "),
                     FakeSeg(3.0, 5.0, "Hello there.")]), FakeInfo()

mx._MODEL = FakeModel()    # 注入缓存：绕过 faster_whisper 导入与模型下载

tmp = tempfile.mkdtemp()
show = os.path.join(tmp, "MyShow")
os.makedirs(os.path.join(show, "Season 01"))
open(os.path.join(show, "Season 01", "ep01.mkv"), "wb").write(b"")
open(os.path.join(show, "trailer.mp4"), "wb").write(b"")

_old_base = mt_config.base_dir
mt_config.base_dir = lambda: tmp          # 产物写进临时目录，不污染仓库
_old_env = mt_config.load_env
mt_config.load_env = lambda: {"MT_TL": "zh-CN", "MT_SL": "auto"}
try:
    sys.argv = ["media_extract.py", show]
    mx.main()

    # 听译产物：视频名.replace(扩展名,.srt)——播放器可自动加载
    s1 = os.path.join(show, "Season 01", "ep01.srt")
    s2 = os.path.join(show, "trailer.srt")
    assert os.path.exists(s1) and os.path.exists(s2), (s1, s2)
    t1 = open(s1, encoding="utf-8", newline="").read()
    assert t1 == ("1\r\n00:00:00,000 --> 00:00:02,500\r\nこんにちは\r\n\r\n"
                  "2\r\n00:00:03,000 --> 00:00:05,000\r\nHello there.\r\n\r\n"), repr(t1)
    out = json.load(open(os.path.join(tmp, "MyShow_extracted.json"), encoding="utf-8"))
    assert set(out) == {"こんにちは", "Hello there."}, out
    side = json.load(open(os.path.join(tmp, "MyShow_subs.json"), encoding="utf-8"))
    assert len(side["files"]) == 2
    assert FakeModel.options == [{"vad_filter": True}, {"vad_filter": True}]
    print(f"听译→字幕 ✓  SRT 时间码/编号/去空格/CRLF 正确，提取 {len(out)} 条，"
          f"sidecar {len(side['files'])} 文件（递归 Season 01/ 生效）")

    # ---------- 3) 已有字幕复用：模型零调用 ----------
    FakeModel.calls = 0
    reuse = os.path.join(tmp, "ReuseShow")
    os.makedirs(reuse)
    open(os.path.join(reuse, "ep02.mp4"), "wb").write(b"")
    with open(os.path.join(reuse, "ep02.srt"), "wb") as f:
        f.write("1\r\n00:00:01,000 --> 00:00:02,000\r\nHi!\r\n\r\n".encode("utf-8"))
    before = open(os.path.join(reuse, "ep02.srt"), "rb").read()
    sys.argv = ["media_extract.py", reuse]
    mx.main()
    assert FakeModel.calls == 0, "已有同名 .srt 的媒体不应触发听译"
    assert open(os.path.join(reuse, "ep02.srt"), "rb").read() == before
    out2 = json.load(open(os.path.join(tmp, "ReuseShow_extracted.json"), encoding="utf-8"))
    assert set(out2) == {"Hi!"}, out2
    print("复用 ✓  已有 .srt 的媒体零听译、原字幕一字节未动")

    # ---------- 单个视频和音频必须走各自同名字幕 ----------
    single = os.path.join(tmp, "Single")
    os.makedirs(single)
    video = os.path.join(single, "selected.mp4")
    audio = os.path.join(single, "selected_audio.wav")
    sibling = os.path.join(single, "other.srt")
    for path in (video, audio):
        with open(path, "wb") as f:
            f.write(b"fixture media, not subtitles")
    with open(sibling, "w", encoding="utf-8") as f:
        f.write("1\n00:00:01,000 --> 00:00:02,000\nAnother title.\n")

    for path in (video, audio):
        stem = os.path.splitext(path)[0]
        sys.argv = ["media_extract.py", path]
        before_calls = FakeModel.calls
        mx.main()
        assert FakeModel.calls == before_calls + 1
        assert set(mt_config.load_loose_json(os.path.join(
            tmp, os.path.basename(stem) + "_extracted.json"))) == {"こんにちは", "Hello there."}
        with open(stem + ".srt", "rb") as f:
            original = f.read()
        mx.main()
        assert FakeModel.calls == before_calls + 1

        # 即使译文目录内只有一个属于其他字幕的清单，也必须回写当前文件。
        tr_dir = os.path.join(single, os.path.basename(stem) + "_translation")
        os.makedirs(tr_dir)
        _, other_entries, _ = mx.sx.extract(sibling)
        trfile = os.path.join(tr_dir, "selected_translated.json")
        mt_config.dump_json_atomic(os.path.join(tr_dir, "selected_subs.json"), {"files": other_entries})
        mt_config.dump_json_atomic(trfile, {"こんにちは": "你好。", "Another title.": "误写。"})
        sys.argv = ["subtitle_apply.py", path, trfile]
        sa.main()
        with open(stem + ".zh.srt", encoding="utf-8") as f:
            assert "00:00:00,000 --> 00:00:02,500\n你好。" in f.read()
        with open(stem + ".srt", "rb") as f:
            assert f.read() == original
        assert not os.path.exists(os.path.join(single, "other.zh.srt"))
    print("单媒体 ✓  MP4 与 WAV 各自提取和回写同名字幕，复用无重复听译")

    # ---------- 显式源语言优先于 .env，地域标签兼容 Whisper ----------
    mt_config.load_env = lambda: {"MT_SL": "en", "MT_TL": "zh-CN"}
    for name, option, expected in (
        ("override.mp4", ["--source-language", "ja-JP"], "ja"),
        ("use_env.mp4", [], "en"),
        ("autodetect.mp4", ["--source-language", "auto"], None),
        ("regional.mp4", ["--source-language", "zh-TW"], "zh"),
    ):
        path = os.path.join(single, name)
        open(path, "wb").close()
        sys.argv = ["media_extract.py", path, *option]
        mx.main()
        options = FakeModel.options[-1]
        assert options.get("language") == expected, options
        assert options.get("vad_parameters") == (
            {"speech_pad_ms": 750} if expected == "ja" else None
        ), options
    print("源语言 ✓  显式日语/自动覆盖 .env，兼容 zh-TW 地域码")
    from unittest.mock import patch
    broken = os.path.join(single, "broken.mp4")
    open(broken, "wb").close()
    sys.argv = ["media_extract.py", broken]
    for error in ("decoder failed", ""):
        with patch.object(FakeModel, "transcribe", side_effect=RuntimeError(error) if error else None,
                          return_value=(iter([]), FakeInfo())):
            try:
                mx.main()
            except SystemExit as exc:
                assert "No usable subtitles" in str(exc) and error in str(exc), str(exc)
            else:
                raise AssertionError("Empty ASR must be retryable")
            assert not os.path.exists(os.path.splitext(broken)[0]+".srt")
    with patch.object(sys, "frozen", True, create=True), patch.object(
            FakeModel, "transcribe", side_effect=ImportError("fixture DLL failed")):
        try:
            mx.main()
        except SystemExit as exc:
            assert "pip install" not in str(exc) and "fixture DLL failed" in str(exc), str(exc)
        else:
            raise AssertionError("A broken native library should be reported")
    mx.main()
    assert os.path.getsize(os.path.splitext(broken)[0]+".srt") > 0
finally:
    mt_config.base_dir = _old_base
    mt_config.load_env = _old_env

# ---------- 4) 引擎识别优先级 ----------
def mktree(name, *paths):
    d = os.path.join(tmp, name)
    for p in paths:
        fp = os.path.join(d, p)
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        open(fp, "wb").write(b"{}" if p.endswith(".json") else b"")
    return d

d_srt = mktree("SrtOnly", "ep01.srt")
assert mt_config.detect_engine(d_srt)[0] == "subtitle"
d_mix = mktree("Mixed", "ep01.mp4", "ep01.srt")
assert mt_config.detect_engine(d_mix)[0] == "media"     # 有视频 → media（字幕会被复用）
d_game = mktree("GamePlusMovie", "data/Map001.json", "Movies/Intro.mp4")
assert mt_config.detect_engine(d_game)[0] == "rpg_mvmz" # 游戏签名永远优先
d_season = mktree("SeasonOnly", "Season 01/ep01.mkv")
assert mt_config.detect_engine(d_season)[0] == "media"  # 一层子目录也算
print("识别优先级 ✓  游戏引擎 > 媒体 > 字幕；Season 子目录命中")

# ---------- 5) 注册表：回写共用字幕链路 ----------
assert mt_config.ENGINES["media"]["applier"] == "engines/subtitle_apply.py"
assert "faster-whisper" in mt_config.ENGINES["media"]["deps"]
assert "MT_ASR_MODEL" in mt_config.ENV_KEYS
print("注册表 ✓  media 引擎与 subtitle 共用回写器，依赖/配置已登记")

shutil.rmtree(tmp)
print("ALL TESTS PASS")
