# -*- coding: utf-8 -*-
"""兴趣标签 / 站点推荐 自测（合成素材，中性内容，不弹窗口）
====================================================================
  1. 规则词表：规范化、存取往返、损坏文件兜底
  2. 自动标签：名称一次即中、正文两次才算、类型限定、手动标签不被覆盖、旧记录补标签
  3. 兴趣画像：分类、排序、类型筛选、按行取作品
  4. 素材库：只读扫描与类型判定、本地推荐排序与排除已入库
  5. 候选词挖掘：素材名（中日文片段 + 拉丁整词）、正文片假名、噪声过滤
  6. 站点推荐：检索链接（楼层 / 类型 / 成人开关）、结果页解析（合成页面）、
     合并去重与单项失败隔离、本地缓存与过期
  7. 联网实弹（可选）：全年龄楼层 + 中性检索词，解析出真实条目；离线则 SKIP
运行：python tests/_test_interest.py
"""
import json, os, re, shutil, sys, io, tempfile, time, unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import mt_config
import interest
import catalog

FAILS = []
def check(name, cond, info=""):
    print(("✓ " if cond else "✗ ") + name + (f"  {info}" if info and not cond else ""))
    if not cond:
        FAILS.append(name)

tmp = tempfile.mkdtemp(prefix="interest_")

# ========== 1) 规则词表 ==========
rule = interest.normalize_rule({"tag": " 迷宫 ", "keywords": ["迷宫", "Labyrinth", "迷宫", " "],
                                "kinds": ["game", "bogus"]})
check("规则：标签去空白、关键词小写去重、类型过滤",
      rule == {"tag": "迷宫", "keywords": ["迷宫", "labyrinth"], "search": "迷宫", "kinds": ["game"]},
      str(rule))
check("规则：检索词缺省取标签", interest.normalize_rule({"tag": "A", "search": " B "})["search"] == "B")
path = os.path.join(tmp, "tags.json")
interest.save_rules([rule, {"tag": "", "keywords": ["x"]}], path)
loaded = interest.load_rules(path)
check("词表：存取往返、空标签丢弃", loaded == [rule], str(loaded))
open(path, "w", encoding="utf-8").write("{broken")
check("词表：损坏文件 → []", interest.load_rules(path) == [])
check("词表：文件缺失 → []", interest.load_rules(os.path.join(tmp, "none.json")) == [])

# ========== 2) 自动标签 ==========
RULES = [
    {"tag": "迷宫", "keywords": ["迷宫", "labyrinth"]},
    {"tag": "航海", "keywords": ["航海"]},
    {"tag": "仅漫画", "keywords": ["气泡"], "kinds": ["comic"]},
]
check("匹配：名称一次即中", interest.match_rules(RULES, "迷宫物语") == {"迷宫": 5})
check("匹配：正文一次不算", interest.match_rules(RULES, "别的东西", "这里提到迷宫一次。") == {})
check("匹配：正文两次才算", interest.match_rules(RULES, "别的东西", "迷宫。又是迷宫。") == {"迷宫": 2})
check("匹配：不分大小写", interest.match_rules(RULES, "LABYRINTH TALE") == {"迷宫": 5})
check("匹配：类型限定（漫画规则不用于游戏）",
      interest.match_rules(RULES, "气泡之国", kind="game") == {}
      and interest.match_rules(RULES, "气泡之国", kind="comic") == {"仅漫画": 5})
check("匹配：无规则 / 无关键词 → {}", interest.match_rules([], "x") == {}
      and interest.match_rules([{"tag": "t", "keywords": []}], "x") == {})

for engine, p, want in (("kirikiri", "", "game"), ("comic", "", "comic"), ("subtitle", "", "video"),
                        ("", "", "text"), ("media", "a.mp4", "video"), ("media", "a.mp3", "audio"),
                        ("media", "a.wav", "audio"), ("media", "a.mkv", "video")):
    check(f"类型：{engine or '无引擎'} + {os.path.basename(p) or '目录'} → {want}",
          interest.kind_of(engine, p) == want, interest.kind_of(engine, p))
mixed = os.path.join(tmp, "mixed"); os.makedirs(os.path.join(mixed, "Season 01"))
open(os.path.join(mixed, "Season 01", "ep1.mkv"), "wb").close()
check("类型：含视频的目录 → video", interest.kind_of("media", mixed) == "video")
audio_dir = os.path.join(tmp, "songs"); os.makedirs(audio_dir)
open(os.path.join(audio_dir, "01.flac"), "wb").close()
check("类型：只有音频的目录 → audio", interest.kind_of("media", audio_dir) == "audio")

out = os.path.join(tmp, "work_translated.json")
json.dump({"欢迎来到迷宫。": "欢迎来到迷宫。", "迷宫的出口在哪里？": "迷宫的出口在哪里？"},
          open(out, "w", encoding="utf-8"), ensure_ascii=False)
entry = {"name": "星空物语", "engine": "kirikiri", "output": out, "tags": {"旧规则": "auto", "手加": "manual"}}
check("重算：自动标签更新、手动标签保留",
      interest.retag(entry, RULES) and entry["tags"] == {"手加": "manual", "迷宫": "auto"}, str(entry["tags"]))
check("重算：没有变化时返回 False", interest.retag(entry, RULES) is False)
entry["tags"]["迷宫"] = "off"                        # 用户移除过的自动标签
check("重算：被移除的标签不回加，手动标签仍在",
      interest.retag(entry, RULES) is False and entry["tags"] == {"手加": "manual", "迷宫": "off"}
      and interest.active_tags(entry) == {"手加": "manual"}, str(entry["tags"]))
check("画像 / 取作品：被移除的标签不计入",
      "迷宫" not in {r["tag"] for r in interest.profile([entry])}
      and interest.works_with([entry], {"category": "content", "tag": "迷宫"}) == [])
fresh = {"name": "无类型", "engine": "renpy"}
check("重算：顺手补齐类型", interest.retag(fresh, RULES) and fresh["kind"] == "game")
check("原文：译文文件缺失 → 空串", interest.entry_text({"output": os.path.join(tmp, "nope.json")}) == "")
bad = os.path.join(tmp, "bad.json")
open(bad, "w").write("{")
check("原文：译文文件损坏 → 空串", interest.entry_text({"output": bad}) == "")

old = [{"name": "航海日记", "engine": "rpg_mvmz", "game_path": ""},
       {"name": "无名", "engine": None}]
filled, changed = interest.retag_library(old, RULES)
check("旧记录：补齐类型并自动补标签",
      filled == 2 and changed == 2 and old[0]["kind"] == "game" and old[0]["tags"] == {"航海": "auto"}
      and old[1]["kind"] == "text" and old[1]["tags"] == {}, str(old))
filled, changed = interest.retag_library(old, RULES)
check("旧记录：再跑一遍不重复计数", filled == 0 and changed == 0)

# ========== 3) 兴趣画像 ==========
lib = [
    {"name": "迷宫物语", "engine": "kirikiri", "engine_name": "Kirikiri", "kind": "game",
     "sl": "ja", "tl": "zh-CN", "tags": {"迷宫": "auto"}, "translated_at": "2026-11-01 10:00"},
    {"name": "迷宫王冠", "engine": "renpy", "engine_name": "Ren'Py", "kind": "game",
     "sl": "ja", "tl": "zh-CN", "tags": {"迷宫": "manual", "王冠": "manual"}, "translated_at": "2026-11-20 10:00"},
    {"name": "第1卷", "engine": "comic", "engine_name": "Comics", "kind": "comic",
     "sl": "ja", "tl": "zh-CN", "tags": {}, "translated_at": "2026-11-25 10:00"},
]
rows = interest.profile(lib)
maze = next(r for r in rows if (r["category"], r["tag"]) == ("content", "迷宫"))
check("画像：同一标签的作品数与最近使用时间", maze["count"] == 2 and maze["last"] == "2026-11-20 10:00", str(maze))
check("画像：出现最多的排最前（语言 3 部）", (rows[0]["category"], rows[0]["tag"], rows[0]["count"])
      == ("lang", "ja→zh-CN", 3), str(rows[:3]))
check("画像：类型 / 语言 / 引擎各有其类",
      {(r["category"], r["tag"]) for r in rows} >= {("kind", "comic"), ("lang", "ja→zh-CN"),
                                                     ("engine", "Kirikiri")}, str(rows))
check("画像：类型筛选只看该类型", {r["tag"] for r in interest.profile(lib, kind="comic")}
      == {"comic", "ja→zh-CN", "Comics"})
labelled = interest.profile(lib, label=lambda c, t: f"<{c}:{t}>")
check("画像：label 回调生成界面文字", all(r["label"].startswith("<") for r in labelled))
check("按行取作品：内容标签", [e["name"] for e in interest.works_with(lib, maze)] == ["迷宫物语", "迷宫王冠"])
comic_row = next(r for r in rows if (r["category"], r["tag"]) == ("kind", "comic"))
check("按行取作品：类型行", [e["name"] for e in interest.works_with(lib, comic_row)] == ["第1卷"])

# ========== 4) 素材库与本地推荐 ==========
shelf = os.path.join(tmp, "shelf")
os.makedirs(os.path.join(shelf, "game", "data"))
open(os.path.join(shelf, "game", "data", "Map001.json"), "w").write("{}")
os.makedirs(os.path.join(shelf, "comic"))
for i in range(4):
    open(os.path.join(shelf, "comic", f"p{i}.png"), "wb").close()
os.makedirs(os.path.join(shelf, "show"))
open(os.path.join(shelf, "show", "ep1.mkv"), "wb").close()
os.makedirs(os.path.join(shelf, "empty"))
for name in ("clip.mp4", "song.mp3", "vol1.cbz", "ep.srt", "notes.txt"):
    open(os.path.join(shelf, name), "wb").close()
items = interest.scan_shelf(shelf)
got = {os.path.basename(i["path"]): i["kind"] for i in items}
check("扫描：各类素材与类型", got == {"game": "game", "comic": "comic", "show": "video",
                                   "clip.mp4": "video", "song.mp3": "audio", "vol1.cbz": "comic",
                                   "ep.srt": "video"}, str(got))
check("扫描：识别不了的目录 / 文件不列", "empty" not in got and "notes.txt" not in got)
check("扫描：目录不存在 → []", interest.scan_shelf(os.path.join(tmp, "nope")) == [])
game_item = next(i for i in items if i["name"] == "game")
check("扫描：只读（目录内容不变）", os.listdir(os.path.join(shelf, "game")) == ["data"]
      and os.listdir(os.path.join(shelf, "game", "data")) == ["Map001.json"])

names = {"迷宫物语": "game", "星空航海者": "game", "航海日记": "game", "别的": "video"}
flat = [{"path": os.path.join(shelf, n), "name": n, "kind": k, "engine": ""} for n, k in names.items()]
entries = [{"name": "航海日记", "game_path": os.path.join(shelf, "别的"), "tags": {}}]
recs = interest.recommend_local(flat, entries, RULES, {"迷宫": 5, "航海": 2})
check("本地推荐：排除已入库（按名称、按路径）", [r["name"] for r in recs] == ["迷宫物语", "星空航海者"],
      str([r["name"] for r in recs]))
check("本地推荐：分数 = 命中标签权重之和", [r["score"] for r in recs] == [5, 2])
check("本地推荐：类型筛选", [r["name"] for r in interest.recommend_local(flat, [], RULES, {}, kind="video")] == ["别的"])
check("本地推荐：无规则时全部 0 分但仍在列表", len(interest.recommend_local(flat, [], [], {})) == 4)

# ========== 5) 候选词挖掘 ==========
names = ["迷宫物语 [某汉化组] ver1.0", "迷宫王冠 官中版", "星空航海者", "迷宫与龙的王国",
         "Star Voyager", "Star Drifter", "航海者2 官方中文版", "zip.rar 7z.part1"]
cands = interest.mine_names(names)
check("候选：素材名里的中日文片段与拉丁整词", cands == [("迷宫", 3), ("star", 2), ("航海者", 2)], str(cands))
check("候选：短词只是等频长词的碎片时丢弃", "航海" not in dict(cands) and "海者" not in dict(cands))
check("候选：发布 / 打包用语不进候选", not any(n in t for t, _ in cands for n in ("汉化", "版", "zip", "rar")))
check("候选：出现次数门槛可调", interest.mine_names(names, min_count=3) == [("迷宫", 3)])
check("候选：素材不足 → []", interest.mine_names(["仅此一部"]) == [])
texts = ["彼女はラビリンスに入った。メッセージを表示する。", "ラビリンスの授業が始まった。アイテムを手に入れた。", "ただの授業です。"]
tc = interest.mine_texts(texts)
check("候选：正文里反复出现的片假名词", tc == [("ラビリンス", 2)], str(tc))
check("候选：停用词被滤掉时不留碎片", interest.mine_texts(["マジックを使う。", "マジックを唱える。"]) == [],
      str(interest.mine_texts(["マジックを使う。", "マジックを唱える。"])))
check("候选：片假名只收 3 个假名以上", interest.mine_texts(["ab", "ab"]) == [])
check("候选：正文停用词可追加", interest.mine_texts(texts, stop=["ラビリンス"]) == [])

# ========== 6) 站点推荐 ==========
check("检索词：清掉破坏路径的字符", catalog.clean_term(" a/b?c&d%e\\f ") == "a b c d e f")
check("检索词：空 → 空串", catalog.clean_term("  /// ") == "")
url = catalog.search_url("game", "迷宫", order="sales")
check("链接：默认全年龄楼层 + 游戏分类 + 排序", url == ("https://www.dlsite.com/home/fsr/=/keyword/"
      "%E8%BF%B7%E5%AE%AB/work_type_category/game/order/sales/page/1"), url)
url = catalog.search_url("comic", "迷宫", adult=True)
check("链接：成人开关切换楼层", url.startswith("https://www.dlsite.com/maniax/fsr/=/keyword/")
      and "work_type_category/comic" in url, url)
check("链接：视频默认 YouTube（成人开关无关）",
      catalog.search_url("video", "a b")
      == "https://www.youtube.com/results?search_query=a%20b"
      and catalog.search_url("video", "a b", adult=True)
      == "https://www.youtube.com/results?search_query=a%20b")
check("链接：视频可指定 Bilibili", catalog.search_url("video", "a b", site="bilibili")
      == "https://search.bilibili.com/all?keyword=a%20b")
check("链接：FANZA 需显式选择 + 成人开关",
      catalog.search_url("video", "a b", adult=True, site="fanza")
      == "https://video.dmm.co.jp/av/list/?keyword=a%20b"
      and catalog.search_url("video", "a b", site="fanza") is None)
check("链接：视频未知站点 → None", catalog.search_url("video", "a b", site="vimeo") is None)
check("链接：空检索词 → None", catalog.search_url("game", "") is None)

def item(ident, title, text=None, maker="社团A", price="495", suffix="円", stars="45", votes="89", category="パズル"):
    """一条搜索结果；text 为链接里的显示文字（缺省同 title），可带高亮标签"""
    return ('<dl class="work_img_main"><dt class="search_img work_thumb"></dt>'
            '<dd class="work_category_free_sample"><div class="work_category type_PZL">'
            f'<a href="https://www.dlsite.com/home/genre">{category}</a></div></dd>'
            '<dd class="work_name"><div class="icon_wrap"></div><div class="multiline_truncate">'
            f'<a href="https://www.dlsite.com/home/work/=/product_id/{ident}.html" title="{title}">'
            f'{text or title}</a></div></dd>'
            '<dd class="maker_name"><a href="https://www.dlsite.com/home/circle/profile/=/maker_id/RG1.html">'
            f'{maker}</a></dd><dd class="work_price_wrap"> <span class="work_price "> '
            '<span class="work_price_parts"> <span class="work_price_prefix"></span> '
            f'<span class="work_price_base">{price}</span> <span class="work_price_suffix">{suffix}</span> '
            ' </span></span></dd>'
            f'<dd class="work_rating"><div class="star_rating star_{stars} mini">({votes})</div></dd></dl>')

page = ("<html><body>"
        + item("RJ00000001", "迷宫 &amp; 王冠 序章", text="迷宫 &amp; <span class=hl>王冠</span> 序章")
        + item("RJ00000002", "第二部", maker="社団B", price="1,100", stars="40", votes="3", category="RPG")
        + '<dl class="work_img_main"><dd class="work_name"><div>没有链接的坏条目</div></dd></dl>'
        + "</body></html>")
parsed = catalog.parse_dlsite(page)
check("解析：条目数（坏条目跳过）", len(parsed) == 2, str(len(parsed)))
first, second = parsed
check("解析：标题去标签、还原实体", first["title"] == "迷宫 & 王冠 序章", first["title"])
check("解析：编号 / 链接 / 作者 / 价格", (first["id"], first["url"].rsplit("/", 2)[-2], first["maker"], first["price"])
      == ("RJ00000001", "product_id", "社团A", "495円"), str(first))
check("解析：分类 / 评分 / 评价数", (first["category"], first["rating"], first["votes"]) == ("パズル", 4.5, 89))
check("解析：第二条各字段", (second["maker"], second["price"], second["category"], second["rating"], second["votes"])
      == ("社団B", "1,100円", "RPG", 4.0, 3), str(second))
check("解析：页面结构全变 → []（调用方退化为检索链接）", catalog.parse_dlsite("<html>改版了</html>") == [])
check("解析：缺字段的条目不崩", catalog.parse_dlsite(
    '<dl class="work_img_main"><dd class="work_name"><a href="/x/product_id/RJ00000009.html">只有标题</a></dd></dl>')
    == [{"id": "RJ00000009", "title": "只有标题", "url": "/x/product_id/RJ00000009.html", "maker": "",
         "price": "", "category": "", "rating": None, "votes": None}])

calls = []
def fake_open(url):
    calls.append(url)
    if "work_category" in url:                      # 第二个分类（商业区）失败
        raise OSError("boom")
    return item("RJ0000000" + str(len(calls)), "标题" + str(len(calls)))
items, errors = catalog.fetch("game", "迷宫", adult=True, opener=fake_open)
check("抓取：成人模式两个分类各取一次（同人 + 商业）", len(calls) == 2
      and "/maniax/" in calls[0] and "work_type_category/game" in calls[0]
      and "/maniax/" in calls[1] and "work_category%5B0%5D/pc" in calls[1], "\n".join(calls))
check("抓取：单项失败不影响其余，错误随结果返回", len(items) == 1 and errors == ["OSError: boom"], str(errors))
calls.clear()
items, errors = catalog.fetch("game", "迷宫", opener=fake_open)
check("抓取：非成人模式只取同人分类", len(calls) == 1 and "/home/" in calls[0] and not errors)
items, errors = catalog.fetch("video", "x")
check("抓取：视频没有应用内列表", items == [] and errors == ["unsupported kind"])
items, errors = catalog.fetch("game", "")
check("抓取：空检索词不发请求", items == [] and errors == ["no term"])
calls.clear()
def dup_open(url):
    calls.append(url)
    return item("RJ00000077", "重复条目")
items, errors = catalog.fetch("game", "x", adult=True, opener=dup_open)
check("抓取：跨分类按编号去重", len(calls) == 2 and len(items) == 1 and errors == ["no results: work_category[0]/pc"])

cache = catalog.Cache(os.path.join(tmp, "cache.json"), ttl=100)
now = 1_000_000.0
cache.put("k1", [{"id": "a"}], now=now)
check("缓存：命中返回副本", cache.get("k1", now=now + 99) == [{"id": "a"}]
      and cache.get("k1", now=now + 99) is not cache.data["k1"]["items"])
check("缓存：过期不命中", cache.get("k1", now=now + 101) is None)
check("缓存：键不存在不命中", cache.get("nope", now=now) is None)
reloaded = catalog.Cache(os.path.join(tmp, "cache.json"), ttl=100)
check("缓存：落盘并可重新读回", reloaded.get("k1", now=now) == [{"id": "a"}])
check("缓存：时间戳损坏视为过期", catalog.Cache._age({"at": "x"}, now) == float("inf"))
reloaded.data["junk"] = "not a dict"
reloaded.put("k2", [], now=now + 1_000_000)       # 顺手清掉过期条目
check("缓存：写入时清理过期条目", set(reloaded.data) == {"k2"}, str(list(reloaded.data)))
open(os.path.join(tmp, "badcache.json"), "w").write("[1, 2")
check("缓存：损坏文件 → 空缓存", catalog.Cache(os.path.join(tmp, "badcache.json")).data == {})
calls.clear()
items, errors, hit = catalog.cached_fetch(reloaded, "game", "x", opener=fake_open)
items2, errors2, hit2 = catalog.cached_fetch(reloaded, "game", "x", opener=fake_open)
check("缓存抓取：首次联网、再次命中不再联网", hit is False and hit2 is True and len(calls) == 1
      and [i["id"] for i in items] == [i["id"] for i in items2])
calls.clear()
with unittest.mock.patch.object(catalog, "_open", fake_open):      # 不传 opener 时应在调用时才取联网函数
    catalog.fetch("game", "x")
check("抓取：省略 opener 时调用时才解析，可被替换", len(calls) == 1)

# ========== 7) 联网实弹（全年龄楼层，中性检索词；离线 SKIP）==========
try:
    live, live_errors = catalog.fetch("game", "puzzle")
except Exception as exc:                 # 离线 / DNS / 代理：不当成失败
    live, live_errors = [], [f"{type(exc).__name__}: {exc}"]
if live:
    check("实弹：全年龄楼层真实检索页解析出条目", len(live) >= 1 and bool(live[0]["title"])
          and live[0]["title"] == live[0]["title"].strip() and live[0]["id"].startswith("RJ")
          and live[0]["maker"] and live[0]["price"].endswith("円"), str({k: v for k, v in live[0].items() if k != "title"}))
    orders = {}
    for order in catalog.ORDERS:
        try:
            orders[order] = [i["id"] for i in catalog.fetch("game", "puzzle", order=order)[0][:8]]
        except Exception as exc:
            orders[order] = [f"FAIL {type(exc).__name__}"]
    check("实弹：同一检索词三种排序顺序不同", len({tuple(v) for v in orders.values()}) == 3, str(orders))
else:
    print(f"SKIP：联网实弹未执行（{live_errors[:1]}）")

shutil.rmtree(tmp, ignore_errors=True)
print()
if FAILS:
    print(f"✗ {len(FAILS)} 项失败: {FAILS}")
    sys.exit(1)
print("ALL INTEREST TESTS PASS")
