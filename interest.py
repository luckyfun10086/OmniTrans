# -*- coding: utf-8 -*-
"""兴趣标签与本地推荐（纯逻辑：不依赖界面，默认不联网）
==========================================================================
数据都放在 exe 旁边，且均已加入 .gitignore：
    library.json          每条作品新增 kind / sl / tl / tags 字段
    interest_tags.json    规则词表 {"rules": [{tag, keywords, search, kinds}]}
    interest_cache.json   站点推荐缓存（见 catalog.py）

标签来源（entry["tags"] = {标签: "auto" | "manual"}）：
    auto    规则词表命中「作品名 + 提取出的原文」；规则变更或重翻时重算
    manual  用户手动添加；任何自动重算都不覆盖
引擎 / 类型 / 语言不存成标签，按需由条目字段推导（见 profile）。

词表不预置任何内容：mine_names() / mine_texts() 从素材名和已翻译正文中
挖出反复出现的词作为候选，用户逐个确认后才写进词表。
"""
import json
import os
import re
from collections import Counter

import mt_config

KINDS = ("game", "audio", "video", "comic", "text")
RULES_FILE = "interest_tags.json"
TEXT_CAP = 2_000_000           # 单部作品参与匹配的原文上限（字符）
VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".mpg", ".mpeg", ".ts",
              ".m2ts", ".webm", ".flv", ".m4v", ".3gp", ".ogv", ".rmvb", ".vob")

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\u3005\u3007]+")
_KATA = re.compile(r"[\u30a1-\u30f6\u30fc]+")
_WORD = re.compile(r"[A-Za-z][A-Za-z']{2,}")
_BRACKETS = re.compile(r"[\(\[\{【「『〈《].*?[\)\]\}】」』〉》]")
_VERSION = re.compile(r"(?i)v(?:er(?:sion)?)?\s*\.?\s*\d+(?:[._]\d+)*")
# 发布 / 打包用语（内容中立，不含任何题材词）：中日文按“词里出现”丢弃，拉丁词按整词丢弃
NOISE_TEXT = ("汉化 中文 简体 繁体 官中 版 合集 系列 游戏 作品 网盘 密码 解压 下载 直装 "
              "整合 汉化组 重制 修复 补丁 更新 同人 日本語 英語 官方").split()
NOISE_WORD = ("zip rar 7z exe pc android windows eng jap chs cht limited edition deluxe "
              "complete full final update demo trial sample bonus disc iso setup part").split()


# ---------- 规则词表 ----------
def rules_path():
    return os.path.join(mt_config.base_dir(), RULES_FILE)


def normalize_rule(rule):
    """规则统一成 {tag, keywords(小写、去重), search, kinds}；缺的字段给默认值"""
    tag = str(rule.get("tag") or "").strip()
    keywords = []
    for word in rule.get("keywords") or []:
        word = str(word).strip().lower()
        if word and word not in keywords:
            keywords.append(word)
    return {"tag": tag, "keywords": keywords,
            "search": str(rule.get("search") or "").strip() or tag,
            "kinds": [k for k in rule.get("kinds") or [] if k in KINDS]}


def load_rules(path=None):
    """读取词表；文件缺失或损坏时返回 []（一个坏文件不该卡住界面）"""
    try:
        with open(path or rules_path(), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return []
    rules = data.get("rules") if isinstance(data, dict) else None
    return [normalize_rule(r) for r in rules or []
            if isinstance(r, dict) and str(r.get("tag") or "").strip()]


def save_rules(rules, path=None):
    mt_config.dump_json_atomic(path or rules_path(),
                               {"version": 1, "rules": [normalize_rule(r) for r in rules]})


# ---------- 类型 ----------
def _has(files, *exts):
    return any(f.lower().endswith(exts) for f in files)


def _media_kind(path):
    """音视频素材是音频还是视频：先看自身扩展名，目录再看本层与一层子目录"""
    ext = os.path.splitext(path)[1].lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in mt_config._MEDIA_EXTS:
        return "audio"
    if os.path.isdir(path):
        try:
            files = set(os.listdir(path))
            for name in list(files):
                sub = os.path.join(path, name)
                if os.path.isdir(sub):
                    files |= set(os.listdir(sub))
        except OSError:
            files = ()
        if _has(files, *VIDEO_EXTS):
            return "video"
        if _has(files, *mt_config._MEDIA_EXTS):
            return "audio"
    return "video"


def kind_of(engine, path=""):
    """引擎 + 路径 → 素材类型：game / audio / video / comic / text"""
    if engine == "comic":
        return "comic"
    if engine == "subtitle":
        return "video"                    # 字幕归入音视频这一类
    if not engine:
        return "text"                     # 直接拖入的 JSON
    if engine != "media":
        return "game"
    return _media_kind(path)


# ---------- 自动标签 ----------
def match_rules(rules, name, text="", kind=None):
    """→ {标签: 命中分}。名称命中一次即算；正文命中需两次（单次出现多半是巧合）。
    命中分 = 名称次数×5 + min(正文次数, 50)，只用于展示与排序。"""
    rules = [normalize_rule(r) for r in rules]      # 容忍未经规范化的规则
    rules = [r for r in rules if r["keywords"]
             and not (r["kinds"] and kind and kind not in r["kinds"])]
    if not rules:
        return {}
    words = sorted({k for r in rules for k in r["keywords"]}, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) for k in words))
    body = Counter(m.group(0) for m in pattern.finditer((text or "")[:TEXT_CAP].lower()))
    lower_name = (name or "").lower()
    hits = {}
    for rule in rules:
        in_name = sum(lower_name.count(k) for k in rule["keywords"])
        in_text = sum(body[k] for k in rule["keywords"])
        if in_name or in_text >= 2:
            hits[rule["tag"]] = in_name * 5 + min(in_text, 50)
    return hits


def entry_text(entry):
    """条目的原文：取译文 json 的键（即提取出的原文）；译文文件已不在 → "" """
    path = entry.get("output") or ""
    if not os.path.isfile(path):
        return ""
    try:
        data = mt_config.load_loose_json(path)
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    return "\n".join(k for k in data if isinstance(k, str))


def active_tags(entry):
    """条目里生效的标签：{标签: "auto" | "manual"}。
    值为 "off" 的是用户移除过的自动标签——留着是为了重算时不再加回去。"""
    return {t: how for t, how in (entry.get("tags") or {}).items() if how != "off"}


def retag(entry, rules):
    """按当前规则重算一条记录的自动标签；手动标签和被移除过的标签原样保留。
    返回内容是否有变化（首次补齐类型或标签字段也算）。"""
    had = isinstance(entry.get("tags"), dict) and "kind" in entry
    old = entry["tags"] if isinstance(entry.get("tags"), dict) else {}
    tags = {t: how for t, how in old.items() if how != "auto"}
    for t in match_rules(rules, entry.get("name", ""),             # 没有规则就不必读译文原文
                         entry_text(entry) if rules else "", entry.get("kind")):
        tags.setdefault(t, "auto")        # 已有标记（手动 / 已移除）优先，不覆盖
    entry["tags"] = tags
    entry.setdefault("kind", kind_of(entry.get("engine"), entry.get("game_path")))
    return not had or tags != old


def retag_library(entries, rules):
    """给每条记录补齐类型并重算标签（旧记录由此自动补上标签）。
    返回 (首次补上标签的条数, 标签有变化的条数)。"""
    filled = changed = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry.setdefault("kind", kind_of(entry.get("engine"), entry.get("game_path")))
        filled += "tags" not in entry
        changed += retag(entry, rules)
    return filled, changed


# ---------- 兴趣画像 ----------
def profile(entries, kind=None, label=None):
    """兴趣画像 → [{tag, label, category, count, last}]，按作品数降序、最近使用靠前。
    category：content（词表 / 手动标签）· engine · kind · lang。
    kind 给定时只看该类型的作品；label(category, tag) 把代码翻成界面文字。"""
    label = label or (lambda category, tag: tag)
    merged = {}

    def add(category, tag, last):
        item = merged.setdefault((category, tag), {
            "tag": tag, "label": label(category, tag), "category": category,
            "count": 0, "last": ""})
        item["count"] += 1
        item["last"] = max(item["last"], last)

    for entry in entries:
        if not isinstance(entry, dict) or (kind and entry.get("kind") != kind):
            continue
        last = entry.get("translated_at") or ""
        for tag in active_tags(entry):
            add("content", tag, last)
        if entry.get("engine_name"):
            add("engine", entry["engine_name"], last)
        if entry.get("kind"):
            add("kind", entry["kind"], last)
        if entry.get("sl") and entry.get("tl"):
            add("lang", f"{entry['sl']}\u2192{entry['tl']}", last)
    rows = list(merged.values())
    rows.sort(key=lambda item: item["label"])
    rows.sort(key=lambda item: item["last"], reverse=True)
    rows.sort(key=lambda item: -item["count"])
    return rows


def works_with(entries, row):
    """画像中某一行（标签 / 引擎 / 类型 / 语言）对应的图书馆记录"""
    category, tag = row["category"], row["tag"]
    out = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if category == "content":
            hit = tag in active_tags(entry)
        elif category == "engine":
            hit = entry.get("engine_name") == tag
        elif category == "kind":
            hit = entry.get("kind") == tag
        else:
            hit = tag == f"{entry.get('sl')}\u2192{entry.get('tl')}"
        if hit:
            out.append(entry)
    return out


# ---------- 素材库（本地推荐）----------
def scan_shelf(root):
    """素材库扫描（只读）→ [{path, name, kind, engine}]。只看 root 的第一层：
    目录按引擎 / 内容识别（复用注册表里的只读探测），文件按扩展名；识别不了的不列。
    第一层一无所获、而 root 本身能识别时（用户直接选了一个游戏目录当素材库），
    把 root 自己当作唯一条目。"""
    if not os.path.isdir(root):
        return []
    known = mt_config._MEDIA_EXTS + mt_config._COMIC_ARCHIVES + (".srt", ".vtt", ".ass", ".ssa")
    items = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        try:
            if os.path.isfile(path) and not name.lower().endswith(known):
                continue
            engine = mt_config.detect_engine(path)[0]
        except OSError:
            continue
        if engine != "unknown":
            items.append({"path": path, "name": name, "engine": engine,
                          "kind": kind_of(engine, path)})
    if not items:
        engine = mt_config.detect_engine(root)[0]
        if engine != "unknown":
            items.append({"path": root, "name": os.path.basename(os.path.normpath(root)),
                          "engine": engine, "kind": kind_of(engine, root)})
    return items


def in_library(item, entries):
    """素材是否已在图书馆：完整路径或名称（不分大小写）对上即算"""
    path = os.path.normcase(os.path.abspath(item["path"]))
    for entry in entries:
        game_path = entry.get("game_path") or ""
        if game_path and os.path.normcase(os.path.abspath(game_path)) == path:
            return True
        if (entry.get("name") or "").lower() == item["name"].lower():
            return True
    return False


def recommend_local(items, entries, rules, weights, kind=None):
    """未入库的素材按兴趣排序 → [{path, name, kind, engine, tags, score}]。
    权重 = 命中的各标签在同类作品里的作品数之和（weights：{标签: 作品数}）；
    没有命中的排在后面。"""
    out = []
    for item in items:
        if (kind and item["kind"] != kind) or in_library(item, entries):
            continue
        tags = match_rules(rules, item["name"], "", item["kind"])
        out.append({**item, "tags": tags, "score": sum(weights.get(t, 0) for t in tags)})
    return sorted(out, key=lambda item: (-item["score"], item["name"].lower()))


# ---------- 候选标签（词表冷启动）----------
def _grams(text, runs, sizes):
    """每段连续文字（runs 正则）的 sizes[0]~sizes[1] 位片段，各算一次出现"""
    found = set()
    for run in runs.findall(text):
        for size in range(sizes[0], min(sizes[1], len(run)) + 1):
            found.update(run[i:i + size] for i in range(len(run) - size + 1))
    return found


def _maximal(counts):
    """去掉碎片：短词被某个出现次数相同的长词包含，说明它只是长词的一部分"""
    kept = []
    for term in sorted(counts, key=len, reverse=True):
        if not any(term != other and term in other and counts[other] == counts[term]
                   for other in kept):
            kept.append(term)
    return kept


def _strip(text, terms):
    """把 terms（停用词 / 打包用语）从文本里挖掉。要先挖再切片：
    先切片再过滤的话，被滤掉的词会留下碎片（“マジッ”“ジック”）"""
    if not terms or not text:
        return text
    pattern = re.compile("|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)))
    return pattern.sub(" ", text)


def _finish(counter, noise, min_count):
    common = {t: c for t, c in counter.items() if c >= min_count and not noise(t)}
    return [(t, common[t]) for t in _maximal(common)]


def mine_names(names, min_count=2):
    """从素材名里挖反复出现的词 → [(词, 出现在几部)]，按出现次数降序。
    中日文取 2~6 字的连续片段，拉丁文取整词。括号里的内容（多是作者、社团、
    版本说明）和版本号先剔除；发布 / 打包用语整词丢弃。"""
    fragments, words = Counter(), Counter()
    for name in names:
        text = _VERSION.sub(" ", _BRACKETS.sub(" ", name or ""))
        if not text.strip():
            continue
        text = _strip(text, NOISE_TEXT)     # 打包用语先挖掉，免得拼进别的片段
        fragments.update(_grams(text, _CJK, (2, 6)))
        words.update(word.lower() for word in _WORD.findall(text))
    out = _finish(fragments, lambda t: False, min_count)
    out += _finish(words, lambda t: t in NOISE_WORD, min_count)
    return sorted(out, key=lambda item: (-item[1], item[0]))


def mine_texts(texts, min_count=2, stop=()):
    """从各作品的正文里挖反复出现的片假名词 → [(词, 出现在几部)]。
    只取 3~6 个假名的片假名片段：汉字短语里通用词太多，没有分词词表分不出题材词；
    片假名外来语多是专有名词和题材词，信号干净。stop 为额外的停用词。"""
    stop = set(stop) | set(mt_config._JA_KATA_STOP)
    counter = Counter()
    for text in texts:
        counter.update(_grams(_strip((text or "")[:TEXT_CAP], stop), _KATA, (3, 6)))
    out = _finish(counter, lambda t: False, min_count)
    return sorted(out, key=lambda item: (-item[1], item[0]))
