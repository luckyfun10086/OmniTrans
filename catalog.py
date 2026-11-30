# -*- coding: utf-8 -*-
"""站点推荐（在线，纯文字）：检索链接 + 结果页解析 + 本地缓存
==========================================================================
- 只取文字（标题 / 作者 / 分类 / 价格 / 评分 / 链接），不抓取也不显示任何封面图
- 默认不进入成人向目录：由调用方以 adult=True 显式开启（界面上对应“我已成年”开关），
  不向站点发送任何年龄声明
- 请求只带检索词本身，不带任何本地文件名、路径或正文
- 读取的是站点检索结果页（非官方接口）：站点改版后解析不出结果，
  调用方应退化为“打开站点检索页”的链接
- 结果按（站点 / 类型 / 检索词 / 排序）缓存在本地 interest_cache.json，避免重复请求

DLsite 检索页是服务端渲染的，每条结果形如：
    <dl class="work_img_main"> …
      <dd class="work_name"> … <a href="…/product_id/RJ01647144.html">标题</a>
      <dd class="maker_name"><a …>作者 / 社团</a></dd>
      <span class="work_price_base">495</span> … </dl>
"""
import html as _html
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import mt_config

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniTrans/1.0 "
      "(+https://github.com/luckyfun10086/OmniTrans)")
CACHE_FILE = "interest_cache.json"
CACHE_TTL = 6 * 3600
DLSITE = "https://www.dlsite.com"
# 类型 → 同人区的作品形式分类；成人向楼层再并上对应的商业区分类（第 2 项起）
DLSITE_SPECS = {
    "game": ("work_type_category/game", "work_category[0]/pc"),
    "audio": ("work_type_category/audio",),
    "comic": ("work_type_category/comic", "work_category[0]/books"),
}
ORDERS = ("trend", "sales", "release")
FANZA = "https://video.dmm.co.jp/av/list/?keyword="
# 视频类的浏览器检索站点：默认通用站（建模教程、剪辑素材这类普通视频也能用），
# FANZA 是成人向目录，需显式选择且只在 adult 开关打开时可选
VIDEO_SITES = ("youtube", "bilibili", "fanza")
VIDEO_SITE_URLS = {
    "youtube": "https://www.youtube.com/results?search_query=",
    "bilibili": "https://search.bilibili.com/all?keyword=",
    "fanza": FANZA,
}

_ITEM = re.compile(r'<dl class="work_img_main">(.*?)</dl>', re.S)
_NAME = re.compile(r'<dd class="work_name">(.*?)</dd>', re.S)
_MAKER = re.compile(r'<dd class="maker_name">(.*?)</dd>', re.S)
_ATTRS = r'((?:[^>"\']|"[^"]*"|\'[^\']*\')*)'      # 属性值里可能有 > 或 <，要整段跳过
_ANCHOR = re.compile(r"<a\b" + _ATTRS + r">(.*?)</a>", re.S)
_HREF = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_TAG = re.compile(r"<[^>]+>")
_ID = re.compile(r"product_id/([A-Z]{2}\d+)")


def _text(fragment):
    return _html.unescape(_TAG.sub("", fragment)).strip()


def _plain(fragment):
    """元素内的文字：有链接就取链接文字，否则取整段文字"""
    if not fragment:
        return ""
    anchor = _ANCHOR.search(fragment)
    return _text(anchor.group(2) if anchor else fragment)


def clean_term(term):
    """检索词：去掉会破坏路径的字符；空检索词返回 """""
    return re.sub(r"[\\/?#&%]+", " ", (term or "").strip()).strip()


def cache_key(kind, term, order, adult=False):
    return f"dlsite|{kind}|{term}|{order}|{int(bool(adult))}"


def dlsite_url(term, kind, adult=False, order="trend", spec=None):
    floor = "maniax" if adult else "home"
    spec = urllib.parse.quote(spec or DLSITE_SPECS[kind][0], safe="/")
    quoted = urllib.parse.quote(term, safe="")
    return f"{DLSITE}/{floor}/fsr/=/keyword/{quoted}/{spec}/order/{order}/page/1"


def search_url(kind, term, adult=False, order="trend", site=None):
    """在浏览器里打开的检索页。
    游戏音频漫画：DLsite（adult 决定楼层）。视频：只给检索链接，站点由 site 指定，
    缺省 YouTube（通用内容默认站）；FANZA 是成人向目录，需 site="fanza" 且 adult=True。
    返回 None 表示没有合适的检索页（空检索词 / 未开成人开关却点名 FANZA）。"""
    term = clean_term(term)
    if not term:
        return None
    if kind in DLSITE_SPECS:
        return dlsite_url(term, kind, adult, order)
    if kind == "video":
        if site == "fanza" and not adult:
            return None
        base = VIDEO_SITE_URLS.get(site or "youtube")
        return base + urllib.parse.quote(term, safe="") if base else None
    return None


def parse_dlsite(page):
    """检索结果页 → [{id, title, url, maker, price, category, rating, votes}]。
    逐条解析、逐条容错：某条结构对不上就跳过那一条，不影响其余。"""
    items = []
    for block in _ITEM.findall(page):
        name = _NAME.search(block)
        anchor = _ANCHOR.search(name.group(1)) if name else None
        if not anchor:
            continue
        href = _HREF.search(anchor.group(1))
        url = _html.unescape(href.group(1) or href.group(2) or "") if href else ""
        ident = _ID.search(url)
        title = _text(anchor.group(2))
        if not ident or not title:
            continue
        maker = _MAKER.search(block)
        price = re.search(r'<span class="work_price_base">([\d,]+)</span>'
                          r'\s*<span class="work_price_suffix">([^<]*)</span>', block)
        category = re.search(r'<div class="work_category[^"]*"[^>]*>\s*<a[^>]*>(.*?)</a>', block, re.S)
        rating = re.search(r'star_rating star_(\d)(\d)?[^"]*"[^>]*>\s*\((\d+)\)', block)
        items.append({
            "id": ident.group(1), "title": title, "url": url,
            "maker": _plain(maker.group(1)) if maker else "",
            "price": f"{price.group(1)}{price.group(2)}" if price else "",
            "category": _text(category.group(1)) if category else "",
            "rating": int(rating.group(1)) + int(rating.group(2) or 0) / 10 if rating else None,
            "votes": int(rating.group(3)) if rating else None,
        })
    return items


def _open(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "ja-JP,ja;q=0.9"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8", "replace")


def fetch(kind, term, adult=False, order="trend", opener=None):
    """→ (条目列表, 错误列表)。逐个分类取第 1 页后合并去重；单个分类失败不影响其余。
    opener 缺省才是真正的联网函数：留到调用时解析，测试才能替换掉它。"""
    opener = opener or _open
    term = clean_term(term)
    if not term or kind not in DLSITE_SPECS:
        return [], ["no term"] if not term else ["unsupported kind"]
    specs = DLSITE_SPECS[kind] if adult else DLSITE_SPECS[kind][:1]
    items, errors, seen = [], [], set()
    for spec in specs:
        try:
            page = opener(dlsite_url(term, kind, adult, order, spec))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            errors.append(f"{type(exc).__name__}: {exc}"[:120])
            continue
        found = 0
        for item in parse_dlsite(page):
            if item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)
                found += 1
        if not found:
            errors.append(f"no results: {spec}")
    return items, errors


class Cache:
    """本地缓存 {键: {"at": 时间戳, "items": [...]}}；过期条目在写入时顺手清理"""

    def __init__(self, path=None, ttl=CACHE_TTL):
        self.path = path or os.path.join(mt_config.base_dir(), CACHE_FILE)
        self.ttl = ttl
        try:
            with open(self.path, encoding="utf-8") as file:
                loaded = json.load(file)
            self.data = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            self.data = {}

    @staticmethod
    def _age(entry, now):
        try:
            return now - float(entry.get("at"))
        except (AttributeError, TypeError, ValueError):
            return math.inf

    def get(self, key, now=None):
        entry = self.data.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("items"), list) \
                and self._age(entry, time.time() if now is None else now) < self.ttl:
            return list(entry["items"])
        return None

    def put(self, key, items, now=None):
        now = time.time() if now is None else now
        self.data = {k: v for k, v in self.data.items() if self._age(v, now) < self.ttl * 4}
        self.data[key] = {"at": now, "items": list(items)}
        try:
            mt_config.dump_json_atomic(self.path, self.data)
        except OSError:
            pass                                   # 缓存写不进去不影响功能


def cached_fetch(cache, kind, term, adult=False, order="trend", opener=None):
    """→ (条目列表, 错误列表, 是否来自缓存)。命中缓存时不联网。"""
    term = clean_term(term)
    key = cache_key(kind, term, order, adult)
    hit = cache.get(key)
    if hit is not None:
        return hit, [], True
    items, errors = fetch(kind, term, adult, order, opener)
    if items:
        cache.put(key, items)
    return items, errors, False
