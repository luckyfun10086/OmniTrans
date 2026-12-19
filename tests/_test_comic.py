# -*- coding: utf-8 -*-
"""漫画引擎测试（离线：伪造 OCR 引擎，不安装 rapidocr；渲染用真实 Pillow）
覆盖：气泡级聚类（同气泡竖列合并/阅读序拼接、跨气泡不合并、符号过滤）→
嵌字回写（横排、黑底白字反色、竖排、未翻译回退、圆角填充）→
文件夹与 CBZ 两路输出 → 原文件一字节不动
运行：python tests/_test_comic.py
"""
import os, sys, io, json, zipfile, hashlib, importlib.util, tempfile, shutil
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    from PIL import Image, ImageDraw
except ImportError:
    print("SKIP: Pillow 未安装（渲染测试需要）")
    sys.exit(0)

def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "engines", f"{name}.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

cl = load("comic_lib")
ce = load("comic_extract")
ca = load("comic_apply")
import mt_config

if cl.find_font(20) is None:
    print("SKIP: 系统未找到 CJK 字体（可用 .env MT_FONT 指定后重跑）")
    sys.exit(0)

# ---------- 造测试页 ----------
tmp = tempfile.mkdtemp(prefix="comic_")

def make_page(path, boxes):
    """白底页；boxes 画黑色描边圈（模拟气泡边框，内部留白供嵌字）"""
    img = Image.new("RGB", (400, 600), (255, 255, 255))
    d = ImageDraw.Draw(img)
    for b in boxes:
        d.rectangle(b, outline=(20, 20, 20), width=6)
    img.save(path, "PNG")
    return open(path, "rb").read()

p1_bytes = make_page(os.path.join(tmp, "page1.png"), [(50, 80, 350, 220)])
p2_bytes = make_page(os.path.join(tmp, "page2.png"), [(300, 50, 360, 550)])
p3_bytes = make_page(os.path.join(tmp, "page3.png"), [(280, 100, 395, 500)])

def R(x1, y1, x2, y2, t, conf=0.99):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]], t, conf

MAP = {
    p1_bytes: [R(50, 80, 350, 220, "Hello there."),
               R(200, 300, 380, 360, "Goodbye."),
               R(10, 560, 60, 590, "♪", 0.9)],          # 纯符号：不送翻不动
    p2_bytes: [R(300, 50, 360, 550, "縦書きテスト"),
               R(50, 80, 250, 220, "Hello there.")],     # 与左侧气泡隔 50px：不合并
    p3_bytes: [R(280, 100, 330, 500, "左列"),
               R(345, 100, 395, 500, "右列")],           # 同气泡相邻竖列：必须合并
}

class FakeOCR:
    def __call__(self, target):
        key = target if isinstance(target, bytes) else open(target, "rb").read()
        return MAP.get(key, []), []
    def close(self):
        pass

ce.lib._OCR = FakeOCR()      # 注入 comic_extract 实际使用的 comic_lib 实例，不 import rapidocr

# ---------- 单元：限制 ONNX 会话线程，并复用实例 ----------
rapid = Mock(return_value=FakeOCR())
with patch.object(ce.lib, "_OCR", None), patch.dict(sys.modules, {
    "rapidocr_onnxruntime": SimpleNamespace(RapidOCR=rapid),
}):
    assert ce.lib.get_ocr() is ce.lib.get_ocr()
assert rapid.call_count == 1
assert rapid.call_args.kwargs["intra_op_num_threads"] in (1, 2)
assert rapid.call_args.kwargs["inter_op_num_threads"] == 1
print("识别线程 ✓  RapidOCR 使用受限线程与进程内缓存")

# ---------- 单元：分块检测触发（高分页 1 整页 + 2 竖切，小图只跑整页） ----------
calls = {"n": 0}
class CountOCR(FakeOCR):
    def __call__(self, target):
        calls["n"] += 1
        return [], []
_Countlib = ce.lib
_prev = _Countlib._OCR
_Countlib._OCR = CountOCR()
try:
    small = Image.new("RGB", (800, 1000), (255, 255, 255))
    sb = io.BytesIO(); small.save(sb, "PNG")
    calls["n"] = 0
    _Countlib.ocr_regions(sb.getvalue())
    assert calls["n"] == 1, calls["n"]                  # 小图不分块
    big = Image.new("RGB", (1400, 2000), (255, 255, 255))
    bb = io.BytesIO(); big.save(bb, "PNG")
    calls["n"] = 0
    _Countlib.ocr_regions(bb.getvalue())
    assert calls["n"] == 3, calls["n"]                  # 整页 + 竖切两块
    print("分块检测 ✓  高分页触发整页+竖切双跑（小图只跑整页）")
finally:
    _Countlib._OCR = _prev

# ---------- 单元：白色气泡补扫（几何 + 验证逻辑） ----------
synth = Image.new("RGB", (600, 800), (120, 120, 120))       # 灰底=画面
d2 = ImageDraw.Draw(synth)
d2.ellipse((50, 60, 300, 320), fill=(250, 250, 250))        # 白气泡
f30 = cl.find_font(30) or cl.find_font(20)
d2.text((100, 130), "こんにちは", font=f30, fill=(0, 0, 0))
d2.text((100, 190), "せかいです", font=f30, fill=(0, 0, 0))
boxes = cl.find_bubbles(synth)
assert any(40 <= b[0] <= 70 and 50 <= b[1] <= 90 and 290 <= b[2] <= 320 for b in boxes), boxes

class MocrSeq:                                              # 按调用次序返回预设读数
    def __init__(self, reads):
        self.reads, self.i = list(reads), 0
    def __call__(self, crop):
        r = self.reads[min(self.i, len(self.reads) - 1)]
        self.i += 1
        return r

bb = (50, 60, 300, 320)
assert cl.verify_blob(MocrSeq(["こんにちは世界", "こんにちは世界"]), synth, bb) == "こんにちは世界"
assert cl.verify_blob(MocrSeq(["そういうことで、", "そして、"]), synth, bb) is None   # 幻觉短语
assert cl.verify_blob(MocrSeq(["本日は晴天なり", "ぜんぜん違う"]), synth, bb) is None  # 双读不一致
print("气泡补扫 ✓  白色连通域命中 / 双读一致收 / 幻觉·不一致拒")

# ---------- 单元：日文复读补回假名，保留框坐标及非日文内容 ----------
mixed_regions = [{"box": [20, 20, 320, 70], "text": "書館会"},
                 {"box": [20, 120, 320, 170], "text": "ROOM 3"}]
mocr = Mock(return_value="図書館で会いましょう")
with patch.object(cl, "get_mocr", return_value=mocr):
    enhanced = cl.enhance_with_mocr(mixed_regions, p1_bytes)
assert enhanced == [{"box": mixed_regions[0]["box"], "text": "図書館で会いましょう"}, mixed_regions[1]]
assert mocr.call_count == 1
assert mixed_regions[0]["text"] == "書館会"
with patch.object(cl, "mocr_available", return_value=True):
    with patch.object(mt_config, "load_env", return_value={"MT_SL": "ja"}):
        assert cl.hybrid_enabled()
    with patch.object(mt_config, "load_env", return_value={"MT_SL": "en"}):
        assert not cl.hybrid_enabled()
        assert cl.hybrid_enabled("ja-JP")
    with patch.object(mt_config, "load_env", return_value={"MT_SL": "ja", "MT_COMIC_OCR": "rapid"}):
        assert not cl.hybrid_enabled()
print("日文复读 ✓  补回假名，保留位置与非日文文字")

# ---------- ① 单元：聚类规则 ----------
two_cols = cl.cluster_regions([{"box": [300, 100, 350, 500], "text": "左列"},
                               {"box": [365, 100, 415, 500], "text": "右列"}])
assert len(two_cols) == 1 and two_cols[0]["text"] == "右列左列" \
       and two_cols[0]["box"] == [300, 100, 415, 500], two_cols
far = cl.cluster_regions([{"box": [50, 80, 350, 220], "text": "A"},
                          {"box": [300, 50, 360, 550], "text": "B"}])
# x 有交叠且 y 有交叠 → 重叠合并？(50..350)x(300..360) 与 (80..220)x(50..550)：实测重叠
# 设计上重叠即视为同一目标——这里改用真正分离的对来验证不合并：
far = cl.cluster_regions([{"box": [50, 80, 250, 220], "text": "A"},
                          {"box": [300, 50, 360, 550], "text": "B"}])
assert len(far) == 2, far
stacked_bubbles = cl.cluster_regions([{"box": [100, 50, 300, 400], "text": "上"},
                                      {"box": [100, 430, 300, 780], "text": "下"}])
assert len(stacked_bubbles) == 2, "上下两只气泡不能被并成一只"
print("聚类规则 ✓  同气泡竖列合并（右→左拼接）/ 分离气泡不合并 / 上下气泡不合并")

# ---------- 单元：文本清洗 ----------
assert cl.clean_source("では．．．") == "では……"
assert cl.clean_source("前．．。後") == "前……後"
assert cl.clean_target("「你好……。」") == "你好"
assert cl.clean_target("……开始") == "开始"
assert cl.clean_target("真的吗？！") == "真的吗？！"
assert cl.clean_target("『最高』……") == "最高"
# 历史污染修复：谷歌端点改版后旧解析产生的 \"['译文','ja']\" 形态
assert mt_config.repair_value("['你好呀。', 'ja']") == "你好呀。"
assert mt_config.repair_value("正常译文") == "正常译文"
assert mt_config.repair_value("[音乐]") == "[音乐]"          # 无引号形态不误伤
assert cl.clean_target(mt_config.repair_value("['「测试」', 'zh-CN']")) == "测试"
print("文本清洗 ✓  省略号归一 / 引号句读剥除 / 语气符保留 / 污染值修复")

# ---------- 单元：竖排渲染不越框 ----------
paper = (245, 239, 228)
bold = Image.new("RGB", (240, 128), paper)
bold_draw = ImageDraw.Draw(bold)
bold_box = (24, 36, 215, 88)
bold_draw.rectangle(bold_box, outline=(12, 30, 40), width=5)
assert cl.is_bubble_area(bold, bold_box)
assert cl.border_color(bold, bold_box) == paper
assert cl.draw_region(bold_draw, bold, bold_box, "图书馆见", "zh")
assert bold.getpixel((28, 40)) == paper
print("嵌字底色 ✓  紧贴粗体文字的 OCR 框保持浅色纸底")

img = Image.new("RGB", (600, 600), (255, 255, 255))
d = ImageDraw.Draw(img)
box = (100, 50, 180, 550)      # 窄高框
assert cl.draw_region(d, img, box, "这是一句用来测试排版边界的中文译文", "zh")
px = img.load()
ins_cnt = out_cnt = 0
for x in range(0, 600, 2):
    for y in range(0, 600, 2):
        if max(px[x, y]) >= 128:
            continue
        if 100 - 6 <= x <= 180 + 6 and 50 - 6 <= y <= 550 + 6:
            ins_cnt += 1
        else:
            out_cnt += 1
assert out_cnt == 0 and ins_cnt > 20, (ins_cnt, out_cnt)
print("排版边界 ✓  竖排文字全部落在气泡框内（±6px 描边余量）")

# ---------- ② 文件夹流：提取（聚类后） ----------
comic = os.path.join(tmp, "MyComic")
os.makedirs(comic)
open(os.path.join(comic, "page1.png"), "wb").write(p1_bytes)
open(os.path.join(comic, "page2.png"), "wb").write(p2_bytes)
open(os.path.join(comic, "page3.png"), "wb").write(p3_bytes)

_old_base, _old_env = mt_config.base_dir, mt_config.load_env
mt_config.base_dir = lambda: tmp
mt_config.load_env = lambda: {"MT_TL": "zh-CN", "MT_SL": "auto", "MT_COMIC_OCR": "rapid"}
try:
    # 模拟可选模型已安装但 Windows DLL 无法载入，之后的页也应保留通用 OCR 结果。
    log = io.StringIO()
    with patch.object(ce.lib, "hybrid_enabled", return_value=True), \
         patch.object(ce.lib, "get_mocr", side_effect=OSError("无法加载 DLL")) as load_model, \
         redirect_stdout(log):
        fallback, pages = ce.extract(comic)
    assert len(pages) == 3
    assert set(fallback) == {"Hello there.", "Goodbye.", "縦書きテスト", "右列左列"}
    assert load_model.call_count == 1
    assert log.getvalue().count("本次继续使用 RapidOCR") == 1
    print("模型降级 ✓  Manga OCR 加载失败只提示一次，保留所有 RapidOCR 页面")

    sys.argv = ["comic_extract.py", comic]
    with patch.object(ce.lib, "ocr_regions", side_effect=RuntimeError("ONNX 内存不足")):
        try:
            ce.main()
        except SystemExit as exc:
            assert "所有漫画页 OCR 均失败" in str(exc)
        else:
            raise AssertionError("全部 OCR 失败时不应生成空提取结果")
    assert not os.path.exists(os.path.join(tmp, "MyComic_extracted.json"))
    print("页面错误 ✓  全部 OCR 失败时提示错误且不生成空提取结果")

    with patch.object(ce.lib, "hybrid_enabled", wraps=ce.lib.hybrid_enabled) as select_ocr:
        sys.argv += ["--source-language", "ja"]
        ce.main()
        select_ocr.assert_called_once_with("ja")
    out = json.load(open(os.path.join(tmp, "MyComic_extracted.json"), encoding="utf-8"))
    assert set(out) == {"Hello there.", "Goodbye.", "縦書きテスト", "右列左列"}, set(out)
    side = json.load(open(os.path.join(tmp, "MyComic_comic.json"), encoding="utf-8"))
    assert len(side["pages"]) == 3
    assert [len(p["regions"]) for p in side["pages"]] == [2, 2, 1]  # ♪ 滤掉 / 双列并一
    print("提取 ✓  4 条气泡级词条（双列合并成整句、跨气泡不合并、符号未送翻）")

    # ---------- ③ 嵌字回写 ----------
    tr = {"Hello there.": "你好呀。", "縦書きテスト": "竖排测试文字",
          "右列左列": "竖排合并测试"}                    # Goodbye. 不翻 → 原文重绘
    trfile = os.path.join(tmp, "MyComic_extracted_translated.json")
    json.dump(tr, open(trfile, "w", encoding="utf-8"), ensure_ascii=False)
    h1 = hashlib.md5(open(os.path.join(comic, "page1.png"), "rb").read()).hexdigest()

    sys.argv = ["comic_apply.py", comic, trfile]
    ca.main()

    outdir = comic + ".zh"
    for n in ("page1.png", "page2.png", "page3.png"):
        assert os.path.exists(os.path.join(outdir, n)), os.listdir(outdir)

    def count_pred(img, box, pred):
        n = 0
        for x in range(box[0], box[2], 3):
            for y in range(box[1], box[3], 3):
                if pred(img.getpixel((x, y))):
                    n += 1
        return n

    i1 = Image.open(os.path.join(outdir, "page1.png")).convert("RGB")
    assert count_pred(i1, (55, 85, 345, 215), lambda p: min(p) > 200) > 10   # 黑底白字
    assert count_pred(i1, (205, 305, 375, 355), lambda p: max(p) < 90) > 5   # 白底黑字（回退）
    i2 = Image.open(os.path.join(outdir, "page2.png")).convert("RGB")
    assert count_pred(i2, (305, 55, 355, 545), lambda p: min(p) > 200) > 10  # 竖排白字
    i3 = Image.open(os.path.join(outdir, "page3.png")).convert("RGB")
    assert count_pred(i3, (285, 105, 390, 495), lambda p: min(p) > 200) > 10  # 合并气泡竖排白字
    assert hashlib.md5(open(os.path.join(comic, "page1.png"), "rb").read()).hexdigest() == h1
    print("嵌字 ✓  黑底白字反色 / 白底黑字回退 / 竖排 / 合并气泡整句渲染 / 原图未动")

    # ---------- ④ CBZ 流 ----------
    cbz = os.path.join(tmp, "vol1.cbz")
    with zipfile.ZipFile(cbz, "w") as z:
        z.writestr("p1.png", p1_bytes)
        z.writestr("p2.png", p2_bytes)
        z.writestr("p3.png", p3_bytes)
    hz = hashlib.md5(open(cbz, "rb").read()).hexdigest()
    sys.argv = ["comic_extract.py", cbz]
    ce.main()
    outz = json.load(open(os.path.join(tmp, "vol1_extracted.json"), encoding="utf-8"))
    assert set(outz) == {"Hello there.", "Goodbye.", "縦書きテスト", "右列左列"}, set(outz)
    json.dump(tr, open(os.path.join(tmp, "vol1_extracted_translated.json"), "w",
                       encoding="utf-8"), ensure_ascii=False)
    sys.argv = ["comic_apply.py", cbz, os.path.join(tmp, "vol1_extracted_translated.json")]
    ca.main()
    outcbz = os.path.join(tmp, "vol1.zh.cbz")
    assert os.path.exists(outcbz)
    with zipfile.ZipFile(outcbz) as z:
        assert sorted(z.namelist()) == ["p1.png", "p2.png", "p3.png"], z.namelist()
        Image.open(io.BytesIO(z.read("p3.png"))).verify()
    assert hashlib.md5(open(cbz, "rb").read()).hexdigest() == hz
    with open(outcbz,"wb") as existing:
        existing.write(b"queued source")
    ca.main()
    assert open(outcbz,"rb").read() == b"queued source"
    assert zipfile.is_zipfile(os.path.join(tmp,"vol1.2.zh.cbz"))
    print("CBZ ✓  成员保持原名，输出 vol1.zh.cbz，原档案未动")
finally:
    mt_config.base_dir = _old_base
    mt_config.load_env = _old_env

shutil.rmtree(tmp, ignore_errors=True)   # Windows 下句柄释放或有延迟，容错清理
print("ALL TESTS PASS")
