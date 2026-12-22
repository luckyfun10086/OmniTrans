# -*- coding: utf-8 -*-
"""
OmniTrans 上位机（GUI，中英双语）
=============================================
- 侧栏提供快速翻译、游戏汉化、音视频听译、漫画翻译、感兴趣、设置、图书馆和译文微调，
  底部显示任务和日志。
- 感兴趣：翻译完成入馆时按规则自动打标签（interest.py），据此推荐素材库里还没翻译的
  同类内容，以及站点上的同类作品（catalog.py，纯文字列表，不显示封面）
- 顶部 中/EN 切换按钮，所有界面文字即时切换，选择持久化到 .env (MT_LANG)
- 拖拽 json 走翻译管线；拖游戏目录/EXE/字幕/音视频/漫画自动按内容识别路由：
  单文件按扩展名判意图（拖的是它），目录按内容判（游戏 > 媒体 > 字幕 > 漫画）
- 拖拽支持需要 tkinterdnd2：pip install tkinterdnd2（未装时用「选择文件」按钮）
"""
import json, re, sys, io, os, time, queue, random, hashlib, threading, traceback
import urllib.request, urllib.parse
import webbrowser
from collections import Counter

import mt_config

# The portable translation build omits both optional discovery modules.
try:
    import catalog
    import interest
except ModuleNotFoundError as exc:
    if exc.name not in ("catalog", "interest"):
        raise
    catalog = interest = None

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

# ---------------- 界面文案（中/英） ----------------
S = {
    "zh": {
        "title": "OmniTrans — 本地化工作台",
        "lang_btn": "EN",
        "src": "源语言", "tgt": "目标语言",
        "names_hint": "（人名表：json 同目录或本工具目录 names.txt）",
        "autonames": "自动识别人名并保持一致",
        "api_frame": "翻译接口",
        "url": "接口地址", "key": "API 密钥", "header": "请求头",
        "save_env": "保存到 .env",
        "api_hint": "GET 地址须包含 {q}，可用 {sl} 和 {tl} 指定语言。\nOpenAI 兼容接口需要完整的 chat/completions 地址和模型名。",
        "drop": "拖入 JSON 翻译文件",
        "drop_nodnd": "使用「选择文件」打开 JSON。",
        "start": "开始翻译", "cancel": "取消", "open_out": "打开输出文件夹",
        "waiting": "等待文件…", "ready": "已就绪：{}", "done_stage": "翻译完成",
        "stage_clean": "① 文本清洗", "stage_trans": "② 机翻翻译", "stage_apply": "③ 回填校验",
        "cancelled": "已取消", "error": "出错了",
        "msg_done_t": "翻译完成", "msg_done_b": "已翻译 {} 条（{} 条校验失败保持原文）。\n\n输出文件：\n{}",
        "msg_badurl": "接口 URL 有误", "msg_saved": "已保存",
        "msg_saved_b": "配置已写入：\n{}", "msg_savefail": "保存失败",
        "no_trans": "没有需要翻译的条目（可能上次已全部翻完），已直接输出。",
        # 管线日志
        "log_auton": "自动识别专有名词 {} 个（已自动保持原文一致）: {}",
        "log_auton_off": "自动人名识别已关闭：仅使用 names.txt 中的人工词条",
        "log_zhko": "源语言为中文/韩文：无法自动识别人名，建议在 names.txt 中列出以保持一致",
        "log_clean": "清洗完成：待翻 {} 条，人名表 {} 词",
        "log_trans_b": "机翻开始（批量模式）：{} 条",
        "log_trans_s": "机翻开始（分段模式）：{} 条",
        "log_trans_ok": "机翻完成：{} 条，用时 {:.1f} 分钟",
        "log_apply": "回填：成功 {}，记号丢失 {}，换行异常 {}",
        "log_seg": "自动进入分段扫尾模式重翻失败条目…",
        "log_speed": "{:.1f}条/秒 剩余{:.0f}分", "log_calc": "计算中",
        "log_cancel": "正在取消…（等待当前请求结束）",
        "log_cancelled": "已取消。进度已保存，重新开始可断点续翻。",
        "log_cfg": "配置已保存到 {}（.env 已被 .gitignore 排除，不会上传）",
        "log_start": "开始：{} → {}",
        # ---- 游戏汉化页 ----
        "tab_quick": "快速翻译",
        "tab_game": "游戏汉化",
        "tab_cfg": "设置",
        "g_drop": "拖入游戏目录 / EXE / 字幕 / 音视频 / 漫画到窗口任意位置",
        "g_engine": "引擎：{}",
        "g_unknown": "未识别",
        "g_extract": "② 提取文本",
        "g_translate": "③ 开始翻译",
        "g_apply": "④ 导入游戏",
        "g_extracting": "提取中…",
        "g_extracted": "已提取：{}",
        "g_backup_note": "回写自动备份：Kirikiri/Ren'Py 非破坏（patch/tl 包）；其余引擎备份 .automt.bak / *_backup",
        "g_supported": "已支持",
        "g_unsupported": "可识别·暂不支持",
        "g_engine_table": "引擎支持总览",
        "g_col_engine": "引擎 Engine",
        "g_col_status": "支持状态",
        # ---- 背景图 ----
        "bg_label": "背景图片:", "bg_pick": "选择图片…", "bg_clear": "清除",
        "bg_none": "（未设置；设置后显示在「快速翻译」页投放卡）",
        "bg_hint": "PNG/JPG，自动裁切铺满投放卡；需 Pillow（缺失时自动提示安装）",
        "bg_title": "选择背景图片",
        "bg_pillow_q": ("背景图片功能需要 Pillow 库（当前未检测到）。\n\n"
                        "是否自动安装？（需要 Python 和 pip）\n"
                        "Background images require Pillow (not found). Install automatically?"),
        "bg_pillow_fail": "Pillow 安装失败",
        # ---- 图书馆 ----
        "tab_lib": "图书馆",
        "lib_title": "查看翻译和导入记录，打开游戏目录或译文所在位置。",
        "lib_col_name": "游戏名", "lib_col_engine": "引擎",
        "lib_col_count": "条数", "lib_col_status": "状态", "lib_col_date": "日期",
        "lib_col_tags": "标签",
        "lib_st_done": "已翻译", "lib_st_applied": "✓ 已导入游戏",
        "lib_open_game": "打开游戏目录", "lib_open_out": "打开译文", "lib_del": "删除记录",
        "lib_empty": "暂无记录",
        "lib_sel": "请先在表中选中一个游戏",
        # ---- 译文微调 ----
        "tab_review": "译文微调",
        "rv_title": "导入游戏前可搜索原文和译文，双击任意条目开始编辑。",
        "rv_load": "加载译文", "rv_save": "保存修改",
        "rv_col_orig": "原文", "rv_col_zh": "译文",
        "rv_search": "搜索译文",
        "rv_none": "加载当前或最近的译文，也可选择其他文件。",
        "rv_browse": "选择 JSON…",
        "rv_dirty": "本次已修改 {} 条",
        "rv_limit": "文件共 {} 条，先显示前 {} 条——输入关键词可筛选全部",
        "rv_saved": "已保存到 {}（{} 条，含修改 {} 条）",
        "rv_pick": "选择译文 json",
        "rv_edit_t": "修改译文",
        "rv_orig": "原文（只读）", "rv_new": "译文（可编辑）",
        "rv_ok": "保存此条", "rv_cancel": "取消",
        # ---- MTool 导出 ----
        "g_mtool": "导出 MTool JSON",
        "g_mtool_no": "未找到已翻译的 json（先完成翻译）",
        "g_mtool_ok": ("已导出 {} 键（含形态变体）→ {}\n\n"
                       "MTool 用法：文件已在游戏目录且名为 ManualTransFile.json，\n"
                       "用「与工具一同启动.bat」启动游戏即可加载。"),
        "g_mtool_nogame": "未识别游戏目录——将导出到译文同目录",
        # ---- 程序性防护 / 点击体验补充 ----
        "busy": "正在处理中，请等当前任务结束",
        "msg_nofile": "请先拖入或选择要翻译的文件\n（JSON / 游戏目录 / 字幕 / 音视频 / 漫画）",
        "lib_del_t": "删除记录",
        "lib_del_b": "确定删除「{}」的翻译记录？\n（不会删除游戏目录和译文文件）",
        "drop_multi": "本次拖入 {} 项，仅处理第一项：{}",
        "path_miss": "路径不存在 / path not found:\n{}",
        "workbench": "本地化工作台",
        "quick_intro": "翻译从 MTool 或游戏引擎导出的 JSON 文本。",
        "game_intro": "选择游戏目录或 EXE，自动识别游戏引擎。",
        "settings_intro": "翻译接口和外观偏好保存在本机 .env。",
        "app_light": "浅色模式", "app_dark": "深色模式",
        "pick_file": "选择文件…", "pick_folder": "选择文件夹…",
        "pick_file_title": "选择要处理的文件", "pick_folder_title": "选择要处理的文件夹",
        "source_empty": "尚未选择文件",
        "game_empty": "尚未选择游戏或媒体", "game_input": "已识别的输入",
        "quick_input": "翻译文件", "quick_languages": "语言与人名",
        "api_type": "接口类型", "api_model": "模型", "appearance": "外观",
        "log_open": "展开日志", "log_close": "收起日志",
        "log_copy": "复制", "log_select_all": "全选", "log_clear": "清空",
        "rv_path": "{}（{} 条）", "rv_filtered": "{}（匹配 {}/{} 条）",
        "applying": "正在导入游戏…", "applied": "已导入游戏",
        "exporting": "正在导出 MTool JSON…", "exported": "已导出 MTool JSON",
        "ai_requirements": "请输入完整的 HTTP(S) 接口地址。",
        "extract_confirm": "检测到 {}。现在提取文本？",
        "media_source": "听译语言",
        "comic_source": "漫画原文语言",
        # ---- 音视频 / 漫画板块 ----
        "tab_media": "音视频听译",
        "media_intro": "选择音视频或字幕文件。本地 Whisper 可将语音转成字幕。",
        "media_input": "音视频与字幕",
        "media_apply": "④ 导出",
        "media_applied": "导出完成",
        "media_apply_confirm": "按「{2}」另存？\n\n译文　{0}\n素材　{1}\n\n{3}\n原文件保留，重名自动编号。",
        "media_formats": "视频默认另存硬字幕 MP4。音频和单独载入的字幕只导出外挂字幕。",
        "media_deps": "听译组件：{}",
        "dep_ok": "就绪",
        "dep_missing": "未安装",
        "tab_comic": "漫画翻译",
        "comic_intro": "拖入图片文件夹或 CBZ，识别气泡文字，翻译后嵌字。",
        "comic_input": "已识别的漫画",
        "comic_apply": "④ 嵌字并导出",
        "comic_applied": "漫画已导出",
        "comic_apply_confirm": "使用 {} 嵌字并导出？\n\n来源：{}\n\n译文漫画会生成在原素材旁边。",
        "comic_formats": ("支持 JPG / PNG / WebP / GIF / BMP / AVIF 页图和 CBZ。"
                          "CBR 或 CB7 请先解包为图片文件夹。日漫竖排可在提取时安装 Manga OCR 增强识别。"),
        "comic_deps": "漫画组件：{}",
        # ---- 感兴趣：兴趣标签与推荐 ----
        "tab_interest": "感兴趣",
        "interest_intro": "按你翻译过的内容自动打标签，并推荐同类的游戏、音频、视频和漫画。",
        "interest_shelf": "素材库",
        "interest_shelf_empty": "未设置：选择存放素材的文件夹，用来推荐还没翻译的内容",
        "interest_shelf_pick": "选择素材库…",
        "interest_shelf_title": "选择素材库文件夹（游戏、音视频、漫画都可以放在里面）",
        "interest_shelf_scan": "扫描",
        "interest_adult": "包含成人向目录（我已成年）",
        "interest_rules": "标签规则…",
        "interest_candidates": "候选标签…",
        "interest_kind": "类型",
        "interest_all_kinds": "全部",
        "kind_game": "游戏", "kind_audio": "音频", "kind_video": "视频",
        "kind_comic": "漫画", "kind_text": "文本",
        "cat_content": "内容", "cat_engine": "引擎", "cat_kind": "类型", "cat_lang": "语言",
        "interest_view_works": "我的作品",
        "interest_view_online": "站点推荐",
        "it_col_tag": "标签", "it_col_cat": "类别", "it_col_count": "作品数", "it_col_last": "最近",
        "it_col_work": "作品", "it_col_type": "类型", "it_col_state": "状态", "it_col_hit": "标签",
        "it_col_title": "标题", "it_col_maker": "作者 / 社团", "it_col_meta": "价格 · 评分",
        "it_col_site": "分类",
        "it_add_tag": "添加标签…", "it_del_tag": "移除标签", "it_translate": "去翻译",
        "it_fetch": "获取推荐",
        "it_open_browser": "在浏览器打开",
        "order_trend": "↓ 人气", "order_sales": "↓ 销量", "order_release": "↓ 新作",
        "it_hint_works": "左侧选中标签查看对应作品。未翻译的素材点「去翻译」直接开始；已翻译的双击打开所在文件夹。",
        "it_hint_online": "列表只有文字，不含封面。选中一条后点「在浏览器打开」会打开该作品页，没选中则打开检索页；浏览器里会显示封面。",
        "it_hint_video": "视频没有应用内列表——点「在浏览器打开」，用选中的站点检索（YouTube / Bilibili / FANZA·18+，后两者需成人开关）。",
        "it_hint_no_shelf": "先在上方选择素材库文件夹，这里会列出还没翻译的同类素材。",
        "it_pick_tag": "先在左侧选中一个内容标签，再获取对应的站点推荐。",
        "it_need_library_work": "请先在作品表里选中一条已翻译的记录。",
        "it_need_tag_and_work": "移除标签需要同时选中：左侧的一个内容标签，和右侧的一条已翻译记录。",
        "it_need_shelf_item": "请先在作品表里选中一条未翻译的素材。",
        "it_st_done": "已翻译", "it_st_applied": "已导入", "it_st_new": "未翻译",
        "it_tags_empty": "还没有标签：点「候选标签」采纳，或先翻译几部作品",
        "it_works_empty": "没有对应作品",
        "it_reco_empty": "还没有获取推荐。",
        "it_reco_offline": "这个类型没有应用内列表。",
        "it_cand_empty": "没有找到反复出现的词。",
        "reco_loading": "正在读取站点推荐…",
        "reco_done": "站点推荐 {} 条",
        "reco_failed": "站点推荐读取失败（可点「在浏览器打开」）",
        "it_log_scan": "[interest] 素材库：识别 {} 项，其中未入库 {} 项",
        "it_log_adopt": "[interest] 采纳 {} 个候选标签，已重新打标签",
        "it_log_retag": "[interest] 图书馆 {} 条记录的标签已更新",
        "it_rule_title": "标签规则",
        "it_col_rule_tag": "标签", "it_col_rule_kw": "匹配关键词", "it_col_rule_search": "检索词",
        "it_rule_add": "新增…", "it_rule_edit": "编辑…", "it_rule_del": "删除", "it_rule_close": "关闭",
        "it_rule_form_new": "新增标签规则", "it_rule_form_edit": "编辑标签规则",
        "it_rule_tag": "标签", "it_rule_kw": "匹配关键词", "it_rule_search": "站点检索词",
        "it_rule_kw_hint": "每行一个或用逗号分隔，不分大小写。命中作品名一次、或命中正文两次即打上标签。",
        "it_rule_need": "标签和关键词都要填。",
        "it_rule_dup": "已有同名的标签规则。",
        "it_save": "保存", "it_cancel": "取消",
        "it_cand_title": "候选标签",
        "it_cand_hint": "从素材名和已翻译正文中找到的反复出现的词。按住 Ctrl 可多选；采纳后成为标签规则，之后可在「标签规则」里修改。",
        "it_cand_adopt": "采纳选中",
        "it_cand_col": "候选词", "it_cand_n": "出现在",
        "it_add_tag_title": "为「{}」添加标签",
        "it_add_tag_prompt": "输入标签名，多个用逗号分隔：",
        "apply_confirm": "将 {} 导入以下位置？\n\n{}\n\n支持的引擎会备份原文件或生成补丁。",
        "installing": "正在安装 {}…", "installed": "{} 已安装",
    },
    "en": {
        "title": "OmniTrans — Localization workbench",
        "lang_btn": "中文",
        "src": "Source", "tgt": "Target",
        "names_hint": "(names list: names.txt next to the json or next to this tool)",
        "autonames": "Auto-detect names & keep consistent",
        "api_frame": "Translation API",
        "url": "Endpoint URL", "key": "API key", "header": "Header",
        "save_env": "Save to .env",
        "api_hint": "GET URLs require {q} and accept {sl} and {tl} for languages.\nOpenAI-compatible APIs require the full chat/completions URL and a model.",
        "drop": "Drop a translation JSON here",
        "drop_nodnd": "Use Choose file to open a JSON file.",
        "start": "Start", "cancel": "Cancel", "open_out": "Open output folder",
        "waiting": "Waiting for a file…", "ready": "Ready: {}", "done_stage": "Translation complete",
        "stage_clean": "① Clean & mask", "stage_trans": "② Translate", "stage_apply": "③ Validate & apply",
        "cancelled": "Cancelled", "error": "Error",
        "msg_done_t": "Translation complete",
        "msg_done_b": "Translated {} strings ({} failed validation, kept original).\n\nOutput file:\n{}",
        "msg_badurl": "Invalid API URL", "msg_saved": "Saved",
        "msg_saved_b": "Configuration written to:\n{}", "msg_savefail": "Save failed",
        "no_trans": "Nothing to translate (possibly all done in a previous run); output written directly.",
        "log_auton": "Auto-detected {} proper nouns (kept consistent): {}",
        "log_auton_off": "Auto name detection off: using only manual names.txt entries",
        "log_zhko": "Source is Chinese/Korean: no auto name detection, list names in names.txt for consistency",
        "log_clean": "Clean done: {} strings to translate, names list {} entries",
        "log_trans_b": "Translating (batch mode): {} strings",
        "log_trans_s": "Translating (segment mode): {} strings",
        "log_trans_ok": "Translation done: {} strings in {:.1f} min",
        "log_apply": "Apply: ok {}, token-lost {}, newline-mismatch {}",
        "log_seg": "Falling back to segment-wise mode for failed strings…",
        "log_speed": "{:.1f}/s, ~{:.0f} min left", "log_calc": "calculating",
        "log_cancel": "Cancelling… (waiting for current request)",
        "log_cancelled": "Cancelled. Progress saved; restart to resume.",
        "log_cfg": "Config saved to {} (.env is gitignored, never uploaded)",
        "log_start": "Start: {} → {}",
        # ---- Game localization tab ----
        "tab_quick": "Quick Translate",
        "tab_game": "Game Localization",
        "tab_cfg": "Settings",
        "g_drop": "Drop a game folder / EXE / subtitles / video / comics anywhere in the window",
        "g_engine": "Engine: {}",
        "g_unknown": "Not detected",
        "g_extract": "② Extract text",
        "g_translate": "③ Translate",
        "g_apply": "④ Apply to game",
        "g_extracting": "Extracting…",
        "g_extracted": "Extracted: {}",
        "g_backup_note": "Backups: Kirikiri/Ren'Py non-destructive (patch/tl packages); other engines keep .automt.bak / *_backup",
        "g_supported": "Supported",
        "g_unsupported": "Detected · not supported",
        "g_engine_table": "Engine support overview",
        "g_col_engine": "Engine",
        "g_col_status": "Status",
        # ---- Background image ----
        "bg_label": "Background:", "bg_pick": "Choose image…", "bg_clear": "Clear",
        "bg_none": "(not set — shown on the Quick Translate drop card)",
        "bg_hint": "PNG/JPG, cover-cropped onto the drop card; needs Pillow (auto-install prompt if missing)",
        "bg_title": "Choose a background image",
        "bg_pillow_q": ("Background images require the Pillow library (not found).\n\n"
                        "Install automatically? (requires Python & pip)"),
        "bg_pillow_fail": "Pillow installation failed",
        # ---- Library ----
        "tab_lib": "Library",
        "lib_title": "View translation and import history, then open the relevant folder.",
        "lib_col_name": "Game", "lib_col_engine": "Engine",
        "lib_col_count": "Strings", "lib_col_status": "Status", "lib_col_date": "Date",
        "lib_col_tags": "Tags",
        "lib_st_done": "Translated", "lib_st_applied": "✓ Applied to game",
        "lib_open_game": "Open game folder", "lib_open_out": "Open output", "lib_del": "Delete entry",
        "lib_empty": "No records yet",
        "lib_sel": "Select a game in the table first",
        # ---- Review / fine-tune ----
        "tab_review": "Review",
        "rv_title": "Search the source and translation, then double-click a row to edit it.",
        "rv_load": "Load output", "rv_save": "Save changes",
        "rv_col_orig": "Original", "rv_col_zh": "Translation",
        "rv_search": "Search",
        "rv_none": "Load the current or most recent output, or choose another JSON.",
        "rv_browse": "Choose JSON…",
        "rv_dirty": "{} entries edited this session",
        "rv_limit": "{} entries in file, showing first {} — type a keyword to filter all",
        "rv_saved": "Saved to {} ({} entries, {} edited)",
        "rv_pick": "Choose a translated json",
        "rv_edit_t": "Edit translation",
        "rv_orig": "Original (read-only)", "rv_new": "Translation (editable)",
        "rv_ok": "Save entry", "rv_cancel": "Cancel",
        # ---- MTool export ----
        "g_mtool": "Export MTool JSON",
        "g_mtool_no": "No translated json found (finish a translation first)",
        "g_mtool_ok": ("Exported {} keys (with form variants) → {}\n\n"
                       "For MTool: keep the file in the game folder as ManualTransFile.json\n"
                       "and launch via the MTool launcher bat."),
        "g_mtool_nogame": "No game folder detected — exporting next to the json",
        # ---- safeguards / click-experience additions ----
        "busy": "Busy — wait for the current task to finish",
        "msg_nofile": "Drop or pick something to translate first\n(JSON / game folder / subtitles / video / comics)",
        "lib_del_t": "Delete entry",
        "lib_del_b": "Delete the record \"{}\"?\n(The game folder and translated files are kept)",
        "drop_multi": "{} items dropped — only the first was used: {}",
        "path_miss": "Path not found / 路径不存在:\n{}",
        "workbench": "Localization workbench",
        "quick_intro": "Translate JSON text exported from MTool or a game engine.",
        "game_intro": "Choose a game folder or EXE to detect its engine.",
        "settings_intro": "Translation API and appearance preferences are saved in your local .env.",
        "app_light": "Light mode", "app_dark": "Dark mode",
        "pick_file": "Choose file…", "pick_folder": "Choose folder…",
        "pick_file_title": "Choose a file to process", "pick_folder_title": "Choose a folder to process",
        "source_empty": "No file selected",
        "game_empty": "No game or media selected", "game_input": "Detected input",
        "quick_input": "Translation file", "quick_languages": "Languages and names",
        "api_type": "API type", "api_model": "Model", "appearance": "Appearance",
        "log_open": "Show log", "log_close": "Hide log",
        "log_copy": "Copy", "log_select_all": "Select all", "log_clear": "Clear",
        "rv_path": "{} ({} strings)", "rv_filtered": "{} ({}/{} matches)",
        "applying": "Applying translation…", "applied": "Translation applied",
        "exporting": "Exporting MTool JSON…", "exported": "MTool JSON exported",
        "ai_requirements": "Enter the full HTTP(S) endpoint URL.",
        "extract_confirm": "{} detected. Extract text now?",
        "media_source": "Speech language",
        "comic_source": "Comic source language",
        # ---- Media / comic pages ----
        "tab_media": "Video & Audio",
        "media_intro": "Choose media or subtitles. Local Whisper can turn speech into subtitles.",
        "media_input": "Media and subtitles",
        "media_apply": "④ Export",
        "media_applied": "Export complete",
        "media_apply_confirm": "Export a new file using {2}?\n\nTranslation  {0}\nSource  {1}\n\n{3}\nOriginals and earlier exports are kept.",
        "media_formats": "Video defaults to burned-in MP4. Audio and standalone subtitles export subtitle files only.",
        "media_deps": "ASR components: {}",
        "dep_ok": "ready",
        "dep_missing": "not installed",
        "tab_comic": "Comics",
        "comic_intro": "Choose an image folder or CBZ to read and translate speech bubbles.",
        "comic_input": "Detected comic",
        "comic_apply": "④ Letter and export",
        "comic_applied": "Comic exported",
        "comic_apply_confirm": "Letter and export using {}?\n\nSource: {}\n\nThe output will be saved next to the source comic.",
        "comic_formats": ("Supports JPG, PNG, WebP, GIF, BMP and AVIF pages and CBZ archives. "
                          "Unpack CBR or CB7 archives first. Manga OCR helps with Japanese vertical text."),
        "comic_deps": "Comic components: {}",
        # ---- Interests: tags and recommendations ----
        "tab_interest": "Interests",
        "interest_intro": "Tags what you translate and recommends matching games, audio, video and comics.",
        "interest_shelf": "Media folder",
        "interest_shelf_empty": "Not set: choose the folder that holds your media to recommend untranslated items",
        "interest_shelf_pick": "Choose folder…",
        "interest_shelf_title": "Choose your media folder (games, video, audio and comics can all live here)",
        "interest_shelf_scan": "Scan",
        "interest_adult": "Adult catalogs (I am an adult)",
        "interest_rules": "Tag rules…",
        "interest_candidates": "Suggested tags…",
        "interest_kind": "Type",
        "interest_all_kinds": "All",
        "kind_game": "Game", "kind_audio": "Audio", "kind_video": "Video",
        "kind_comic": "Comic", "kind_text": "Text",
        "cat_content": "Topic", "cat_engine": "Engine", "cat_kind": "Type", "cat_lang": "Language",
        "interest_view_works": "My works",
        "interest_view_online": "Site picks",
        "it_col_tag": "Tag", "it_col_cat": "Kind", "it_col_count": "Works", "it_col_last": "Last",
        "it_col_work": "Work", "it_col_type": "Type", "it_col_state": "Status", "it_col_hit": "Tags",
        "it_col_title": "Title", "it_col_maker": "Maker", "it_col_meta": "Price · rating",
        "it_col_site": "Category",
        "it_add_tag": "Add tag…", "it_del_tag": "Remove tag", "it_translate": "Translate",
        "it_fetch": "Fetch picks",
        "it_open_browser": "Open in browser",
        "order_trend": "↓ Popular", "order_sales": "↓ Sales", "order_release": "↓ New",
        "it_hint_works": "Select a tag on the left to see matching works. Select an untranslated item and choose Translate to start; double-click a translated work to open its folder.",
        "it_hint_online": "Text only, no covers. With a row selected, Open in browser opens that work; otherwise it opens the search page. The browser shows covers.",
        "it_hint_video": "Video has no in-app listing; the search page opens in your browser.",
        "it_hint_no_shelf": "Choose your media folder above to list untranslated items of each kind here.",
        "it_pick_tag": "Select a topic tag on the left first.",
        "it_need_library_work": "Select a translated work in the table first.",
        "it_need_tag_and_work": "Removing a tag needs a topic tag on the left and a translated work on the right, both selected.",
        "it_need_shelf_item": "Select an untranslated item in the table first.",
        "it_st_done": "Translated", "it_st_applied": "Applied", "it_st_new": "Not translated",
        "it_tags_empty": "No tags yet: adopt suggested tags or translate a few works",
        "it_works_empty": "No matching works",
        "it_reco_empty": "No picks fetched yet.",
        "it_reco_offline": "This type has no in-app listing.",
        "it_cand_empty": "No recurring words found.",
        "reco_loading": "Reading site picks…",
        "reco_done": "{} site picks",
        "reco_failed": "Could not read site picks (use Open in browser)",
        "it_log_scan": "[interest] media folder: {} items found, {} not translated yet",
        "it_log_adopt": "[interest] adopted {} suggested tags and retagged",
        "it_log_retag": "[interest] updated tags on {} library entries",
        "it_rule_title": "Tag rules",
        "it_col_rule_tag": "Tag", "it_col_rule_kw": "Keywords", "it_col_rule_search": "Search term",
        "it_rule_add": "Add…", "it_rule_edit": "Edit…", "it_rule_del": "Delete", "it_rule_close": "Close",
        "it_rule_form_new": "Add tag rule", "it_rule_form_edit": "Edit tag rule",
        "it_rule_tag": "Tag", "it_rule_kw": "Keywords", "it_rule_search": "Site search term",
        "it_rule_kw_hint": "One per line or comma-separated; case-insensitive. A tag applies when a keyword hits the title once or the text twice.",
        "it_rule_need": "Fill in both the tag and keywords.",
        "it_rule_dup": "A rule with this tag already exists.",
        "it_save": "Save", "it_cancel": "Cancel",
        "it_cand_title": "Suggested tags",
        "it_cand_hint": "Words that recur across titles and translated text. Ctrl-click to select several; adopted words become tag rules you can edit later.",
        "it_cand_adopt": "Adopt selected",
        "it_cand_col": "Word", "it_cand_n": "In",
        "it_add_tag_title": "Add tags to \"{}\"",
        "it_add_tag_prompt": "Type tag names, separated by commas:",
        "apply_confirm": "Apply {} to the following location?\n\n{}\n\nSupported engines back up original files or generate a patch.",
        "installing": "Installing {}…", "installed": "{} installed",
    },
}

import app_updates
import component_center
import task_center

for _key, (_zh, _en) in {
    "comic_studio": ("漫画校对", "Proof pages"),
    "subtitle_studio": ("字幕精修", "Edit subtitles"),
    "check_update": ("检查更新", "Check for updates"),
    "tab_tasks": ("任务管理", "Tasks"),
    "tasks_intro": ("批量提取与翻译，使用快速翻译页所选的语言。", "Queue files using the languages selected in Quick Translate."),
    "queue_files": ("添加文件", "Add files"), "queue_export": ("自动导出音视频和漫画", "Auto-export media and comics"),
    "queue_start": ("开始队列", "Start"), "queue_pause": ("暂停", "Pause"),
    "queue_resume": ("继续", "Resume"), "queue_retry": ("重试失败任务", "Retry failed"),
    "queue_remove": ("移除记录", "Remove"), "queue_source": ("素材", "Source"),
    "queue_language": ("语言", "Languages"), "queue_attempts": ("次数", "Tries"),
    "queue_time": ("最近更新", "Updated"), "queue_tip": ("双击打开结果目录或查看错误。移除记录会保留文件。", "Double-click for results or errors. Removing a record keeps files."),
    "queue_no_work": ("没有待处理任务", "Nothing queued"), "pause_tip": ("将在本批翻译或引擎步骤结束后暂停。", "Pauses after this batch or engine step."),
    "job_working": ("处理中", "Running"), "job_done": ("已完成", "Done"),
    "job_failed": ("失败", "Failed"), "job_waiting": ("等待中", "Queued"),
    "job_cancelled": ("已取消", "Cancelled"), "job_paused": ("暂停", "Paused"),
    "tab_components": ("组件管理", "Components"),
    "components_intro": ("检测本机环境，按需安装听译、漫画和游戏组件。", "Check your runtime and install the tools you need."),
    "rescan": ("重新检测", "Rescan"), "install_selected": ("安装所选", "Install selected"),
    "install_common": ("补齐常用组件", "Install essentials"),
    "use_case": ("用途", "Feature"), "package": ("组件", "Package"), "state": ("状态", "Status"),
    "unchecked": ("待检测", "Not checked"), "broken": ("加载失败", "Import failed"),
    "runtime_auto": ("缺失时可通过 WinGet 自动安装", "Install with WinGet if missing"),
    "video_mode": ("视频导出", "Video output"),
    "video_hard": ("硬字幕 MP4", "Burned-in MP4"),
    "video_soft": ("软字幕 MKV", "Soft subtitles MKV"),
    "video_external": ("外挂字幕", "Subtitle file"),
    "hint_hard": ("字幕直接显示在新视频里。重新编码需要时间和磁盘空间。",
                  "Captions are always visible. Re-encoding takes time and disk space."),
    "hint_soft": ("新视频含可开关的字幕轨道。请使用支持 MKV 字幕的播放器。",
                  "Use a player that supports switchable MKV subtitle tracks."),
    "hint_external": ("单独保存字幕文件，播放时请手动加载。", "Load the separate subtitle file in your player."),
    "export_progress": ("正在导出  {}%", "Exporting  {}%"),
    "open_result": ("打开结果目录", "Show in folder"),
    "speech_builtin": ("已内置 · 首次听译会下载模型", "Built in · model downloads on first use"),
    "speech_repair": ("内置听译组件不可用，请重新安装 OmniTrans。", "Bundled speech recognition is unavailable. Reinstall OmniTrans."),
    "component_tip": ("首次听译或日漫识别会下载模型。可按 Ctrl 多选组件。", "Models download on first use. Ctrl-click to select multiple tools."),
    "select_component": ("请先选择要安装的组件。", "Select components first."),
    "component_confirm": ("安装缺少的组件？\n{}\n\n将联网下载，可能需要数 GB。缺少 Python 时将通过 WinGet 为当前用户安装 Python 3.11。",
                          "Install missing tools?\n{}\n\nDownloads can require several GB. If needed, WinGet installs Python 3.11 for the current user."),
    "checking": ("正在检测，请稍候…", "Checking components…"),
    "component_error": ("检测或安装失败，请查看日志后重试。", "Check the log and try again."),
}.items():
    S["zh"][_key], S["en"][_key] = _zh, _en

# ---------------- 翻译管线（与命令行版同源） ----------------
BS = chr(92)
MASK_PATTERNS = [
    re.compile(BS * 2 + r'js<[^>]*>'),
    re.compile(BS * 2 + r'js\[[^\]]*\]'),
    re.compile(BS * 2 + r'[cCvVnNiI]\[\d+\]'),
    re.compile(BS * 2 + r'[fgFf][bBiI]\[[^\]]*\]'),
    re.compile(BS * 2 + r'.'),
]
tokre = mt_config.MASKED_TOKEN_RE
loose = re.compile(r"[〔【\[\(（]\s*[TtＴ]\s*([0-9a-fA-F]{8})\s*[〕】\]\)）]")
FW = str.maketrans("０１２３４５６７８９ａｂｃｄｅｆＡＢＣＤＥＦ", "0123456789abcdefABCDEF")
LANGS = [("English", "en"), ("Auto · 自动", "auto"), ("日本語", "ja"), ("한국어", "ko"),
         ("Русский", "ru"), ("Français", "fr"), ("Deutsch", "de"), ("Español", "es"),
         ("Português", "pt"), ("Italiano", "it"), ("ไทย", "th"), ("Tiếng Việt", "vi"),
         ("Bahasa", "id"), ("中文(简)", "zh-CN"), ("中文(繁)", "zh-TW")]

def stable_tok(orig):
    return "〔T" + hashlib.md5(orig.encode("utf-8")).hexdigest()[:8] + "〕"

def canon(s):
    return loose.sub(lambda m: f"〔T{m.group(1).lower()}〕", s.translate(FW))

class Cancel(Exception):
    pass

class _NoCloseBytesIO(io.BytesIO):
    """close() 恒为 no-op：旧引擎脚本丢弃其 stdout wrapper 时，GC 的 flush 保留、
    对底层的 close 拦下——否则 BytesIO 被关死，缓存输出再也读不回来。"""
    def close(self):
        pass

class _StreamCap:
    """worker 线程里的 stdout 代理：整行实时转发到 GUI 日志队列（长任务如 Whisper
    听译能看到进度，不再"假死"）。兼容两类引擎脚本：
    - 新脚本调用 sys.stdout.reconfigure(...) → no-op（str 直通，天然无编码问题）
    - 旧脚本 sys.stdout = TextIOWrapper(sys.stdout.buffer, ...) → 落到 self.buffer
      （BytesIO），跑完后按旧逻辑取末尾行，行为不变
    """
    def __init__(self, q):
        self.q = q
        self.lines = []                        # 已流出的整行（错误路径复用）
        self.buffer = _NoCloseBytesIO()        # 旧引擎替换 stdout 后的落点
        self._buf = ""

    def write(self, s):
        if not isinstance(s, str):
            return len(s)
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.rstrip("\r")
            if line.strip():
                self.lines.append(line)
                self.q.put(("log", "  | " + line))
        return len(s)

    def flush(self):
        if self._buf.strip():
            self.lines.append(self._buf.rstrip())
            self.q.put(("log", "  | " + self._buf.rstrip()))
        self._buf = ""

    def reconfigure(self, **kw):     # 新引擎的 utf-8 reconfigure 在代理上无意义
        pass

    def buf_tail(self, n=6):
        """旧引擎通道（BytesIO）末尾行——成功路径只补这一通道，避免与流式重复。"""
        try:
            self.buffer.seek(0)
            return [l for l in self.buffer.read().decode("utf-8", "replace").splitlines()
                    if l.strip()][-n:]
        except Exception:
            return []

    def tail(self, n=6):
        """新旧两条通道合并取末尾 n 行。"""
        lines = list(self.lines)
        try:
            self.buffer.seek(0)
            lines += [l for l in self.buffer.read().decode("utf-8", "replace").splitlines()
                      if l.strip()]
        except Exception:
            pass
        return [l for l in lines if l.strip()][-n:]

class Pipe:
    """三段式管线；cb(stage, done, total, note)；log(msg)"""
    def __init__(self, src_json, workdir, sl, tl, cancel, cb, log,
                 endpoint=None, api_key=None, api_header=None, auto_names=True, lang="zh",
                 api_type="get", model=None, fallback=None, fallback_endpoint=None):
        self.src, self.work, self.sl, self.tl = src_json, workdir, sl, tl
        self.cancel, self.cb, self.log = cancel, cb, log
        self.api_type = api_type
        self.model = model
        self.endpoint = (endpoint or "").strip() or mt_config.DEFAULT_ENDPOINT
        self.api_key = None if mt_config.builtin_endpoint(self.endpoint) else api_key
        self.api_header = api_header
        self.headers = mt_config.build_headers(self.api_key, api_header)
        self.auto_names = auto_names
        self.fallback = (mt_config.load_env().get("MT_FALLBACK") == "1"
                         if fallback is None else fallback)
        self.fallback_endpoint = (fallback_endpoint or "").strip() or mt_config.DEFAULT_ENDPOINT
        self.policy_skips = 0
        self.fallback_saved = 0
        self.ai_degraded = 0
        self._no_ctx = False
        self.L = S[lang if lang in S else "zh"]

    def load_names(self):
        names = []
        base = mt_config.base_dir()
        for cand in (os.path.join(os.path.dirname(self.src), "names.txt"),
                     os.path.join(base, "names.txt")):
            if os.path.exists(cand):
                with open(cand, encoding="utf-8-sig") as f:
                    for line in f:
                        n = line.strip()
                        if n and not n.startswith("#"):
                            names.append(n)
                break
        return names

    def mask(self, s, tokens, names, name_zh):
        parts = s.split("\n")
        out = []
        for pi, part in enumerate(parts):
            if pi:
                t = stable_tok("\n")
                tokens[t] = "\n"
                out.append(t)
            buf = part
            changed = True
            while changed:
                changed = False
                for pat in MASK_PATTERNS:
                    m = pat.search(buf)
                    if m:
                        t = stable_tok(m.group(0))
                        tokens[t] = m.group(0)
                        buf = buf[:m.start()] + t + buf[m.end():]
                        changed = True
                        break
            for entry in sorted(names, key=len, reverse=True):
                en, _, zh = entry.partition("=")
                if en and en in buf:
                    t = stable_tok(en)
                    tokens[t] = en          # 键还原：永远英文原词
                    if zh:
                        name_zh[en] = zh     # 值还原：中文译名
                    buf = buf.replace(en, t)
            out.append(buf)
        return "".join(out)

    # ---------- 第一段：清洗 ----------
    def clean(self):
        os.makedirs(self.work, exist_ok=True)
        orig = mt_config.load_loose_json(self.src)
        names = self.load_names()
        todo = [k for k, v in orig.items()
                if isinstance(k, str) and k.strip() and not (isinstance(v, str) and v.strip())]
        user_set = {n.partition("=")[0].strip().lower() for n in names}
        if self.auto_names:
            auto = [(w, c) for w, c in mt_config.detect_names(todo, self.sl)
                    if w.lower() not in user_set]
            if not auto and self.sl.split("-")[0].lower() in ("zh", "ko"):
                self.log(self.L["log_zhko"])
            names.extend(w for w, _ in auto)
            if auto:
                self.log(self.L["log_auton"].format(
                    len(auto), ", ".join(f"{w}×{c}" for w, c in auto[:30])))
        elif user_set:
            self.log(self.L["log_auton_off"])
        tokens, name_zh, masked = {}, {}, {}
        for i, k in enumerate(todo):
            if self.cancel.is_set():
                raise Cancel()
            masked[self.mask(k, tokens, names, name_zh)] = ""
            if i % 500 == 0:
                self.cb("clean", i, len(todo), "")
        mp, tp = os.path.join(self.work, "masked.json"), os.path.join(self.work, "tokens.json")
        if os.path.exists(mp):   # 断点：保留旧译文
            with open(mp, encoding="utf-8") as f:
                prev = json.load(f)
            for k in masked:
                if k in prev and isinstance(prev[k], str) and prev[k].strip():
                    masked[k] = prev[k]
        if os.path.exists(tp):
            with open(tp, encoding="utf-8") as f:
                old = json.load(f)
            old.update(tokens)
            tokens = old
        mt_config.dump_json_atomic(mp, masked)
        mt_config.dump_json_atomic(tp, tokens, indent=0)
        mt_config.dump_json_atomic(os.path.join(self.work, "names_map.json"), name_zh, indent=0)
        self.log(self.L["log_clean"].format(len(masked), len(names)))
        return masked, tokens

    # ---------- 端点 ----------
    def _open(self, url):
        req = urllib.request.Request(url, headers=self.headers)
        return urllib.request.urlopen(req, timeout=30)

    def mt_one(self, text, tries=5):
        for a in range(tries):
            if self.cancel.is_set():
                raise Cancel()
            try:
                r = mt_config.translate_once(
                    text, self.sl, self.tl, endpoint=self.endpoint,
                    api_key=self.api_key, api_header=self.api_header,
                    api_type=self.api_type, model=self.model)
                return r
            except Cancel:
                raise
            except mt_config.ApiError as e:
                if e.kind == "fatal":
                    raise                      # 401/402/404：立即终止，不浪费重试
                if e.kind == "skip":
                    # 敏感词被服务方拦截 → 机翻免费端点兜底（不审查内容）
                    self.policy_skips += 1
                    if self.policy_skips == 1:
                        self.log(e.args[0] + "（后续同类拦截不再逐条提示，结束时汇总）")
                    r = self._fallback_translate(text)
                    if r is not None:
                        return r
                    return ""                  # 兜底也失败：留空保原文
                if a == tries - 1:             # retry：退避重试
                    raise
                time.sleep(3 + 3 * a + random.random() * 2)
            except Exception:
                if a == tries - 1:
                    raise
                time.sleep(3 + 3 * a + random.random() * 2)
        return ""

    def _fallback_translate(self, text):
        """主接口内容拦截后，用内置免费机翻端点兜底；成功返回译文，失败返回 None。"""
        if not self.fallback:
            return None
        if self.api_type == "get" and self.endpoint == self.fallback_endpoint:
            return None                        # 主接口已是免费端点，无路可退
        try:
            r = mt_config.translate_once(text, self.sl, self.tl,
                                         endpoint=self.fallback_endpoint,
                                         api_type="get")
            if isinstance(r, str) and r.strip():
                self.fallback_saved += 1
                if self.fallback_saved == 1:
                    self.log("[fallback] 内容拦截 → 已自动改用免费机翻兜底 "
                             "(quality=MT) / blocked string retranslated via free MT")
                return r
        except Exception:
            pass
        return None

    def mt_batch(self, qs, tries=5):
        """多条合并请求——仅内置谷歌端点支持；自定义/AI 接口自动退化为逐条"""
        if self.api_type != "get" or self.endpoint != mt_config.DEFAULT_ENDPOINT:
            return [self.mt_one(q) for q in qs]
        u = (self.endpoint.replace("{sl}", self.sl).replace("{tl}", self.tl)
             .replace("&q={q}", "") + "".join("&q=" + urllib.parse.quote(q) for q in qs))
        for a in range(tries):
            if self.cancel.is_set():
                raise Cancel()
            try:
                with self._open(u) as r:
                    d = json.loads(r.read().decode("utf-8", "replace"))
                if isinstance(d, list) and len(d) == len(qs):
                    out = []
                    for x in d:
                        if isinstance(x, list) and x and isinstance(x[0], str):
                            out.append(x[0])    # [译文, 检测语言]
                        else:
                            out.append(x if isinstance(x, str) else str(x))
                    return out
                raise ValueError("shape")
            except Cancel:
                raise
            except Exception:
                if a == tries - 1:
                    raise
                time.sleep(3 + 3 * a + random.random() * 2)

    # ---------- 第二段：机翻 ----------
    def translate(self, masked, seg=False):
        keys = [k for k, v in masked.items() if not (isinstance(v, str) and v.strip())]
        total, t0, done = len(keys), time.time(), 0
        self.log(self.L["log_trans_s" if seg else "log_trans_b"].format(total))
        if seg:
            segre = re.compile(r"(〔T[0-9a-f]{8}〕)")
            for k in keys:
                if self.cancel.is_set():
                    raise Cancel()
                parts = segre.split(k)
                out = []
                for p in parts:
                    if segre.fullmatch(p) or not p.strip():
                        out.append(p)
                    else:
                        out.append(self.mt_one(p))
                        time.sleep(0.15)
                masked[k] = "".join(out)
                done += 1
                if done % 10 == 0 or done >= total:
                    self._save(masked)
                    self.cb("trans", done, total, self._eta(t0, done, total))
        elif self.api_type == "openai":
            self._translate_ai_batch(masked, keys, t0)
        else:
            B = 8
            gi = 0
            while gi < len(keys):
                if self.cancel.is_set():
                    raise Cancel()
                group = keys[gi:gi + B]
                if len("".join(group)) > 6000:
                    group = group[:max(1, len(group) // 2)]
                try:
                    vals = self.mt_batch(group)
                except Exception:
                    vals = [self.mt_one(g) for g in group]
                for k, v in zip(group, vals):
                    masked[k] = v
                done += len(group)
                gi += len(group)
                if (gi // B) % 2 == 0 or done >= total:
                    self._save(masked)
                    self.cb("trans", done, total, self._eta(t0, done, total))
                time.sleep(0.45 + random.random() * 0.5)
        self._save(masked)
        self.log(self.L["log_trans_ok"].format(done, (time.time() - t0) / 60))
        return masked

    # ---------- AI 批量模式：N 条打包 + 上下文注入 + 分级降级 ----------
    def _ctx_for(self, idx, keys):
        """上下文：同文件顺序的前后各 2 条（掩码态原文），仅供模型参考。"""
        if self._no_ctx:
            return ""
        parts = []
        for j in (idx - 2, idx - 1):
            if j >= 0:
                parts.append(keys[j][:120])
        pre = parts
        post = []
        for j in (idx + 1, idx + 2):
            if j < len(keys):
                post.append(keys[j][:120])
        ctx = ""
        if pre:
            ctx += "前文 prev:\n" + "\n".join(pre) + "\n"
        if post:
            ctx += "后文 next:\n" + "\n".join(post)
        return ctx[:600]

    def _ai_group(self, group, ctxs, depth=0):
        """一组批量翻译：结构错误先重试，仍失败则半组递归，最终逐条。"""
        for attempt in range(3):
            if self.cancel.is_set():
                raise Cancel()
            try:
                return mt_config.translate_batch_openai(
                    group, self.sl, self.tl, self.endpoint, ctxs=ctxs,
                    api_key=self.api_key, api_header=self.api_header,
                    model=self.model)
            except Cancel:
                raise
            except mt_config.ApiError as e:
                if e.kind == "fatal":
                    raise
                if e.kind == "skip":
                    # 整组被拦 → 降级逐条，由 mt_one 精确拦敏感的那条（计数在彼处）
                    return [self.mt_one(g) for g in group]
                if attempt == 2:
                    break
                time.sleep(3 + 3 * attempt + random.random() * 2)
            except ValueError:
                if attempt == 2:
                    break
                time.sleep(1 + attempt)
        if len(group) > 2 and depth < 3:
            h = len(group) // 2
            return (self._ai_group(group[:h], ctxs[:h], depth + 1)
                    + self._ai_group(group[h:], ctxs[h:], depth + 1))
        self.ai_degraded += len(group)
        return [self.mt_one(g) for g in group]

    def _translate_ai_batch(self, masked, keys, t0):
        total = len(keys)
        if total == 0:
            return
        env = mt_config.load_env()
        self._no_ctx = env.get("MT_CONTEXT", "1") == "0"
        self.ai_degraded = 0
        pos = {k: i for i, k in enumerate(keys)}
        B = 24
        gi = 0
        while gi < len(keys):
            if self.cancel.is_set():
                raise Cancel()
            group = keys[gi:gi + B]
            while len(group) > 1 and len("".join(group)) > 9000:
                group = group[:max(1, len(group) // 2)]
            ctxs = [self._ctx_for(pos[k], keys) for k in group]
            vals = self._ai_group(group, ctxs)
            for k, v in zip(group, vals):
                masked[k] = v
            gi += len(group)
            self._save(masked)
            self.cb("trans", gi, total, self._eta(t0, gi, total))
            time.sleep(0.4 + random.random() * 0.3)
        if self.ai_degraded:
            self.log(f"[ai-batch] {self.ai_degraded} 条降级为逐条翻译（模型结构输出不符）")

    def _save(self, masked):
        mt_config.dump_json_atomic(os.path.join(self.work, "masked.json"), masked)

    def _eta(self, t0, done, total):
        r = done / (time.time() - t0)
        return self.L["log_speed"].format(r, (total - done) / r / 60) if r > 0 else self.L["log_calc"]

    # ---------- 第三段：回填 ----------
    def apply(self, masked, tokens, auto_seg_sweep=True):
        try:
            with open(os.path.join(self.work, "names_map.json"), encoding="utf-8") as f:
                name_zh = json.load(f)
        except FileNotFoundError:
            name_zh = {}

        def key_of(k):
            return tokre.sub(lambda m: tokens.get(m.group(0), m.group(0)), canon(k))

        result = {}
        for round_ in range(2):
            ok = drop_tok = drop_nl = 0
            result = {}
            for k, v in list(masked.items()):
                v = mt_config.repair_value(v)   # 修复历史批量解析污染值
                masked[k] = v
                if not (isinstance(v, str) and v.strip()):
                    continue
                ktoks = tokre.findall(k)
                canonical = canon(v)
                if Counter(ktoks) != Counter(tokre.findall(canonical)):
                    drop_tok += 1
                    masked[k] = ""
                    continue
                en = key_of(k)
                zh = mt_config.restore_masked_translation(k, canonical, tokens, name_zh, self.tl)
                if en.count("\n") != zh.count("\n"):
                    drop_nl += 1
                    masked[k] = ""
                    continue
                result[k] = zh
                ok += 1
            self.cb("apply", ok, max(ok + drop_tok + drop_nl, 1), "")
            self.log(self.L["log_apply"].format(ok, drop_tok, drop_nl))
            if not auto_seg_sweep or (drop_tok + drop_nl) == 0 or round_ == 1:
                break
            self.log(self.L["log_seg"])
            masked = self.translate(masked, seg=True)
        orig = mt_config.load_loose_json(self.src)
        out = {k: mt_config.repair_value(v) for k, v in orig.items()}
        for k, zh in result.items():
            out[key_of(k)] = zh
        dst = os.path.splitext(self.src)[0] + "_translated.json"
        mt_config.dump_json_atomic(dst, out, indent=2)
        self._save(masked)
        return dst, ok, drop_tok + drop_nl

    def run(self):
        masked, tokens = self.clean()
        if not masked:
            # 全部条目已有译文：原样输出（loose 解析与 repair 同主管线，含注释/污染值也能走通）
            orig = mt_config.load_loose_json(self.src)
            out = {k: mt_config.repair_value(v) for k, v in orig.items()}
            dst = os.path.splitext(self.src)[0] + "_translated.json"
            mt_config.dump_json_atomic(dst, out, indent=2)
            self.log(self.L["no_trans"])
            return dst, 0, 0
        masked = self.translate(masked)
        if self.policy_skips:
            msg = (f"[safety-policy] {self.policy_skips} blocked by content policy"
                   f" / {self.policy_skips} 条被内容策略拦截")
            if self.fallback_saved:
                msg += (f"；其中 {self.fallback_saved} 条已由免费机翻兜底重译"
                        f" / {self.fallback_saved} salvaged via free MT")
            else:
                msg += "，保持原文 / kept as original"
            self.log(msg)
        return self.apply(masked, tokens)

# ---------------- GUI ----------------
LIGHT = {
    "bg": "#eaf0f2", "surface": "#ffffff", "fg": "#172b34", "hint": "#526771",
    "border": "#cad7db", "accent": "#146e60", "accent_hover": "#0e5a4e",
    "accent_text": "#ffffff", "drop_bg": "#e4f2ee", "drop_fg": "#205a51",
    "drop_border": "#a2c7be", "active": "#e4edef", "ok": "#17664c", "err": "#a62c3c",
    "log_bg": "#f4f7f8", "log_fg": "#243b45", "rail": "#142d37",
    "rail_fg": "#e9f2f2", "rail_hint": "#b0c6ca", "rail_active": "#28515a",
    "button": "#f1f6f5", "button_disabled": "#e2ebed", "accent_press": "#0c4e44",
    "rail_button": "#203e48", "rail_press": "#1b3741",
}
DARK = {
    "bg": "#17252b", "surface": "#21333b", "fg": "#edf4f4", "hint": "#bacbd0",
    "border": "#3b555e", "accent": "#80d7c4", "accent_hover": "#a3e6d7",
    "accent_text": "#132b2f", "drop_bg": "#253f43", "drop_fg": "#c0ece2",
    "drop_border": "#507b78", "active": "#304953", "ok": "#9bdfba", "err": "#ff9aa5",
    "log_bg": "#14242a", "log_fg": "#dbe8ea", "rail": "#102128",
    "rail_fg": "#e9f2f2", "rail_hint": "#b0c6ca", "rail_active": "#29515a",
    "button": "#293d44", "button_disabled": "#293b42", "accent_press": "#65bca8",
    "rail_button": "#1b343d", "rail_press": "#1c3a44",
}

API_TYPES = [("MT · GET", "get"), ("AI · OpenAI", "openai")]
EXTERNAL_ENGINES = {
    "engines/comic_extract.py", "engines/comic_apply.py",
    "engines/unity_extract.py", "engines/unity_apply.py",
}
REVIEW_LIMIT = 2000
PAGES = (
    ("tab_quick", "quick_intro"),
    ("tab_game", "game_intro"),
    ("tab_media", "media_intro"),
    ("tab_comic", "comic_intro"),
    *([("tab_interest", "interest_intro")] if interest is not None else []),
    ("tab_cfg", "settings_intro"),
    ("tab_lib", "lib_title"),
    ("tab_review", "rv_title"),
    ("tab_components", "components_intro"),
    ("tab_tasks", "tasks_intro"),
)

# 回车可直接开始翻译的板块：快速翻译 / 游戏汉化 / 音视频 / 漫画
_TRANSLATE_PAGES = tuple(i for i, (k, _) in enumerate(PAGES)
                         if k in ("tab_quick", "tab_game", "tab_media", "tab_comic"))


def _button_surface_png(size, radius, fill, stroke, weight):
    """Draw an antialiased RGBA tile for ttk's nine-slice button element."""
    import math
    import struct
    import zlib

    def rgb(color):
        return tuple(bytes.fromhex(color[1:]))

    def png_chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    fill, stroke = rgb(fill), rgb(stroke)
    center = (size - 1) / 2
    flat = size / 2 - radius
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            dx, dy = abs(x - center) - flat, abs(y - center) - flat
            distance = math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius
            alpha = max(0, min(1, 0.5 - distance))
            inside = max(0, min(1, 0.5 - distance - weight)) / alpha if alpha else 0
            rows.extend(round(edge + (color - edge) * inside) for color, edge in zip(fill, stroke))
            rows.append(round(alpha * 255))
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(rows))
            + png_chunk(b"IEND", b""))


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.cancel = threading.Event()
        self.worker = None
        self.task = None
        self.src_file = None
        self.out_file = None
        self.media_output = None
        self.output_languages = None
        self.pending_languages = None
        self.game_path = None
        self.game_engine = None
        self.game_extract_script = None
        self.apply_script = None
        self.stage = ("waiting", (), "accent")
        self.text_widgets = []
        self.button_images = {}
        self.button_palette = None
        env = mt_config.load_env()
        self.lang = env.get("MT_LANG", "zh")
        if self.lang not in S:
            self.lang = "zh"
        self.theme = env.get("MT_THEME", "light")
        if self.theme not in ("dark", "light"):
            self.theme = "light"
        self.pal = DARK if self.theme == "dark" else LIGHT
        self.bg_path = env.get("MT_BG", "")
        self._bg_after = None
        self.library = self._library_load()
        self._apply_theme()
        self._build(env)
        self._apply_widget_colors()
        self.root.protocol("WM_DELETE_WINDOW", self.request_close)
        self.root.after(100, self._poll)

    def confirm_close(self, updating=False):
        if self.task == "video":
            if not updating and not self.cancel.is_set() and messagebox.askyesno(
                    "OmniTrans", "退出前需要停止导出。现在取消导出？" if self.lang == "zh" else
                    "Stop the export before closing?", parent=self.root):
                self.cancel_now()
            return False
        if self.task:
            if updating or not messagebox.askyesno(
                    "OmniTrans", "任务仍在运行，确定退出？" if self.lang == "zh" else
                    "A task is running. Exit anyway?", parent=self.root):
                return False
        if self.review_dirty:
            save = messagebox.askyesnocancel(
                "OmniTrans", "退出前保存译文微调的修改？" if self.lang == "zh" else
                "Save your translation edits before exiting?", parent=self.root)
            if save is None:
                return False
            if save:
                self.rv_save()
                if self.review_dirty:
                    return False
        for child in self.root.winfo_children():
            editor = getattr(child, "studio_editor", None)
            if editor is not None:
                editor.close()
                if child.winfo_exists():
                    return False
            elif updating and isinstance(child, tk.Toplevel):
                return False
        return not (updating and self.task)

    def request_close(self):
        if self.confirm_close():
            self.root.destroy()

    def T(self, key):
        return S[self.lang][key]

    def _label(self, parent, key, **options):
        widget = ttk.Label(parent, text=self.T(key), **options)
        self.text_widgets.append((widget, key))
        return widget

    def _button(self, parent, key, command, **options):
        if parent.cget("style") == "Surface.TFrame":
            options["style"] = "Panel." + options.get("style", "TButton")
        widget = ttk.Button(parent, text=self.T(key), command=command, **options)
        self.text_widgets.append((widget, key))
        return widget

    def _apply_theme(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        pal = self.pal
        self.lang_font = ("Microsoft YaHei UI" if self.lang == "zh" else "Segoe UI", 10)
        face = self.lang_font[0]
        self.root.configure(bg=pal["bg"])
        st.configure(".", font=self.lang_font, foreground=pal["fg"], background=pal["bg"],
                     bordercolor=pal["border"], lightcolor=pal["border"], darkcolor=pal["border"],
                     focuscolor=pal["accent"])
        st.configure("Surface.TFrame", background=pal["surface"])
        st.configure("Rail.TFrame", background=pal["rail"])
        st.configure("Rail.TLabel", background=pal["rail"], foreground=pal["rail_hint"])
        st.configure("Brand.TLabel", background=pal["rail"], foreground=pal["rail_fg"],
                     font=("Segoe UI", 16, "bold"))
        st.configure("Title.TLabel", font=(face, 18, "bold"))
        st.configure("Section.TLabel", background=pal["surface"], font=(face, 11, "bold"))
        st.configure("Hint.TLabel", foreground=pal["hint"])
        st.configure("Surface.TLabel", background=pal["surface"])
        st.configure("SurfaceHint.TLabel", background=pal["surface"], foreground=pal["hint"])
        st.map("TRadiobutton", background=[("active", pal["bg"])],
               foreground=[("disabled", pal["hint"]), ("active", pal["accent"])])
        st.configure("Surface.TCheckbutton", background=pal["surface"])
        st.map("Surface.TCheckbutton", background=[("active", pal["surface"])])
        st.configure("Drop.TFrame", background=pal["drop_bg"])
        st.configure("Drop.TLabel", background=pal["drop_bg"], foreground=pal["drop_fg"])
        st.configure("DropTitle.TLabel", background=pal["drop_bg"], foreground=pal["drop_fg"],
                     font=(face, 12, "bold"))
        st.configure("FileMark.TLabel", background=pal["drop_fg"], foreground=pal["surface"],
                     padding=(9, 7), font=("Consolas", 11, "bold"))
        self._apply_button_styles(st)
        st.configure("TEntry", fieldbackground=pal["surface"], padding=(6, 3))
        st.configure("TCombobox", fieldbackground=pal["surface"], padding=(5, 3),
                     arrowcolor=pal["fg"])
        st.map("TCombobox", fieldbackground=[("readonly", pal["surface"])],
               selectbackground=[("readonly", pal["surface"])],
               selectforeground=[("readonly", pal["fg"])])
        st.configure("Horizontal.TProgressbar", thickness=6, background=pal["accent"],
                     troughcolor=pal["border"], borderwidth=0, lightcolor=pal["accent"],
                     darkcolor=pal["accent"])
        st.configure("Treeview", background=pal["surface"], foreground=pal["fg"],
                     fieldbackground=pal["surface"], rowheight=29)
        st.configure("Treeview.Heading", background=pal["active"],
                     foreground=pal["fg"], font=(face, 10, "bold"), padding=(6, 4))
        st.map("Treeview", background=[("selected", pal["drop_fg"])],
               foreground=[("selected", pal["surface"])])
        st.map("Treeview.Heading", background=[("active", pal["active"])])
        st.configure("Workspace.TNotebook", borderwidth=0, tabmargins=0)
        st.layout("Workspace.TNotebook.Tab", [])

    def _apply_button_styles(self, style):
        pal = self.pal
        style.configure("TButton", foreground=pal["fg"], padding=(13, 6))
        style.configure("Accent.TButton", foreground=pal["accent_text"],
                        padding=(16, 6), font=(self.lang_font[0], 10, "bold"))
        style.configure("Nav.TButton", foreground=pal["rail_fg"], anchor="w", padding=(11, 8))
        style.configure("RailAction.TButton", foreground=pal["rail_fg"], padding=(9, 6))
        for names, backdrop, muted in (
            (("TButton", "Accent.TButton"), "bg", "hint"),
            (("Panel.TButton", "Panel.Accent.TButton"), "surface", "hint"),
            (("Nav.TButton", "RailAction.TButton"), "rail", "rail_hint"),
        ):
            for name in names:
                # Tk paints the widget background underneath transparent image pixels.
                style.configure(name, background=pal[backdrop])
                style.map(name, background=[("disabled", pal[backdrop]),
                                            ("!disabled", pal[backdrop])],
                          foreground=[("disabled", pal[muted])])
        if self.button_palette == self.theme:
            return

        skins = (
            ("TButton", "action", 8, "button", "active", "border", "button", "border", "accent"),
            ("Accent.TButton", "primary", 10, "accent", "accent_hover", "accent_press",
             "accent", None, "accent_text"),
            ("Nav.TButton", "navigation", 9, "rail", "rail_button", "rail_press",
             "rail_active", None, "rail_hint"),
            ("RailAction.TButton", "utility", 8, "rail_button", "rail_active", "rail_press",
             "rail_button", None, "rail_hint"),
        )
        scale = self.root.winfo_fpixels("1i") / 96
        for name, role, corner, normal, hover, press, select, outline, focus in skins:
            radius = max(6, round(corner * scale))
            edge = radius + 2
            disabled = "button_disabled" if name in ("TButton", "Accent.TButton") else "rail_button"
            states = (
                (("disabled",), disabled, None, 0),
                (("pressed", "focus"), press, focus, 2),
                (("selected", "focus"), select, focus, 2),
                (("active", "focus"), hover, focus, 2),
                (("focus",), normal, focus, 2),
                (("pressed",), press, outline, 1),
                (("selected",), select, outline, 1),
                (("active",), hover, outline, 1),
                ((), normal, outline, 1),
            )
            images = []
            for state, background, border, width in states:
                data = _button_surface_png(2 * edge + 10, radius, pal[background],
                                           pal[border or background], width)
                image_key = (role, state)
                if image_key not in self.button_images:
                    self.button_images[image_key] = tk.PhotoImage(master=self.root)
                photo = self.button_images[image_key]
                photo.configure(data=data, format="png")
                images.append((*state, photo))
            element = f"Omni.{role}.surface"
            if element not in style.element_names():
                style.element_create(element, "image", images[-1][0], *images[:-1],
                                     border=edge, padding=0, width=0, height=0, sticky="nsew")
                style.layout(name, [(element, {"sticky": "nsew", "children": [
                    ("Button.padding", {"sticky": "nsew", "children": [
                        ("Button.label", {"sticky": "nsew"})
                    ]})
                ]})])
        self.button_palette = self.theme

    def _apply_widget_colors(self):
        pal = self.pal
        self.logbox.configure(bg=pal["log_bg"], fg=pal["log_fg"],
                              selectbackground=pal["drop_fg"], selectforeground=pal["surface"],
                              highlightbackground=pal["border"], highlightcolor=pal["accent"])
        self._log_menu.configure(bg=pal["surface"], fg=pal["fg"],
                                 activebackground=pal["active"], activeforeground=pal["fg"])
        self._paint_stage()
        if isinstance(self.drop, tk.Canvas):
            self.drop.configure(bg=pal["drop_bg"], highlightbackground=pal["drop_border"])
            self._render_drop_image()

    def _paint_stage(self):
        key, args, tone = self.stage
        if key == "progress":
            phase, done, total, pct = args
            text = f"{self.T(phase)}  {done}/{total}  ({pct}%)"
        else:
            text = self.T(key).format(*args)
        if tone == "err":
            text = "❌ " + text
        self.stage_var.set(text)
        self.lbl_stage.configure(foreground=self.pal[tone])

    def _set_stage(self, key, *args, tone="accent"):
        self.stage = (key, args, tone)
        self._paint_stage()

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.pal = DARK if self.theme == "dark" else LIGHT
        mt_config.save_env({"MT_THEME": self.theme})
        self._apply_theme()
        self._apply_widget_colors()
        self._update_theme_button()

    def _update_theme_button(self):
        self.theme_btn.configure(text=self.T("app_light" if self.theme == "dark" else "app_dark"))

    def _build_drop_card(self, parent):
        if self._bg_after is not None:
            self.root.after_cancel(self._bg_after)
            self._bg_after = None
        if getattr(self, "drop", None) is not None:
            self.drop.destroy()
        use_img = bool(self.bg_path) and mt_config.check_pillow()
        if use_img:
            self.drop = tk.Canvas(parent, height=92, highlightthickness=1,
                                  highlightbackground=self.pal["drop_border"],
                                  bg=self.pal["drop_bg"], cursor="hand2")
            self.drop.bind("<Configure>", self._on_drop_resize)
            targets = (self.drop,)
        else:
            self.drop = ttk.Frame(parent, style="Drop.TFrame", padding=(13, 20))
            mark = ttk.Label(self.drop, text="JSON", style="FileMark.TLabel")
            mark.pack(side="left")
            self.drop_label = ttk.Label(self.drop, style="DropTitle.TLabel")
            self.drop_label.pack(side="left", padx=(12, 0))
            targets = (self.drop, mark, self.drop_label)
        self.drop.pack(fill="x")
        for target in targets:
            target.configure(cursor="hand2")
            target.bind("<Button-1>", lambda e: self.pick())
        self._update_drop_text()

    def _update_drop_text(self):
        if isinstance(self.drop, tk.Canvas):
            self._on_drop_resize(None)
        else:
            self.drop_label.configure(text=self.T("drop" if self._has_dnd() else "drop_nodnd"))

    def _has_dnd(self):
        return HAS_DND and hasattr(self.root, "drop_target_register")

    def _on_drop_resize(self, event):
        if self._bg_after is not None:
            self.root.after_cancel(self._bg_after)
        self._bg_after = self.root.after(150, self._render_drop_image)

    def _render_drop_image(self):
        """把 MT_BG 图片 cover-fit 绘制到投放 Canvas + 蒙层 + 提示文字"""
        self._bg_after = None
        cv = self.drop
        if not isinstance(cv, tk.Canvas) or not self.bg_path:
            return
        try:
            from PIL import Image, ImageTk
            with Image.open(self.bg_path) as fh:
                img = fh.copy()                  # 句柄即开即关，避免锁住文件
        except Exception as e:
            self.log(f"[bg] 背景图加载失败，回退普通卡片 / failed to load: {e}")
            self.bg_path = ""
            self._build_drop_card(self._drop_host)
            return
        w = max(cv.winfo_width(), 200)
        h = max(cv.winfo_height(), 92)
        iw, ih = img.size
        scale = max(w / iw, h / ih)
        nw, nh = int(iw * scale) + 1, int(ih * scale) + 1
        img = img.resize((nw, nh), Image.LANCZOS)
        left, top = (nw - w) // 2, (nh - h) // 2
        img = img.crop((left, top, left + w, top + h))
        photo = ImageTk.PhotoImage(img)
        cv.delete("all")
        cv._bgphoto = photo                      # 防 GC
        cv.create_image(0, 0, image=photo, anchor="nw")
        cv.create_rectangle(0, 0, w, h, fill="#0b0e16", stipple="gray50",
                            outline="")
        cv.create_text(16, h // 2, anchor="w",
                       text=self.T("drop" if self._has_dnd() else "drop_nodnd"), fill="#ffffff",
                       font=(self.lang_font[0], 12, "bold"))

    # ---------------- 背景图设置 ----------------
    BG_NORMAL_MAX = 1600          # 标准化：最长边上限（投放卡渲染上限的 2 倍余量）
    BG_NORMAL_DPI = (96, 96)      # 统一分辨率参数

    def _hex_rgb(self, hx):
        hx = hx.lstrip("#")
        return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))

    def _normalize_bg(self, src):
        """背景图导入标准化：EXIF 转正 → 压平透明（垫当前主题底色）→ RGB
        → 最长边 ≤1600 LANCZOS 缩放 → 96 DPI → PNG/JPEG 择小存储。
        返回标准化文件路径；失败抛异常。"""
        from PIL import Image, ImageOps
        with Image.open(src) as fh:              # copy 全量读入并立即关闭句柄
            img = fh.copy()                      # （Windows 下残留句柄会锁文件）
        src_kb = os.path.getsize(src) / 1024
        ow, oh = img.size
        try:                                   # 手机照片按 EXIF 方向转正
            t = ImageOps.exif_transpose(img)
            if t is not None:
                img = t
        except Exception:
            pass
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            base = Image.new("RGBA", img.size, self._hex_rgb(self.pal["bg"]) + (255,))
            base.alpha_composite(img)
            img = base.convert("RGB")
        else:
            img = img.convert("RGB")
        w, h = img.size
        scale = min(1.0, self.BG_NORMAL_MAX / max(w, h))
        if scale < 1.0:
            img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))),
                             Image.LANCZOS)
        stem = os.path.join(mt_config.base_dir(), "bg_image.omnitrans")
        p_png, p_jpg = stem + ".png", stem + ".jpg"
        img.save(p_png, dpi=self.BG_NORMAL_DPI)
        img.save(p_jpg, quality=88, dpi=self.BG_NORMAL_DPI)
        keep, drop = (p_png, p_jpg) if os.path.getsize(p_png) <= os.path.getsize(p_jpg) \
            else (p_jpg, p_png)
        try:
            os.remove(drop)
        except OSError:
            pass
        self.log(f"[bg] 标准化 {ow}x{oh} {src_kb:.0f}KB → "
                 f"{img.size[0]}x{img.size[1]} {os.path.getsize(keep)/1024:.0f}KB "
                 f"({os.path.basename(keep)}, RGB, 96dpi) / normalized")
        return keep

    def bg_pick(self):
        if not mt_config.check_pillow():
            if not messagebox.askyesno("Pillow", self.T("bg_pillow_q")):
                self.log("[bg] 用户取消安装 Pillow")
                return
            self.log("[bg] 正在安装 Pillow…")
            ok, msg = mt_config.install_pillow()
            if not ok:
                messagebox.showerror(self.T("bg_pillow_fail"), msg)
                return
        p = filedialog.askopenfilename(title=self.T("bg_title"),
                                       filetypes=[("Image", "*.png *.jpg *.jpeg *.webp *.bmp"),
                                                  ("All files", "*.*")])
        if not p:
            return
        try:
            norm = self._normalize_bg(p)
        except Exception as e:
            messagebox.showerror(self.T("error"), f"{p}\n{e}")
            return
        self.bg_path = norm
        mt_config.save_env({"MT_BG": norm})
        self.bg_name_var.set(os.path.basename(p))
        self._build_drop_card(self._drop_host)
        self.log(f"[bg] 背景图已设置: {os.path.basename(p)}")

    def bg_clear(self):
        # 一并清掉标准化产物（只删本工具生成的）
        for ext in (".png", ".jpg"):
            p = os.path.join(mt_config.base_dir(), "bg_image.omnitrans" + ext)
            if self.bg_path and os.path.abspath(self.bg_path) == os.path.abspath(p)                     and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        self.bg_path = ""
        mt_config.save_env({"MT_BG": ""})     # 空值 = 删除该行
        self.bg_name_var.set(self.T("bg_none"))
        self._build_drop_card(self._drop_host)
        self.log("[bg] 背景图已清除")

    # ---------------- 图书馆（本地翻译记录） ----------------
    def _library_path(self):
        return os.path.join(mt_config.base_dir(), "library.json")

    def _library_load(self):
        try:
            with open(self._library_path(), encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("games"), list):
                return d
        except Exception:
            pass
        return {"games": []}

    def _library_save(self):
        try:
            mt_config.dump_json_atomic(self._library_path(), self.library)
        except Exception as e:
            self.log(f"[library] 保存失败: {e}")

    @staticmethod
    def _game_title_of(src_file, game_path):
        """提取游戏名：游戏目录名优先；否则源文件名去掉管线后缀"""
        if game_path:
            return os.path.basename(os.path.abspath(game_path).rstrip("/\\"))
        b = os.path.basename(src_file or "")
        for suf in ("_extracted_translated.json", "_extracted.json",
                    "_translated.json", ".json"):
            if b.lower().endswith(suf):
                b = b[:-len(suf)]
                break
        return b or "Untitled"

    def library_add(self, src_file, ok, drop):
        """翻译完成 → 收录/更新条目"""
        name = self._game_title_of(src_file, self.game_path)
        eng_key = self.game_engine or ""
        eng_name = (mt_config.ENGINES.get(eng_key, {}) or {}).get("name", eng_key or "?")
        entry = next((g for g in self.library["games"] if g.get("name") == name), None)
        if entry is None:
            entry = {"name": name, "applied": False}
            self.library["games"].insert(0, entry)
        entry.update({
            "engine": eng_key, "engine_name": eng_name,
            "translated": ok, "skipped": drop,
            "translated_at": time.strftime("%Y-%m-%d %H:%M"),
            "game_path": self.game_path or "",
            "output": src_file or "",
        })
        # 兴趣标签：进馆时按规则自动补上（之前手动加的、移除过的都保留）
        entry["sl"], entry["tl"] = self.output_languages or self._languages()
        if interest is not None:
            entry["kind"] = interest.kind_of(eng_key, self.game_path)
            interest.retag(entry, self._interest_rules())
        self._library_save()
        self._library_refresh()
        self.log(f"[library] 已收录「{name}」（{eng_name}，{ok} 条）")

    def library_mark_applied(self, game_path):
        name = self._game_title_of(None, game_path)
        entry = next((g for g in self.library["games"] if g.get("name") == name), None)
        if entry:
            entry["applied"] = True
            entry["applied_at"] = time.strftime("%Y-%m-%d %H:%M")
            self._library_save()
            self._library_refresh()

    def _library_refresh(self):
        t = getattr(self, "lib_tree", None)
        if t is None:
            return
        for iid in t.get_children():
            t.delete(iid)
        for i, g in enumerate(self.library["games"]):
            st = self.T("lib_st_applied") if g.get("applied") else self.T("lib_st_done")
            tags = "、".join(interest.active_tags(g)) if interest is not None else ""
            t.insert("", "end", iid=f"lib{i}", values=(
                g.get("name", "?"), tags, g.get("engine_name", "?"),
                st, g.get("translated", 0), (g.get("translated_at") or "")[5:]))
        if not self.library["games"]:
            t.insert("", "end", iid="libempty", values=(self.T("lib_empty"), "", "", "", ""))

    def _lib_selected(self):
        sel = self.lib_tree.selection()
        if not sel or sel[0] == "libempty":
            messagebox.showinfo("Info", self.T("lib_sel"))
            return None
        idx = int(sel[0][3:])
        return self.library["games"][idx] if idx < len(self.library["games"]) else None

    def lib_open_game(self):
        g = self._lib_selected()
        if g and g.get("game_path") and os.path.isdir(g["game_path"]):
            os.startfile(g["game_path"])
        elif g:
            self.lib_open_out()

    def lib_open_out(self):
        g = self._lib_selected()
        if not g:
            return
        p = g.get("output", "")
        d = p if os.path.isdir(p) else os.path.dirname(p)
        if d and os.path.isdir(d):
            os.startfile(d)

    def lib_delete(self):
        g = self._lib_selected()
        if not g:
            return
        # 防误点：删除只是移除记录，但仍需二次确认（一键误删历史记录找不回来）
        if not messagebox.askyesno(self.T("lib_del_t"),
                                   self.T("lib_del_b").format(g.get("name", "?"))):
            return
        self.library["games"] = [x for x in self.library["games"] if x is not g]
        self._library_save()
        self._library_refresh()
        self.log(f"[library] 已删除记录「{g.get('name', '?')}」")

    # ---------------- 译文微调 ----------------
    def rv_load(self, path=None):
        if path is None:
            path = self.out_file
            if not path or not os.path.isfile(path):
                from pathlib import Path
                recent = max(Path(mt_config.base_dir()).glob("*_translated.json"),
                             key=lambda p: p.stat().st_mtime_ns, default=None)
                path = str(recent) if recent else self._choose_translation()
        if not path or not os.path.exists(path):
            return
        try:
            d = mt_config.load_loose_json(path)
        except Exception as e:
            messagebox.showerror(self.T("error"), str(e))
            return
        self.review_data = [[k, v if isinstance(v, str) else ""] for k, v in d.items()]
        self.review_path = path
        self.review_dirty = 0
        self.rv_dirty_var.set("")
        self.rv_save_btn.config(state="normal" if self.review_data else "disabled")
        self.rv_search_var.set("")
        self.log(f"[review] 已加载 {os.path.basename(path)}（{len(self.review_data)} 条）")

    def rv_refresh(self):
        t = self.rv_tree
        for iid in t.get_children():
            t.delete(iid)
        kw = self.rv_search_var.get().strip().lower()
        shown = 0
        for i, (o, z) in enumerate(self.review_data):
            if kw and kw not in o.lower() and kw not in z.lower():
                continue
            if shown == REVIEW_LIMIT:
                break
            t.insert("", "end", iid=f"r{i}", values=(o[:120], z[:120]))
            shown += 1
        self._review_status()

    def _review_status(self):
        total = len(self.review_data)
        if self.review_path is None:
            text = self.T("rv_none")
        elif self.rv_search_var.get().strip():
            text = self.T("rv_filtered").format(os.path.basename(self.review_path),
                                                 len(self.rv_tree.get_children()), total)
        elif total > REVIEW_LIMIT:
            text = self.T("rv_limit").format(total, REVIEW_LIMIT)
        else:
            text = self.T("rv_path").format(os.path.basename(self.review_path), total)
        self.rv_path_var.set(text)

    def rv_edit(self):
        sel = self.rv_tree.selection()
        if not sel or not self.review_data:
            return
        idx = int(sel[0][1:])
        orig, zh = self.review_data[idx]
        win = tk.Toplevel(self.root)
        win.title(self.T("rv_edit_t"))
        win.geometry("760x420")
        win.transient(self.root)
        win.configure(bg=self.pal["bg"])
        ttk.Label(win, text=self.T("rv_orig")).pack(anchor="w", padx=10, pady=(8, 0))
        colors = {"bg": self.pal["surface"], "fg": self.pal["fg"],
                  "insertbackground": self.pal["fg"], "font": self.lang_font}
        to = tk.Text(win, height=6, wrap="word", **colors)
        to.pack(fill="x", padx=10)
        to.insert("1.0", orig)
        to.config(state="disabled")
        ttk.Label(win, text=self.T("rv_new")).pack(anchor="w", padx=10, pady=(8, 0))
        tz = tk.Text(win, height=8, wrap="word", **colors)
        tz.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        tz.insert("1.0", zh)

        def save():
            new = tz.get("1.0", "end-1c")
            self.review_data[idx][1] = new
            if new != zh:
                self.review_dirty += 1
                self.rv_dirty_var.set(self.T("rv_dirty").format(self.review_dirty))
            if self.rv_tree.exists(sel[0]):
                self.rv_tree.item(sel[0], values=(orig[:120], new[:120]))
            win.destroy()

        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(btns, text=self.T("rv_ok"), command=save,
                   style="Accent.TButton").pack(side="left")
        ttk.Button(btns, text=self.T("rv_cancel"), command=win.destroy).pack(
            side="left", padx=8)
        # 键盘：Ctrl+Enter 保存（Enter 保留换行输入），Esc 取消
        tz.bind("<Control-Return>", lambda e: (save(), "break")[1])
        win.bind("<Escape>", lambda e: win.destroy())
        tz.focus_set()

    def rv_save(self):
        if not self.review_path or not self.review_data:
            return
        out = {k: v for k, v in self.review_data}
        try:
            mt_config.dump_json_atomic(self.review_path, out, indent=2)
        except Exception as e:
            messagebox.showerror(self.T("error"), str(e))
            return
        msg = self.T("rv_saved").format(self.review_path, len(out), self.review_dirty)
        self.log(f"[review] {msg}")
        self.review_dirty = 0
        self.rv_dirty_var.set("")
        messagebox.showinfo(self.T("msg_saved"), msg)

    def _build(self, env):
        self.root.title(self.T("title"))
        self.root.geometry("1040x760")
        self.root.minsize(850, 680)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        rail = ttk.Frame(self.root, padding=(14, 22, 14, 18), style="Rail.TFrame")
        rail.grid(row=0, column=0, sticky="ns")
        ttk.Label(rail, text="OmniTrans", style="Brand.TLabel").pack(anchor="w", padx=9)
        self._label(rail, "workbench", style="Rail.TLabel").pack(anchor="w", padx=9, pady=(2, 23))
        self.nav_buttons = []
        for i, (key, _) in enumerate(PAGES):
            button = self._button(rail, key, lambda page=i: self._show_page(page),
                                  style="Nav.TButton", width=18)
            button.pack(fill="x", pady=2)
            self.nav_buttons.append(button)
            self.root.bind(f"<Control-Key-{(i + 1) % 10}>", lambda e, page=i: self._show_page(page))
        rail_tools = ttk.Frame(rail, style="Rail.TFrame")
        rail_tools.pack(side="bottom", fill="x")
        self.theme_btn = ttk.Button(rail_tools, command=self.toggle_theme,
                                    style="RailAction.TButton", width=0)
        self.theme_btn.pack(side="left", fill="x", expand=True, padx=(0, 7))
        self.lang_btn = self._button(rail_tools, "lang_btn", self.toggle_lang,
                                     style="RailAction.TButton", width=0)
        self.lang_btn.pack(side="right")
        self._update_theme_button()

        work = ttk.Frame(self.root, padding=(18, 15, 18, 14))
        work.grid(row=0, column=1, sticky="nsew")
        work.columnconfigure(0, weight=1)
        work.rowconfigure(1, weight=1)
        header = ttk.Frame(work, padding=(2, 0, 2, 12))
        header.grid(row=0, column=0, sticky="ew")
        headline = ttk.Frame(header)
        headline.pack(fill="x")
        self.page_title = ttk.Label(headline, style="Title.TLabel")
        self.page_title.pack(side="left",anchor="w")
        self.update_btn = self._button(headline, "check_update", lambda: app_updates.prompt(self))
        self.update_btn.pack(side="right")
        ttk.Label(headline, text="v" + app_updates.VERSION, style="Hint.TLabel").pack(side="right",padx=9)
        self.page_caption = ttk.Label(header, style="Hint.TLabel", justify="left")
        self.page_caption.pack(anchor="w", fill="x", pady=(3, 0))
        header.bind("<Configure>", lambda e: self.page_caption.configure(wraplength=e.width - 8))

        self.nb = ttk.Notebook(work, style="Workspace.TNotebook", takefocus=False)
        self.nb.grid(row=1, column=0, sticky="nsew")
        self._recognition_hosts = {}
        self._input_labels = {}
        builders = {"tab_quick": self._build_quick, "tab_game": self._build_game,
                    "tab_media": self._build_media, "tab_comic": self._build_comic,
                    "tab_interest": self._build_interest, "tab_cfg": self._build_settings,
                    "tab_lib": self._build_library, "tab_review": self._build_review,
                    "tab_components": self._build_components, "tab_tasks": self._build_tasks}
        for key, _ in PAGES:
            build = builders[key]
            page = ttk.Frame(self.nb)
            self.nb.add(page)
            if build == self._build_settings:
                build(page, env)
            else:
                build(page)
        self.nb.bind("<<NotebookTabChanged>>", self._sync_page)
        self._sync_page()
        self._build_activity(work)

        if self._has_dnd():
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self._on_dnd_drop)
        self.root.bind("<Control-o>", lambda e: self._pick_shortcut(self.pick))
        self.root.bind("<Control-O>", lambda e: self._pick_shortcut(self.pick_folder))
        self.root.bind("<Return>", self._on_return)

    def _show_page(self, index):
        self.nb.select(index)
        self._sync_page()
        self.nav_buttons[index].focus_set()
        return "break"

    def _sync_page(self, event=None):
        index = self.nb.index(self.nb.select())
        title, caption = PAGES[index]
        self.page_title.configure(text=self.T(title))
        self.page_caption.configure(text=self.T(caption))
        for i, button in enumerate(self.nav_buttons):
            button.state(["selected"] if i == index else ["!selected"])
        if title == "tab_components" and not self.components.status:
            self.components.scan()
        elif title == "tab_interest":
            self._interest_sync()                 # 每次进板块：补标签、扫素材库
        elif index in (self._page_index("tab_media"), self._page_index("tab_comic")):
            self._refresh_dep_status()

    def _pick_shortcut(self, command):
        command()
        return "break"

    def _section(self, page, key):
        section = ttk.Frame(page, style="Surface.TFrame", padding=(13, 10))
        section.pack(fill="x", pady=(0, 8))
        self._label(section, key, style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        return section

    def _build_quick(self, page):
        source = self._section(page, "quick_input")
        self._drop_host = ttk.Frame(source, style="Surface.TFrame")
        self._drop_host.pack(fill="x")
        self._build_drop_card(self._drop_host)
        row = ttk.Frame(source, style="Surface.TFrame")
        row.pack(fill="x", pady=(7, 0))
        self.pick_file_btn = self._button(row, "pick_file", self.pick)
        self.pick_file_btn.pack(side="left")
        self.pick_folder_btn = self._button(row, "pick_folder", self.pick_folder)
        self.pick_folder_btn.pack(side="left", padx=(6, 0))
        self.source_var = tk.StringVar(value=self.T("source_empty"))
        self._path_field(source, self.source_var).pack(fill="x", pady=(7, 0))

        options = self._section(page, "quick_languages")
        row = ttk.Frame(options, style="Surface.TFrame")
        row.pack(fill="x")
        env = mt_config.load_env()
        labels = {code: label for label, code in LANGS}
        self.sl_var = tk.StringVar(value=labels.get(env.get("MT_SL"), "Auto · 自动"))
        target = env.get("MT_TL")
        self.tl_var = tk.StringVar(value=labels.get(target, "中文(简)") if target != "auto" else "中文(简)")
        for key, value in (("src", self.sl_var), ("tgt", self.tl_var)):
            self._label(row, key, style="Surface.TLabel").pack(side="left", padx=(0, 7))
            ttk.Combobox(row, textvariable=value,
                         values=[n for n, code in LANGS if key == "src" or code != "auto"],
                         width=12, state="readonly").pack(side="left", padx=(0, 14))
        self.autonames_var = tk.BooleanVar(value=True)
        self.ck_autonames = ttk.Checkbutton(options, text=self.T("autonames"),
                                            variable=self.autonames_var, style="Surface.TCheckbutton")
        self.ck_autonames.pack(anchor="w", pady=(6, 0))
        self.text_widgets.append((self.ck_autonames, "autonames"))
        self._label(options, "names_hint", style="SurfaceHint.TLabel").pack(anchor="w")

        actions = ttk.Frame(page)
        actions.pack(fill="x", padx=13)
        self.start_btn = self._button(actions, "start", self.start, style="Accent.TButton",
                                      state="disabled")
        self.start_btn.pack(side="left")
        self.open_btn = self._button(actions, "open_out", self.open_out, state="disabled")
        self.open_btn.pack(side="left", padx=7)

    def _path_field(self, parent, var):
        field = ttk.Entry(parent, textvariable=var, state="readonly")
        var.trace_add("write", lambda *_: field.xview_moveto(0))
        return field

    def _build_game(self, page):
        source = self._section(page, "game_input")
        row = ttk.Frame(source, style="Surface.TFrame")
        row.pack(fill="x")
        self._button(row, "pick_file", self.pick).pack(side="left")
        self._button(row, "pick_folder", self.pick_folder).pack(side="left", padx=6)
        self._button(row, "quick_languages", lambda: self._show_page(0)).pack(side="right")
        self._build_input_labels(source, row, "game")

        # 识别语言行（听译语言/漫画原文语言）：挂在 Notebook 容器上，用 in_ 按引擎
        # 装进对应板块（游戏/音视频/漫画页），非媒体引擎时收起——见 _update_game_label
        self.recognition_languages = ttk.Frame(self.nb, style="Surface.TFrame")
        self.recognition_label = ttk.Label(self.recognition_languages, style="Surface.TLabel")
        self.recognition_label.pack(side="left", padx=(0, 8))
        self.recognition_language_cmb = ttk.Combobox(
            self.recognition_languages, textvariable=self.sl_var, values=[label for label, _ in LANGS],
            width=12, state="readonly")
        self.recognition_language_cmb.pack(side="left")

        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(0, 5))
        self.g_extract_btn = self._button(actions, "g_extract", self.game_extract,
                                          style="Accent.TButton", state="disabled")
        self.g_translate_btn = self._button(actions, "g_translate", self.start, state="disabled")
        self.apply_btn = self._button(actions, "g_apply", self.apply_to_game, state="disabled")
        self.mtool_btn = self._button(actions, "g_mtool", self.export_mtool)
        for button in (self.g_extract_btn, self.g_translate_btn, self.apply_btn, self.mtool_btn):
            button.pack(side="left", padx=(0, 6))
        hint = self._label(page, "g_backup_note", style="Hint.TLabel", justify="left")
        hint.pack(fill="x", pady=(0, 6))
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=e.width))
        self._label(page, "g_engine_table", style="Hint.TLabel").pack(anchor="w", pady=(0, 4))
        self.engine_tree = self._table(page, (("engine", "g_col_engine", 300),
                                              ("status", "g_col_status", 185)), height=3)
        for key, engine in mt_config.ENGINES.items():
            self.engine_tree.insert("", "end", iid=key, values=(engine["name"],
                self.T("g_supported" if engine["supported"] else "g_unsupported")))

    def _build_tasks(self, page):
        self.tasks = task_center.TaskCenter(self, page)

    def _build_components(self, page):
        self.components = component_center.Center(self, page)

    def open_subtitle_studio(self):
        from pathlib import Path
        from subtitle_studio import SubtitleStudio

        if self.task:
            messagebox.showwarning("OmniTrans", self.T("busy"))
            return
        linked = self.game_path and self._engine_kind() == "media"
        source = Path(self.game_path) if linked else None
        media = None
        if source and source.suffix.lower() in mt_config._MEDIA_EXTS:
            media = source
            source = source.with_suffix(".srt")
        if not source or not source.is_file():
            path = filedialog.askopenfilename(parent=self.root,
                initialdir=str(source if source and source.is_dir() else source.parent) if source else None,
                filetypes=[("Subtitles", "*.srt *.vtt *.ass *.ssa")])
            if not path:
                return
            source = Path(path)
            media = None
            linked = bool(linked and Path(self.game_path).is_dir() and
                          mt_config.is_project_file(self.game_path, source))
        if not media:
            media = next((source.with_suffix(ext) for ext in mt_config._MEDIA_EXTS
                          if source.with_suffix(ext).is_file()), None)
        try:
            tr = mt_config.load_loose_json(self.out_file) if linked and self.out_file else {}
            self.subtitle_studio = SubtitleStudio(self, source, media, tr)
        except Exception as exc:
            messagebox.showerror(self.T("subtitle_studio"), str(exc), parent=self.root)

    def _video_modes(self, page):
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 6))
        self._label(row, "video_mode").pack(side="left", padx=(0, 12))
        choice = tk.StringVar(master=row, value="hard")
        buttons = []
        for mode in ("hard", "soft", "external"):
            key = "video_" + mode
            button = ttk.Radiobutton(row, text=self.T(key), value=mode, variable=choice)
            self.text_widgets.append((button, key))
            button.pack(side="left", padx=(0, 10))
            buttons.append(button)
        return choice, buttons

    def _build_media(self, page):
        self._build_stream_page(page, "media")

    def open_comic_studio(self):
        from pathlib import Path
        from comic_studio import ComicStudio

        if self.task:
            messagebox.showwarning("OmniTrans", self.T("busy"))
            return
        selected = self.game_path if self._engine_kind() == "comic" else None
        manifest = None
        if selected and self.src_file and self.src_file.endswith("_extracted.json"):
            manifest = self.src_file[:-len("_extracted.json")] + "_comic.json"
        if not manifest or not Path(manifest).is_file():
            manifest = filedialog.askopenfilename(parent=self.root, initialdir=mt_config.base_dir(),
                           title=self.T("comic_studio"), filetypes=[("OCR", "*_comic.json")])
            if not manifest:
                return
        try:
            translations = mt_config.load_loose_json(self.out_file) if selected and self.out_file else {}
            tl = (self.output_languages or self._languages())[1]
            self.comic_studio = ComicStudio(self, manifest, selected, translations, tl)
        except Exception as exc:
            messagebox.showerror(self.T("comic_studio"), str(exc), parent=self.root)

    def _build_comic(self, page):
        self._build_stream_page(page, "comic")

    def _build_stream_page(self, page, kind):
        """音视频与漫画页面共用布局和任务处理器。"""
        section = self._section(page, f"{kind}_input")
        row = ttk.Frame(section, style="Surface.TFrame")
        row.pack(fill="x")
        self._button(row, "pick_file", self.pick).pack(side="left")
        self._button(row, "pick_folder", self.pick_folder).pack(side="left", padx=6)
        if kind == "media":
            self.subtitle_edit_btn = self._button(row, "subtitle_studio", self.open_subtitle_studio)
            self.subtitle_edit_btn.pack(side="right")
        else:
            self.comic_edit_btn = self._button(row, "comic_studio", self.open_comic_studio)
            self.comic_edit_btn.pack(side="right")
        self._build_input_labels(section, row, kind)
        host = ttk.Frame(section, style="Surface.TFrame")
        host.pack(fill="x")
        self._recognition_hosts[kind] = host          # 识别语言行按引擎挂到这里

        if kind == "media":
            self.video_mode, self.video_buttons = self._video_modes(page)
            self.external_only = tk.StringVar(master=page, value="external")
        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(0, 5))
        extract = self._button(actions, "g_extract", self.game_extract,
                               style="Accent.TButton", state="disabled")
        translate = self._button(actions, "g_translate", self.start, state="disabled")
        apply_btn = self._button(actions, f"{kind}_apply", self.apply_to_game, state="disabled")
        for button in (extract, translate, apply_btn):
            button.pack(side="left", padx=(0, 6))
        setattr(self, f"{kind}_extract_btn", extract)
        setattr(self, f"{kind}_translate_btn", translate)
        setattr(self, f"{kind}_apply_btn", apply_btn)
        if kind == "media":
            self.result_btn = self._button(actions, "open_result", self.open_out, state="disabled")
            self.result_btn.pack(side="right")

        dep = ttk.Label(page, style="SurfaceHint.TLabel")
        dep.pack(anchor="w", pady=(0, 4))
        dep_var = tk.StringVar()
        dep.configure(textvariable=dep_var)
        setattr(self, f"{kind}_dep_lbl", dep)
        setattr(self, f"{kind}_dep_var", dep_var)

        hint = self._label(page, f"{kind}_formats", style="Hint.TLabel", justify="left")
        hint.pack(fill="x")
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=e.width))

    def _build_input_labels(self, section, row, kind):
        engine = tk.StringVar(value=self.T("g_engine").format(self.T("g_unknown")))
        path = tk.StringVar(value=self.T("game_empty"))
        ttk.Label(row, textvariable=engine, style="Surface.TLabel").pack(side="left", padx=9)
        self._path_field(section, path).pack(fill="x", pady=(7, 0))
        self._input_labels[kind] = engine, path

    def _page_index(self, key):
        return [i for i, (k, _) in enumerate(PAGES) if k == key][0]

    def _engine_kind(self):
        return {"media": "media", "subtitle": "media", "comic": "comic"}.get(self.game_engine, "game")

    def _engine_page(self):
        return self._page_index(f"tab_{self._engine_kind()}")

    def _refresh_dep_status(self):
        """音视频/漫画页的组件就绪状态（进入页面时刷新）"""
        if not hasattr(self, "media_dep_var"):
            return

        def mark(ok):
            return f"✓ {self.T('dep_ok')}" if ok else self.T("dep_missing")

        ok = mt_config.check_fasterwhisper()
        status = self.T("speech_builtin") if ok and getattr(sys, "frozen", False) else mark(ok)
        self.media_dep_var.set(self.T("media_deps").format(f"faster-whisper {status}"))
        comic_dependencies = (
            ("RapidOCR", mt_config.check_rapidocr()),
            ("Manga OCR", mt_config.check_mangaocr()),
            ("Pillow", mt_config.check_pillow(engine=True)),
        )
        comic_status = "  |  ".join(f"{name} {mark(ready)}" for name, ready in comic_dependencies)
        self.comic_dep_var.set(self.T("comic_deps").format(comic_status))

    # ---------------- 感兴趣：兴趣标签与推荐 ----------------
    def _build_interest(self, page):
        env = mt_config.load_env()
        self.rules = None                    # 标签规则：首次用到时才从磁盘读（见 _interest_rules）
        self._rules_mtime = None
        self._retagged = {}                  # 已按当前规则算过标签的记录 {名称: (规则版本, 记录戳)}
        self.shelf_root = env.get("MT_SHELF", "")
        self.shelf = []                      # 素材库扫描结果（只读）
        self.it_kind = None                  # 类型筛选；None = 全部
        self.it_order = "trend"
        self.it_adult = env.get("MT_ADULT") == "1"
        self.it_rows = []                    # 标签表的数据源（兴趣画像）
        self.it_works = []                   # 作品表的数据源：{"entry": 记录} 或 {"item": 素材}
        self.it_reco_rows = []               # 站点推荐表的数据源
        self.it_reco = {}                    # 已取到的站点推荐 {(类型, 检索词, 排序, 成人): 条目}
        self.it_cache = None                 # 站点推荐的本地缓存（首次联网时才建）

        page.columnconfigure(0, weight=5, uniform="pane")
        page.columnconfigure(1, weight=7, uniform="pane")
        page.rowconfigure(2, weight=1)

        shelf = ttk.Frame(page)
        shelf.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._label(shelf, "interest_shelf").pack(side="left", padx=(13, 7))
        self.it_shelf_btn = self._button(shelf, "interest_shelf_pick", self._interest_pick_shelf)
        self.it_shelf_btn.pack(side="right", padx=(6, 13))
        self.it_scan_btn = self._button(shelf, "interest_shelf_scan", self._interest_scan)
        self.it_scan_btn.pack(side="right")
        self.it_shelf_var = tk.StringVar()
        self._path_field(shelf, self.it_shelf_var).pack(side="left", fill="x", expand=True)

        filters = ttk.Frame(page)
        filters.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(7, 5))
        self._label(filters, "interest_kind").pack(side="left", padx=(13, 6))
        self.it_kind_var = tk.StringVar()
        self.it_kind_cmb = ttk.Combobox(filters, textvariable=self.it_kind_var, width=9, state="readonly")
        self.it_kind_cmb.pack(side="left")
        self.it_kind_cmb.bind("<<ComboboxSelected>>", self._interest_pick_kind)
        self.it_rules_btn = self._button(filters, "interest_rules", self._interest_rules_dialog, width=0)
        self.it_rules_btn.pack(side="left", padx=(12, 0))
        self.it_cand_btn = self._button(filters, "interest_candidates", self._interest_candidates_dialog,
                                        width=0)
        self.it_cand_btn.pack(side="left", padx=6)
        self.it_adult_var = tk.BooleanVar(value=self.it_adult)
        self.ck_it_adult = ttk.Checkbutton(
            filters, text=self.T("interest_adult"), variable=self.it_adult_var,
            command=self._interest_set_adult)
        self.ck_it_adult.pack(side="right", padx=(6, 13))
        self.text_widgets.append((self.ck_it_adult, "interest_adult"))

        tags = ttk.Frame(page)
        tags.grid(row=2, column=0, sticky="nsew", padx=(13, 4))
        self.it_tag_tree = self._table(tags, (("tag", "it_col_tag", 96), ("cat", "it_col_cat", 44),
                                              ("count", "it_col_count", 44), ("last", "it_col_last", 52)), height=5)
        self.it_tag_tree.bind("<<TreeviewSelect>>",
                              lambda e: (self._interest_show_works(), self._interest_show_online()))

        detail = ttk.Frame(page)
        detail.grid(row=2, column=1, sticky="nsew", padx=(4, 13))
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(1, weight=1)
        head = ttk.Frame(detail)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        self.it_works_btn = self._button(head, "interest_view_works",
                                         lambda: self._interest_set_view("works"))
        self.it_works_btn.pack(side="left")
        self.it_online_btn = self._button(head, "interest_view_online",
                                          lambda: self._interest_set_view("online"))
        self.it_online_btn.pack(side="left", padx=(6, 0))
        self.it_detail_var = tk.StringVar()
        ttk.Label(head, textvariable=self.it_detail_var, style="Hint.TLabel").pack(side="left", padx=(10, 0))

        # 两张明细表占同一格，按视图切换显示。按钮行要先 pack 到底部，表格才会让出高度。
        self.it_works_box = ttk.Frame(detail)
        self.it_works_box.grid(row=1, column=0, sticky="nsew")
        works_actions = ttk.Frame(self.it_works_box)
        works_actions.pack(side="bottom", fill="x", pady=(6, 0))
        # ttk 按钮默认有 11 个字符宽的下限，右侧面板在最小窗口下只有约 330px，
        # 这里的操作按钮一律按文字自然宽度排（同侧栏按钮的做法）
        self.it_add_btn = self._button(works_actions, "it_add_tag", self._interest_add_tag, width=0)
        self.it_add_btn.pack(side="left")
        self.it_del_btn = self._button(works_actions, "it_del_tag", self._interest_del_tag, width=0)
        self.it_del_btn.pack(side="left", padx=6)
        self.it_go_btn = self._button(works_actions, "it_translate", self._interest_translate,
                                      style="Accent.TButton", width=0)
        self.it_go_btn.pack(side="left")
        self.it_work_tree = self._table(self.it_works_box, (
            ("work", "it_col_work", 150), ("type", "it_col_type", 52),
            ("state", "it_col_state", 56), ("hit", "it_col_hit", 86)), height=5)
        self.it_work_tree.bind("<Double-1>", lambda e: self._interest_open_work())

        self.it_online_box = ttk.Frame(detail)
        self.it_online_box.grid(row=1, column=0, sticky="nsew")
        online_actions = ttk.Frame(self.it_online_box)
        online_actions.pack(side="bottom", fill="x", pady=(6, 0))
        self.it_fetch_btn = self._button(online_actions, "it_fetch", self._interest_fetch,
                                         style="Accent.TButton", width=0)
        self.it_fetch_btn.pack(side="left")
        self.it_order_var = tk.StringVar()
        self.it_order_cmb = ttk.Combobox(online_actions, textvariable=self.it_order_var, width=8,
                                         state="readonly")
        self.it_order_cmb.pack(side="left", padx=(6, 0))
        self.it_order_cmb.bind("<<ComboboxSelected>>", self._interest_pick_order)
        # 视频类的检索站点：默认 YouTube（通用内容），FANZA 需成人开关
        self.it_site = "youtube"
        self.it_site_var = tk.StringVar()
        self.it_site_cmb = ttk.Combobox(online_actions, textvariable=self.it_site_var, width=10,
                                        state="readonly")
        self.it_site_cmb.bind("<<ComboboxSelected>>", self._interest_pick_site)
        self.it_open_btn = self._button(online_actions, "it_open_browser", self._interest_open_browser,
                                        width=0)
        self.it_open_btn.pack(side="left", padx=6)
        self.it_reco_tree = self._table(self.it_online_box, (
            ("title", "it_col_title", 160), ("maker", "it_col_maker", 80),
            ("meta", "it_col_meta", 62), ("cat", "it_col_site", 56)), height=5)

        self.it_hint_var = tk.StringVar()
        self.it_hint_lbl = ttk.Label(page, textvariable=self.it_hint_var, style="Hint.TLabel", justify="left")
        self.it_hint_lbl.grid(row=3, column=0, columnspan=2, sticky="ew", padx=13, pady=(6, 0))
        self.it_hint_lbl.bind("<Configure>", lambda e: self.it_hint_lbl.configure(wraplength=e.width))
        self._interest_statics()
        self._interest_set_view("works")

    def _interest_rules(self):
        """标签规则；文件在外部被改过（比如手动编辑）就重新读一遍"""
        path = interest.rules_path()
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = None
        if self.rules is None or mtime != self._rules_mtime:
            self.rules = interest.load_rules(path)
            self._rules_mtime = mtime
        return self.rules

    def _interest_changed(self):
        """规则变了：重读规则、给全部记录重算标签、刷新表格"""
        self.rules = None
        self._interest_rules()
        self._interest_retag(force=True)
        self._interest_refresh()

    def _interest_retag(self, force=False):
        """给图书馆记录自动补标签（旧记录由此补上）。规则版本和记录内容都没变的不再重算——
        重算要读译文原文，逐条做一遍在大库里会卡。返回有变化的条数。"""
        rules = self._interest_rules()
        changed = 0
        for entry in self.library["games"]:
            stamp = (entry.get("translated_at"), entry.get("output"))
            if not force and self._retagged.get(entry.get("name")) == (self._rules_mtime, stamp):
                continue
            changed += interest.retag(entry, rules)
            self._retagged[entry.get("name")] = (self._rules_mtime, stamp)
        if changed:
            self._library_save()
            self.log(self.T("it_log_retag").format(changed))
        return changed

    def _interest_sync(self):
        """每次进入板块：补标签、重扫素材库、刷新表格"""
        self._interest_retag()
        if self.shelf_root and os.path.isdir(self.shelf_root):
            self.shelf = interest.scan_shelf(self.shelf_root)
        self._interest_refresh()

    def _interest_statics(self):
        """下拉框文字随语言重填；真实状态存在 it_kind / it_order / it_site 里。
        站点选项站点名为专有名词，不参与翻译；FANZA 仅在成人开关打开时可选。"""
        self.it_kinds = [(self.T("interest_all_kinds"), None)] + [
            (self.T("kind_" + kind), kind) for kind in interest.KINDS]
        self.it_orders = [(self.T("order_" + order), order) for order in catalog.ORDERS]
        self.it_kind_cmb.configure(values=[label for label, _ in self.it_kinds])
        self.it_kind_var.set(next((label for label, kind in self.it_kinds if kind == self.it_kind),
                                  self.it_kinds[0][0]))
        self.it_order_cmb.configure(values=[label for label, _ in self.it_orders])
        self.it_order_var.set(next((label for label, order in self.it_orders if order == self.it_order),
                                   self.it_orders[0][0]))
        sites = [("YouTube", "youtube"), ("Bilibili", "bilibili")]
        if self.it_adult:
            sites.append(("FANZA · 18+", "fanza"))
        self.it_sites = sites
        self.it_site_cmb.configure(values=[label for label, _ in sites])
        if self.it_site not in (key for _, key in sites):
            self.it_site = "youtube"
        self.it_site_var.set(next(label for label, key in sites if key == self.it_site))
        self.it_shelf_var.set(self.shelf_root or self.T("interest_shelf_empty"))

    def _interest_pick_site(self, event=None):
        index = self.it_site_cmb.current()
        self.it_site = (self.it_sites[index][1] if 0 <= index < len(getattr(self, "it_sites", ()))
                        else "youtube")

    def _interest_label(self, category, tag):
        if category == "kind":
            return self.T("kind_" + tag)
        if category == "lang":
            codes = {code: name for name, code in LANGS}
            source, _, target = tag.partition("\u2192")
            return f"{codes.get(source, source)} \u2192 {codes.get(target, target)}"
        return tag

    def _interest_pick_kind(self, event=None):
        index = self.it_kind_cmb.current()
        self.it_kind = self.it_kinds[index][1] if 0 <= index < len(self.it_kinds) else None
        self._interest_refresh()

    def _interest_pick_order(self, event=None):
        index = self.it_order_cmb.current()
        self.it_order = (self.it_orders[index][1] if 0 <= index < len(self.it_orders)
                         else self.it_orders[0][1])
        self._interest_show_online()

    def _interest_pick_shelf(self):
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        path = filedialog.askdirectory(title=self.T("interest_shelf_title"))
        if path:
            self.shelf_root = path
            mt_config.save_env({"MT_SHELF": path})
            self._interest_scan()

    def _interest_scan(self):
        if not os.path.isdir(self.shelf_root or ""):
            self._interest_pick_shelf()            # 没设过，或文件夹已经不在：重新选
            return
        self.shelf = interest.scan_shelf(self.shelf_root)
        fresh = sum(1 for item in self.shelf if not interest.in_library(item, self.library["games"]))
        self.log(self.T("it_log_scan").format(len(self.shelf), fresh))
        self.it_shelf_var.set(self.shelf_root)
        self._interest_refresh()

    def _interest_set_adult(self):
        self.it_adult = self.it_adult_var.get()
        mt_config.save_env({"MT_ADULT": "1" if self.it_adult else ""})
        self.it_reco.clear()                  # 楼层不同，之前取到的结果不再适用
        if self.it_site == "fanza" and not self.it_adult:
            self.it_site = "youtube"          # 关掉开关后 FANZA 不再可选
        self._interest_statics()              # 站点下拉框跟随开关重建
        self._interest_show_online()

    def _interest_selected_row(self):
        """标签表当前选中的那一行（兴趣画像的一行）；没选中 → None"""
        selected = self.it_tag_tree.selection()
        return self.it_rows[int(selected[0][2:])] if selected and selected[0][2:].isdigit() else None

    def _interest_selected_work(self):
        selected = self.it_work_tree.selection()
        return self.it_works[int(selected[0][1:])] if selected and selected[0][1:].isdigit() else None

    def _interest_refresh(self):
        """重画标签表，并尽量保持原来选中的那一行"""
        chosen = self._interest_selected_row()
        rows = interest.profile(self.library["games"], kind=self.it_kind, label=self._interest_label)
        listed = {row["tag"] for row in rows if row["category"] == "content"}
        # 还没有作品的规则标签也列出来：可以据此找素材、取站点推荐
        for rule in self._interest_rules():
            if rule["tag"] not in listed and not (rule["kinds"] and self.it_kind
                                                  and self.it_kind not in rule["kinds"]):
                rows.append({"tag": rule["tag"], "label": rule["tag"], "category": "content",
                             "count": 0, "last": ""})
        self.it_rows = rows
        tree = self.it_tag_tree
        for iid in tree.get_children():
            tree.delete(iid)
        for i, row in enumerate(rows):
            tree.insert("", "end", iid=f"it{i}", values=(
                row["label"], self.T("cat_" + row["category"]), row["count"], row["last"][5:10]))
        if not rows:
            tree.insert("", "end", iid="itempty", values=(self.T("it_tags_empty"), "", "", ""))
        if chosen:
            for i, row in enumerate(rows):
                if (row["category"], row["tag"]) == (chosen["category"], chosen["tag"]):
                    tree.selection_set(f"it{i}")
                    tree.focus(f"it{i}")
                    break
        self._interest_show_works()
        self._interest_show_online()           # 类型筛选、标签变化都会改变站点推荐的上下文

    def _interest_show_works(self):
        """右侧「我的作品」：选中标签对应的图书馆记录 + 素材库里还没翻译的同类素材"""
        row = self._interest_selected_row()
        entries = self.library["games"]
        if row:
            mine = interest.works_with(entries, row)
            if row["category"] == "content":
                picks = interest.recommend_local(
                    self.shelf, entries, [r for r in self._interest_rules() if r["tag"] == row["tag"]],
                    {row["tag"]: 1}, self.it_kind)
                shelf = [{"item": pick, "tags": pick["tags"]} for pick in picks if pick["tags"]]
            else:
                if row["category"] == "kind":
                    same = lambda item: item["kind"] == row["tag"]
                elif row["category"] == "engine":
                    same = lambda item: mt_config.ENGINES.get(item["engine"], {}).get("name") == row["tag"]
                else:
                    same = lambda item: False       # 语言：还没翻译的素材没有语言信息
                shelf = [{"item": item} for item in self.shelf
                         if same(item) and not interest.in_library(item, entries)]
        else:
            mine = [entry for entry in entries if not self.it_kind or entry.get("kind") == self.it_kind]
            weights = {r["tag"]: r["count"] for r in interest.profile(entries) if r["category"] == "content"}
            shelf = [{"item": pick, "tags": pick["tags"]}
                     for pick in interest.recommend_local(self.shelf, entries, self._interest_rules(),
                                                          weights, self.it_kind)]
        self.it_works = [{"entry": entry} for entry in mine] + shelf
        tree = self.it_work_tree
        for iid in tree.get_children():
            tree.delete(iid)
        for i, work in enumerate(self.it_works):
            tree.insert("", "end", iid=f"w{i}", values=self._interest_work_values(work))
        if not self.it_works:
            empty = self.T("it_works_empty") if row or self.shelf_root else self.T("it_hint_no_shelf")
            tree.insert("", "end", iid="wempty", values=(empty, "", "", ""))
        kind, _ = self._interest_context()
        scope = self.T("kind_" + kind) if self.it_kind else self.T("interest_all_kinds")
        self.it_detail_var.set(" · ".join(part for part in (scope, row["label"] if row else None) if part))

    def _interest_work_values(self, work):
        if "entry" in work:
            entry = work["entry"]
            state = self.T("it_st_applied" if entry.get("applied") else "it_st_done")
            tags = "、".join(interest.active_tags(entry))
            kind = entry.get("kind") or "text"
        else:
            item = work["item"]
            state = self.T("it_st_new")
            tags = "、".join(work.get("tags") or interest.match_rules(
                self._interest_rules(), item["name"], "", item["kind"]))
            kind = item["kind"]
        label = self.T("kind_" + kind) if kind in interest.KINDS else kind
        return ((work["entry"] if "entry" in work else work["item"]).get("name", "?"), label, state, tags)

    def _interest_context(self):
        """当前选择对应的（类型, 检索词）。类型筛选为“全部”时，取该标签下作品最多的类型；
        图书馆里还没有对应作品时，看素材库里命中该规则的素材。检索词为 None 表示这一项
        不适合取站点推荐（没选标签，或选的是引擎 / 类型 / 语言）。"""
        row = self._interest_selected_row()
        kinds = [self.it_kind] if self.it_kind else []
        if not kinds and row:
            tally = {}
            for entry in interest.works_with(self.library["games"], row):
                tally[entry.get("kind")] = tally.get(entry.get("kind"), 0) + 1
            kinds = [kind for kind, _ in sorted(tally.items(), key=lambda pair: -pair[1])]
            if not kinds and row["category"] == "content":
                rules = [rule for rule in self._interest_rules() if rule["tag"] == row["tag"]]
                kinds = sorted({item["kind"] for item in self.shelf
                                if interest.match_rules(rules, item["name"], "", item["kind"])},
                               key=interest.KINDS.index)
        term = None
        if row and row["category"] == "content":
            rule = next((rule for rule in self._interest_rules() if rule["tag"] == row["tag"]), None)
            term = rule["search"] if rule else row["tag"]
        return (kinds or ["game"])[0], term

    def _interest_set_view(self, view):
        self.it_view = view
        (self.it_works_box if view == "works" else self.it_online_box).grid(row=1, column=0, sticky="nsew")
        (self.it_online_box if view == "works" else self.it_works_box).grid_remove()
        for button, mine in ((self.it_works_btn, view == "works"), (self.it_online_btn, view == "online")):
            button.configure(style="Accent.TButton" if mine else "TButton")
        if view == "works":
            self.it_hint_var.set(self.T("it_hint_works"))
            self._interest_show_works()
        else:
            self._interest_show_online()

    def _interest_show_online(self):
        if not hasattr(self, "it_reco_tree"):
            return
        kind, term = self._interest_context()
        rows = [] if kind == "video" else self.it_reco.get((kind, term, self.it_order, self.it_adult), [])
        self.it_reco_rows = rows
        # 视频没有应用内列表：来源下拉框只在视频类型出现，抓取按钮停用
        if kind == "video":
            self._interest_statics()          # 站点列表随成人开关重建
            self.it_site_cmb.pack(side="left", padx=(6, 0))
            self.it_fetch_btn.configure(state="disabled")
        else:
            self.it_site_cmb.pack_forget()
            self.it_fetch_btn.configure(
                state="disabled" if self.task else "normal")
        tree = self.it_reco_tree
        for iid in tree.get_children():
            tree.delete(iid)
        for i, item in enumerate(rows):
            meta = item["price"]
            if item.get("rating") is not None:
                meta += f"  {item['rating']:.1f}" + (f" ({item['votes']})" if item.get("votes") is not None else "")
            tree.insert("", "end", iid=f"rc{i}", values=(item["title"], item["maker"], meta, item["category"]))
        if not rows:
            empty = ("it_reco_empty" if term else
                     "it_reco_offline" if kind == "video" else "it_pick_tag")
            tree.insert("", "end", iid="rcempty", values=(self.T(empty), "", "", ""))
        if self.it_view == "online":
            hint = self.T("it_hint_online")
            self.it_hint_var.set(hint + " " + self.T("it_hint_video") if kind == "video" else hint)

    def _interest_fetch(self):
        """取站点推荐：联网在后台线程里做，结果经消息队列回到界面。只取文字。"""
        if self.task:
            return
        kind, term = self._interest_context()
        if not term:
            messagebox.showinfo("Info", self.T("it_pick_tag"))
            return
        key = (kind, term, self.it_order, self.it_adult)
        if key in self.it_reco or kind == "video":
            return                               # 已经取过 / 这个类型没有应用内列表
        if self.it_cache is None:
            self.it_cache = catalog.Cache()
        cache, adult, order = self.it_cache, self.it_adult, self.it_order
        self._set_stage("reco_loading")

        def worker():
            try:
                items, errors, _ = catalog.cached_fetch(cache, kind, term, adult, order)
            except Exception:                    # 兜底：任何异常都变成界面上的失败提示
                items, errors = [], [traceback.format_exc()[-400:]]
            self.q.put(("reco", (key, items, errors)))

        self._start_worker("reco", worker)

    def _interest_open_browser(self):
        """选中了推荐条目就打开该作品页，否则打开检索页。这是唯一会调出浏览器的地方，
        浏览器里会显示封面，所以只放在按钮上，不绑双击。"""
        kind, term = self._interest_context()
        selected = self.it_reco_tree.selection()
        item = self.it_reco_rows[int(selected[0][2:])] if selected and selected[0][2:].isdigit() else None
        url = item["url"] if item else catalog.search_url(
            kind, term, self.it_adult, self.it_order,
            site=self.it_site if kind == "video" else None)
        if not url:
            messagebox.showinfo("Info", self.T("it_reco_offline" if term else "it_pick_tag"))
            return
        webbrowser.open(url)

    def _interest_add_tag(self):
        work = self._interest_selected_work()
        if not work or "entry" not in work:
            messagebox.showinfo("Info", self.T("it_need_library_work"))
            return
        entry = work["entry"]
        answer = simpledialog.askstring(self.T("it_add_tag_title").format(entry.get("name", "")),
                                        self.T("it_add_tag_prompt"), parent=self.root)
        tags = [t.strip() for t in re.split(r"[,，、;；\n]+", answer or "") if t.strip()]
        if not tags:
            return
        entry.setdefault("tags", {}).update((tag, "manual") for tag in tags)
        self._library_save()
        self._interest_refresh()

    def _interest_del_tag(self):
        work, row = self._interest_selected_work(), self._interest_selected_row()
        if not work or "entry" not in work or not row or row["category"] != "content":
            messagebox.showinfo("Info", self.T("it_need_tag_and_work"))
            return
        tags = work["entry"].setdefault("tags", {})
        if row["tag"] in tags:
            tags[row["tag"]] = "off"           # 记成“关掉”：下次自动重算不会再加回来
            self._library_save()
            self._interest_refresh()

    def _interest_translate(self):
        work = self._interest_selected_work()
        if not work or "item" not in work:
            messagebox.showinfo("Info", self.T("it_need_shelf_item"))
            return
        self.on_drop(work["item"]["path"])     # 走既有的识别 → 提取流程，会切到对应板块

    def _interest_open_work(self):
        work = self._interest_selected_work()
        if not work:
            return
        if "item" in work:
            self._interest_translate()
        elif os.path.isdir(work["entry"].get("game_path") or ""):
            os.startfile(work["entry"]["game_path"])

    def _interest_rules_dialog(self):
        win = tk.Toplevel(self.root)
        win.title(self.T("it_rule_title"))
        win.geometry("680x380")
        win.transient(self.root)
        panel = ttk.Frame(win, padding=10)
        panel.pack(fill="both", expand=True)
        buttons = ttk.Frame(panel)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        tree = self._table(panel, (("tag", "it_col_rule_tag", 140), ("kw", "it_col_rule_kw", 300),
                                   ("search", "it_col_rule_search", 150)), height=9)
        index_of = lambda: int(tree.selection()[0][1:]) if tree.selection() else None   # noqa: E731

        def redraw():
            for iid in tree.get_children():
                tree.delete(iid)
            for i, rule in enumerate(self._interest_rules()):
                tree.insert("", "end", iid=f"r{i}", values=(
                    rule["tag"], ", ".join(rule["keywords"]), rule["search"]))

        def remove():
            index = index_of()
            if index is None:
                return
            rules = self._interest_rules()
            rules.pop(index)
            interest.save_rules(rules)
            self._interest_changed()
            redraw()

        ttk.Button(buttons, text=self.T("it_rule_add"),
                   command=lambda: self._interest_rule_form(win, None, redraw)).pack(side="left")
        ttk.Button(buttons, text=self.T("it_rule_edit"),
                   command=lambda: index_of() is not None and self._interest_rule_form(
                       win, index_of(), redraw)).pack(side="left", padx=6)
        ttk.Button(buttons, text=self.T("it_rule_del"), command=remove).pack(side="left")
        ttk.Button(buttons, text=self.T("it_rule_close"), command=win.destroy).pack(side="right")
        redraw()

    def _interest_rule_form(self, owner, index, on_save):
        """新增（index=None）或编辑第 index 条规则。对话框里的文字不登记进语言切换：
        对话框关掉后那些控件就不存在了。"""
        old = dict(self._interest_rules()[index]) if index is not None else {
            "tag": "", "keywords": [], "search": ""}
        form = tk.Toplevel(owner)
        form.title(self.T("it_rule_form_edit" if index is not None else "it_rule_form_new"))
        form.transient(owner)
        form.columnconfigure(1, weight=1)
        tag = tk.StringVar(value=old["tag"])
        ttk.Label(form, text=self.T("it_rule_tag")).grid(row=0, column=0, sticky="w", padx=10, pady=(10, 4))
        ttk.Entry(form, textvariable=tag, width=34).grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(form, text=self.T("it_rule_kw")).grid(row=1, column=0, sticky="nw", padx=10, pady=4)
        words = tk.Text(form, width=42, height=5)
        words.insert("1.0", "\n".join(old["keywords"]))
        words.grid(row=1, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(form, text=self.T("it_rule_kw_hint"), wraplength=340, justify="left").grid(
            row=2, column=1, sticky="w", pady=(2, 0))
        ttk.Label(form, text=self.T("it_rule_search")).grid(row=3, column=0, sticky="w", padx=10, pady=4)
        search = tk.StringVar(value=old["search"])
        ttk.Entry(form, textvariable=search, width=34).grid(row=3, column=1, sticky="ew", padx=(0, 10))

        def save():
            fresh = interest.normalize_rule({
                "tag": tag.get(), "search": search.get(), "kinds": old.get("kinds") or [],
                "keywords": re.split(r"[,，、;；\n]+", words.get("1.0", "end"))})
            rules = self._interest_rules()
            problem = ("it_rule_need" if not fresh["tag"] or not fresh["keywords"] else
                       "it_rule_dup" if any(i != index and r["tag"] == fresh["tag"]
                                            for i, r in enumerate(rules)) else None)
            if problem:
                messagebox.showwarning(self.T("error"), self.T(problem), parent=form)
                return
            if index is None:
                rules.append(fresh)
            else:
                rules[index] = fresh
            interest.save_rules(rules)
            self._interest_changed()
            on_save(fresh)
            form.destroy()

        actions = ttk.Frame(form)
        actions.grid(row=4, column=0, columnspan=2, sticky="e", padx=10, pady=10)
        ttk.Button(actions, text=self.T("it_save"), command=save).pack(side="left")
        ttk.Button(actions, text=self.T("it_cancel"), command=form.destroy).pack(side="left", padx=6)
        form.bind("<Escape>", lambda e: form.destroy())

    def _interest_candidates(self):
        """候选词 = 素材名里反复出现的词 + 正文里反复出现的片假名词，去掉词表已经覆盖的"""
        taken = {rule["tag"] for rule in self._interest_rules()}
        taken |= {word for rule in self._interest_rules() for word in rule["keywords"]}
        entries = self.library["games"]
        found = dict(interest.mine_names(
            [g.get("name", "") for g in entries] + [item["name"] for item in self.shelf]))
        for term, count in interest.mine_texts([interest.entry_text(g) for g in entries]):
            found.setdefault(term, count)
        return sorted(((t, c) for t, c in found.items() if t not in taken and t.lower() not in taken),
                      key=lambda pair: (-pair[1], pair[0]))

    def _interest_candidates_dialog(self):
        rows = self._interest_candidates()
        win = tk.Toplevel(self.root)
        win.title(self.T("it_cand_title"))
        win.geometry("420x400")
        win.transient(self.root)
        panel = ttk.Frame(win, padding=10)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=self.T("it_cand_hint"), wraplength=380, justify="left").pack(
            anchor="w", pady=(0, 8))
        buttons = ttk.Frame(panel)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        tree = self._table(panel, (("cand", "it_cand_col", 240), ("n", "it_cand_n", 80)), height=10)
        tree.configure(selectmode="extended")
        for i, (term, count) in enumerate(rows):
            tree.insert("", "end", iid=f"c{i}", values=(term, count))
        if not rows:
            tree.insert("", "end", iid="cempty", values=(self.T("it_cand_empty"), ""))

        def adopt():
            picked = [rows[int(i[1:])] for i in tree.selection() if i[1:].isdigit()]
            if not picked:
                return
            rules = self._interest_rules()
            rules.extend({"tag": term, "keywords": [term]} for term, _ in picked)
            interest.save_rules(rules)
            self.log(self.T("it_log_adopt").format(len(picked)))
            self._interest_changed()
            win.destroy()

        adopt_btn = ttk.Button(buttons, text=self.T("it_cand_adopt"), command=adopt)
        adopt_btn.pack(side="left")
        adopt_btn.state(["disabled"] if not rows else ["!disabled"])
        ttk.Button(buttons, text=self.T("it_rule_close"), command=win.destroy).pack(side="left", padx=6)

    def _build_settings(self, page, env):
        settings = self._section(page, "api_frame")
        form = ttk.Frame(settings, style="Surface.TFrame")
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        self.type_var = tk.StringVar(value=next((label for label, key in API_TYPES
                                                if key == env.get("MT_API_TYPE")), API_TYPES[0][0]))
        self.url_var = tk.StringVar(value=env.get("MT_ENDPOINT") or mt_config.DEFAULT_ENDPOINT)
        self.key_var = tk.StringVar(value=env.get("MT_API_KEY", ""))
        self.hdr_var = tk.StringVar(value=env.get("MT_API_HEADER") or "Authorization")
        self.model_var = tk.StringVar(value=env.get("MT_MODEL", ""))
        self.autonames_var.set(env.get("MT_AUTO_NAMES", "1") == "1")
        self.type_cmb = ttk.Combobox(form, textvariable=self.type_var,
                                     values=[n for n, _ in API_TYPES], state="readonly", width=15)
        self.model_entry = ttk.Entry(form, textvariable=self.model_var, width=16)
        self.type_var.trace_add("write", self._update_api_fields)
        self._update_api_fields()
        fields = (
            ("api_type", self.type_cmb, 0, 0, 1),
            ("api_model", self.model_entry, 0, 2, 1),
            ("url", ttk.Entry(form, textvariable=self.url_var), 1, 0, 3),
            ("key", ttk.Entry(form, textvariable=self.key_var, show="*"), 2, 0, 1),
            ("header", ttk.Entry(form, textvariable=self.hdr_var, width=16), 2, 2, 1),
        )
        for key, field, row, column, span in fields:
            self._label(form, key, style="Surface.TLabel").grid(
                row=row, column=column, sticky="w", padx=(0, 8), pady=3)
            field.grid(row=row, column=column + 1, columnspan=span, sticky="ew",
                       padx=(0, 9 if column == 0 and span == 1 else 0), pady=3)
        hint = self._label(settings, "api_hint", style="SurfaceHint.TLabel", justify="left")
        hint.pack(fill="x", pady=(5, 5))
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=e.width))
        self.save_btn = self._button(settings, "save_env", self.save_env, style="Accent.TButton")
        self.save_btn.pack(anchor="w")

        appearance = self._section(page, "appearance")
        row = ttk.Frame(appearance, style="Surface.TFrame")
        row.pack(fill="x")
        self._button(row, "bg_pick", self.bg_pick).pack(side="left")
        self._button(row, "bg_clear", self.bg_clear).pack(side="left", padx=6)
        self.bg_name_var = tk.StringVar(
            value=os.path.basename(self.bg_path) if self.bg_path else self.T("bg_none"))
        ttk.Label(appearance, textvariable=self.bg_name_var, style="SurfaceHint.TLabel").pack(
            anchor="w", pady=(5, 0))
        hint = self._label(appearance, "bg_hint", style="SurfaceHint.TLabel", justify="left")
        hint.pack(fill="x")
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=e.width))

    def _update_api_fields(self, *_):
        ai = dict(API_TYPES).get(self.type_var.get()) == "openai"
        self.model_entry.configure(state="normal" if ai else "disabled")

    def _table(self, page, columns, height):
        panel = ttk.Frame(page, style="Surface.TFrame")
        panel.pack(fill="both", expand=True)
        tree = ttk.Treeview(panel, columns=[c for c, _, _ in columns],
                            show="headings", height=height, selectmode="browse")
        for cid, key, width in columns:
            tree.heading(cid, text=self.T(key))
            tree.column(cid, width=width, minwidth=52, anchor="w")
        scrollbar = ttk.Scrollbar(panel, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.heading_keys = [(cid, key) for cid, key, _ in columns]
        return tree

    def _build_library(self, page):
        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(0, 7))
        self.lib_open_game_btn = self._button(actions, "lib_open_game", self.lib_open_game)
        self.lib_open_out_btn = self._button(actions, "lib_open_out", self.lib_open_out)
        self.lib_del_btn = self._button(actions, "lib_del", self.lib_delete)
        for button in (self.lib_open_game_btn, self.lib_open_out_btn, self.lib_del_btn):
            button.pack(side="left", padx=(0, 6))
        # 最小窗口下表格宽约 600px：六列合计控制在 560 以内，多出来的宽度由各列均分
        self.lib_tree = self._table(page, (("name", "lib_col_name", 130),
                                          ("tags", "lib_col_tags", 112),
                                          ("engine", "lib_col_engine", 78),
                                          ("status", "lib_col_status", 104),
                                          ("count", "lib_col_count", 42),
                                          ("date", "lib_col_date", 92)), height=6)
        if interest is None:
            self.lib_tree.configure(displaycolumns=("name", "engine", "status", "count", "date"))
        self._library_refresh()

    def _build_review(self, page):
        self.review_data = []
        self.review_path = None
        self.review_dirty = 0
        actions = ttk.Frame(page)
        actions.pack(fill="x", pady=(0, 7))
        self.rv_load_btn = self._button(actions, "rv_load", self.rv_load, style="Accent.TButton")
        self.rv_save_btn = self._button(actions, "rv_save", self.rv_save, state="disabled")
        self.rv_load_btn.pack(side="left")
        self.rv_pick_btn = self._button(actions, "rv_browse", self._browse_review)
        self.rv_pick_btn.pack(side="left", padx=(6, 0))
        self.rv_save_btn.pack(side="left", padx=6)
        self.rv_search_var = tk.StringVar()
        self._label(actions, "rv_search").pack(side="left", padx=(6, 5))
        self.rv_search = ttk.Entry(actions, textvariable=self.rv_search_var, width=12)
        self.rv_search.pack(side="left", fill="x", expand=True)
        status = ttk.Frame(page)
        status.pack(fill="x", pady=(0, 5))
        self.rv_dirty_var = tk.StringVar()
        ttk.Label(status, textvariable=self.rv_dirty_var, style="Hint.TLabel").pack(side="right")
        self.rv_path_var = tk.StringVar(value=self.T("rv_none"))
        ttk.Label(status, textvariable=self.rv_path_var, style="Hint.TLabel").pack(
            side="left", fill="x", expand=True)
        self.rv_tree = self._table(page, (("orig", "rv_col_orig", 270),
                                         ("zh", "rv_col_zh", 270)), height=6)
        self.rv_tree.bind("<Double-1>", lambda e: self.rv_edit())
        self.rv_tree.bind("<Return>", lambda e: (self.rv_edit(), "break")[1])
        self.rv_search_var.trace_add("write", lambda *_: self.rv_refresh())

    def _build_activity(self, work):
        panel = ttk.Frame(work, style="Surface.TFrame", padding=(12, 8))
        panel.grid(row=2, column=0, sticky="ew", pady=(9, 0))
        head = ttk.Frame(panel, style="Surface.TFrame")
        head.pack(fill="x")
        self.stage_var = tk.StringVar()
        self.lbl_stage = ttk.Label(head, textvariable=self.stage_var, style="Section.TLabel")
        self.log_visible = True
        self.log_toggle_btn = ttk.Button(head, text=self.T("log_close"), command=self._toggle_log,
                                         style="Panel.TButton")
        self.log_toggle_btn.pack(side="right")
        self.cancel_btn = self._button(head, "cancel", self.cancel_now, state="disabled")
        self.cancel_btn.pack(side="right", padx=7)
        self.lbl_stage.pack(side="left", expand=True, fill="x")
        self.barvar = tk.DoubleVar(value=0)
        self.bar = ttk.Progressbar(panel, maximum=100, variable=self.barvar)
        self.bar.pack(fill="x", pady=(5, 0))
        self.detail_var = tk.StringVar()
        ttk.Label(panel, textvariable=self.detail_var, style="SurfaceHint.TLabel").pack(fill="x")
        self.log_panel = ttk.Frame(panel, style="Surface.TFrame")
        self.log_panel.pack(fill="x", pady=(5, 0))
        self.logbox = tk.Text(self.log_panel, height=3, font=("Consolas", 9), state="disabled",
                              relief="flat", wrap="word", padx=7, pady=4, highlightthickness=1)
        scroll = ttk.Scrollbar(self.log_panel, orient="vertical", command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.logbox.pack(side="left", fill="x", expand=True)
        self._log_menu = tk.Menu(self.root, tearoff=0)
        for key, command in (("log_copy", self._log_copy), ("log_select_all", self._log_select_all),
                             ("log_clear", self._log_clear)):
            self._log_menu.add_command(label=self.T(key), command=command)
        self.logbox.bind("<Button-3>", self._log_menu_popup)

    def _toggle_log(self):
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.log_panel.pack(fill="x", pady=(5, 0))
        else:
            self.log_panel.pack_forget()
        self.log_toggle_btn.configure(text=self.T("log_close" if self.log_visible else "log_open"))

    def _on_return(self, event):
        if event.widget.winfo_class() in ("TEntry", "TCombobox", "Text", "TSpinbox", "TButton",
                                         "Treeview") or self.nb.index(self.nb.select()) \
                not in _TRANSLATE_PAGES:
            return
        index = self.nb.index(self.nb.select())
        matching_page = index == 0 or (self.game_path and index == self._engine_page())
        if self.src_file and not self.task and matching_page:
            self.start()
            return "break"

    def _on_dnd_drop(self, event):
        data = event.data.strip()
        if os.path.exists(data):
            paths = (data,)
        else:
            try:
                paths = self.root.tk.splitlist(data)
            except tk.TclError:
                paths = (data,)
            if paths and not data.startswith("{") and not os.path.exists(paths[0]):
                paths = (data,)
        if paths:
            if hasattr(self, "tasks") and self.nb.index(self.nb.select()) == self._page_index("tab_tasks"):
                self.tasks.add(paths)
                return
            if len(paths) > 1:
                self.log(self.T("drop_multi").format(len(paths), os.path.basename(paths[0])))
            self.on_drop(paths[0])

    def toggle_lang(self):
        self.lang = "en" if self.lang == "zh" else "zh"
        mt_config.save_env({"MT_LANG": self.lang})
        self.root.title(self.T("title"))
        self._apply_theme()
        for widget, key in self.text_widgets:
            widget.configure(text=self.T(key))
        self._update_theme_button()
        self.components.render()
        self.tasks.render()
        self._sync_page()
        self._update_drop_text()
        self._apply_widget_colors()
        self.log_toggle_btn.configure(text=self.T("log_close" if self.log_visible else "log_open"))
        for i, key in enumerate(("log_copy", "log_select_all", "log_clear")):
            self._log_menu.entryconfigure(i, label=self.T(key))
        trees = [self.engine_tree, self.lib_tree, self.rv_tree]
        if interest is not None:
            trees.extend((self.it_tag_tree, self.it_work_tree, self.it_reco_tree))
        for tree in trees:
            for column, key in tree.heading_keys:
                tree.heading(column, text=self.T(key))
        for key, engine in mt_config.ENGINES.items():
            self.engine_tree.item(key, values=(engine["name"],
                self.T("g_supported" if engine["supported"] else "g_unsupported")))
        self._update_game_label()
        if not self.src_file:
            self.source_var.set(self.T("source_empty"))
        if not self.bg_path:
            self.bg_name_var.set(self.T("bg_none"))
        self._library_refresh()
        self._review_status()
        self.rv_dirty_var.set(self.T("rv_dirty").format(self.review_dirty) if self.review_dirty else "")
        if interest is None:
            return
        self._interest_statics()                 # 下拉框文字、素材库占位提示
        self._interest_refresh()
        self._interest_show_online()
        if self.it_view == "works":
            self.it_hint_var.set(self.T("it_hint_works"))

    def log(self, msg):
        self.q.put(("log", msg))

    # ---- 日志区右键：复制 / 全选 / 清空 ----
    def _log_menu_popup(self, e):
        try:
            self._log_menu.tk_popup(e.x_root, e.y_root)
        finally:
            self._log_menu.grab_release()

    def _log_copy(self):
        try:
            s = self.logbox.get("sel.first", "sel.last")
        except tk.TclError:
            s = self.logbox.get("1.0", "end-1c")
        if s:
            self.root.clipboard_clear()
            self.root.clipboard_append(s)

    def _log_select_all(self):
        self.logbox.focus_set()
        self.logbox.tag_add("sel", "1.0", "end-1c")

    def _log_clear(self):
        self.logbox.config(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.config(state="disabled")

    def on_drop(self, path):
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        path = path.strip().strip('"')
        if not os.path.exists(path):
            # 拖拽/剪贴板可能给出失效路径——早退并明说，而不是报“无法识别内容”误导
            messagebox.showwarning("Info", self.T("path_miss").format(path))
            return
        if not (os.path.isfile(path) and path.lower().endswith(".json")):
            # 不是 json → 尝试引擎识别（目录 / exe / 字幕 / 音视频 / 漫画档）
            eng, name, ok, reason = mt_config.detect_engine(path)
            if ok:
                extract = mt_config.engine_extractor(eng)
                if extract:
                    # 记录游戏信息（后续回写用）并切到游戏汉化页。
                    # 字幕/媒体/漫画文件：只处理拖进来的这一个文件；exe 等其余：按目录
                    if os.path.isdir(path):
                        self.game_path = path
                    elif path.lower().endswith((".srt", ".vtt", ".ass", ".ssa")
                                               + mt_config._MEDIA_EXTS
                                               + mt_config._COMIC_ARCHIVES):
                        self.game_path = path
                    else:
                        self.game_path = os.path.dirname(path)
                    self.game_engine = eng
                    self.game_extract_script = extract
                    self.apply_script = mt_config.engine_applier(eng)
                    self.src_file = self.out_file = self.output_languages = self.media_output = None
                    self.source_var.set(self.T("source_empty"))
                    self.barvar.set(0)
                    self.detail_var.set("")
                    self._set_stage("waiting")
                    self._update_game_label()
                    self._update_actions()
                    self.nb.select(self._engine_page())   # 音视频/漫画有专属板块
                    prompt = self.T("extract_confirm").format(name)
                    if eng in ("media", "comic"):
                        prompt += f"\n\n{self.recognition_label['text']}  {self.sl_var.get()}"
                    if messagebox.askyesno(name, prompt):
                        self.game_extract()
                    else:
                        self.log(f"[engine] {name} — {self.game_path}")
                    return
            else:
                messagebox.showwarning(
                    f"❌ {name} — 不支持",
                    f"引擎：{name}\n\n{reason}")
                self.log(f"[engine] {name}: 不支持 — {reason}")
                return
        self.game_path = self.game_engine = self.game_extract_script = self.apply_script = None
        self._update_game_label()
        self.set_file(path)
        self.nb.select(0)

    def _update_game_label(self):
        engine = mt_config.ENGINES.get(self.game_engine, {}).get("name", self.T("g_unknown"))
        current = self._engine_kind()
        for kind, (engine_var, path_var) in self._input_labels.items():
            engine_var.set(self.T("g_engine").format(engine if kind == current else self.T("g_unknown")))
            path_var.set((self.game_path if kind == current else None) or self.T("game_empty"))
        if self.game_engine in getattr(self, "_recognition_hosts", {}):
            key = "media_source" if self.game_engine == "media" else "comic_source"
            self.recognition_label.configure(text=self.T(key))
            # in_ 装进当前引擎板块（音视频页/漫画页）的挂载点；行本体挂在 nb 下，
            # host 是页面（nb 的子级）的后代——满足 pack(in_) 的同层规则
            self.recognition_languages.pack(fill="x", pady=(7, 0),
                                            in_=self._recognition_hosts[self.game_engine])
        else:
            self.recognition_languages.pack_forget()

    def _update_actions(self):
        idle = self.task is None
        current = self._engine_kind()
        game, media, comic = current == "game", current == "media", current == "comic"
        ready_src = idle and self.src_file and self.game_path
        ready_input = idle and self.game_path and self.game_extract_script
        ready_apply = idle and self.game_path and self.apply_script
        standalone = (media and self.game_path and os.path.isfile(self.game_path)
                      and not self.game_path.lower().endswith(mt_config.VIDEO_EXTS))
        for button in self.video_buttons:
            button.configure(variable=self.external_only if standalone else self.video_mode,
                             state="disabled" if standalone or not idle else "normal")
        states = (
            (self.start_btn, idle and self.src_file),
            (self.g_translate_btn, ready_src and game),
            (self.media_translate_btn, ready_src and media),
            (self.comic_translate_btn, ready_src and comic),
            (self.cancel_btn, self.task in ("translate", "queue", "video") and not self.cancel.is_set()),
            (self.open_btn, idle and (self.media_output or self.out_file)),
            (self.result_btn, idle and self.media_output),
            (self.g_extract_btn, ready_input and game),
            (self.media_extract_btn, ready_input and media),
            (self.comic_extract_btn, ready_input and comic),
            (self.apply_btn, ready_apply and game),
            (self.media_apply_btn, ready_apply and media),
            (self.comic_apply_btn, ready_apply and comic),
            (self.mtool_btn, idle and game),
        )
        for button, enabled in states:
            button.configure(state="normal" if enabled else "disabled")
        if getattr(self, "it_fetch_btn", None) is not None:    # 站点推荐是后台任务，同样排队
            self.it_fetch_btn.configure(state="normal" if idle else "disabled")

    def _start_worker(self, task, target, *args):
        self.task = task
        self._update_actions()
        self.worker = threading.Thread(target=target, args=args, daemon=True)
        self.worker.start()

    def game_extract(self):
        """游戏汉化页：② 提取文本"""
        if not self.game_path or not self.game_extract_script:
            messagebox.showwarning("Info", self.T("g_drop"))
            return
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        check_dependency = {"unity": self._check_and_install_unitypy,
                            "media": self._check_and_install_fw,
                            "comic": self._check_and_install_comic}.get(self.game_engine)
        if self.game_engine == "media" and os.path.isfile(self.game_path):
            sibling = os.path.splitext(self.game_path)[0] + ".srt"
            if os.path.isfile(sibling):
                self._run_extractor(sibling, mt_config.engine_extractor("subtitle"))
                return
        if check_dependency and not check_dependency():
            return
        self._run_extractor(self.game_path, self.game_extract_script)

    def _needs_components(self, keys, optional=False):
        def resume():
            self.nb.select(self._engine_page())
            self._run_extractor(self.game_path, self.game_extract_script)
        started = self.components.start(keys, resume)
        return optional and not started

    def _check_and_install_unitypy(self):
        return mt_config.check_unitypy() or self._needs_components(["unity"])

    def _check_and_install_fw(self):
        if mt_config.check_fasterwhisper():
            return True
        if getattr(sys, "frozen", False):
            messagebox.showerror("OmniTrans", self.T("speech_repair"), parent=self.root)
            return False
        return self._needs_components(["speech"])

    def _check_and_install_comic(self):
        missing = []
        if not mt_config.check_rapidocr():
            missing.append("ocr")
        if not mt_config.check_pillow(engine=True):
            missing.append("image")
        mode = mt_config.load_env().get("MT_COMIC_OCR", "auto").lower()
        japanese = mode == "manga" or (mode != "rapid" and self._languages()[0] == "ja")
        optional = not missing
        if japanese and not mt_config.check_mangaocr():
            missing.append("japanese")
        return not missing or self._needs_components(missing, optional)


    def _resolve_script(self, script):
        """定位引擎脚本：打包 exe 优先查 PyInstaller 数据区(_MEIPASS)，其次 exe 旁，最后源码目录"""
        cands = []
        if getattr(sys, "frozen", False):
            mp = getattr(sys, "_MEIPASS", "")
            if mp:
                cands.append(os.path.join(mp, script))
        cands.append(os.path.join(mt_config.base_dir(), script))
        for c in cands:
            if c and os.path.exists(c):
                return c
        return None

    def _execute_engine(self, script, script_path, args, cap, gate=None):
        import importlib.util
        old_argv, old_stdout = sys.argv, sys.stdout
        error = None
        try:
            if getattr(sys, "frozen", False) and script == "engines/media_extract.py":
                # Use the same bundled runtime for single files and queued projects.
                self._run_speech_worker(args, cap)
            elif getattr(sys, "frozen", False) and script in EXTERNAL_ENGINES:
                self._run_external_engine(script_path, args, cap)
            else:
                spec = importlib.util.spec_from_file_location(os.path.basename(script), script_path)
                mod = importlib.util.module_from_spec(spec)
                sys.argv = [script, *args]
                sys.stdout = cap
                spec.loader.exec_module(mod)
                if script == "engines/subtitle_apply.py":
                    def checkpoint():
                        if (gate or self.cancel).is_set():
                            raise Cancel()
                    cap.outputs = mod.main(checkpoint=checkpoint,
                                           progress=lambda n: self.q.put(("export_progress", n)))
                else:
                    mod.main()
        except Cancel:
            raise
        except SystemExit as exc:
            if exc.code not in (None, 0):
                error = "\n".join([*cap.tail(4), str(exc)])
        except Exception:
            error = traceback.format_exc()[-1500:]
        finally:
            sys.stdout, sys.argv = old_stdout, old_argv
            cap.flush()
        if error is not None:
            raise RuntimeError(error)

    def _run_engine_script(self, script, args, task, on_success):
        script_path = self._resolve_script(script)
        if not script_path:
            messagebox.showerror(self.T("error"), f"Engine script missing / 引擎脚本缺失: {script}")
            return

        def worker():
            cap = _StreamCap(self.q)
            try:
                self._execute_engine(script, script_path, args, cap)
            except Cancel:
                self.q.put(("cancelled", None))
                return
            except RuntimeError as exc:
                self.q.put(("error", str(exc)))
                return
            for line in cap.buf_tail():
                self.log(f"  | {line}")
            try:
                self.q.put(on_success(cap))
            except Exception:
                self.q.put(("error", traceback.format_exc()[-1500:]))

        stage = {"extract": "g_extracting", "apply": "applying", "export": "exporting", "video": "exporting"}[task]
        if task == "video":
            self.cancel.clear()
        self.barvar.set(0)
        self.detail_var.set("")
        self._set_stage(stage)
        self._start_worker(task, worker)

    @staticmethod
    def _run_speech_worker(args, cap):
        import subprocess

        with subprocess.Popen([sys.executable, "--speech-worker", *args],
                              cwd=mt_config.base_dir(), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            for line in process.stdout:
                cap.write(line)
            code = process.wait()
        if code:
            raise SystemExit(f"听译未完成 / Speech recognition failed ({code})")

    @staticmethod
    def _run_external_engine(script, args, cap):
        """冻结界面与需要独立 Python 运行库的引擎使用不同的进程。"""
        import subprocess

        python, _ = mt_config._external_python()
        if not python:
            raise SystemExit("需要将 Python 3.10+ 添加到 PATH / Add Python 3.10+ to PATH.")
        bootstrap = (
            "import os, runpy, site, sys;"
            "base, env_path, script, *args = sys.argv[1:];"
            "site.addsitedir(site.getusersitepackages());"
            "sys.path.insert(0, os.path.dirname(os.path.dirname(script)));"
            "import mt_config;"
            "mt_config.base_dir = lambda: base;mt_config.env_path = lambda: env_path;"
            "sys.argv = [script, *args];"
            "runpy.run_path(script, run_name='__main__')"
        )
        command = [python, "-I", "-u", "-X", "utf8", "-c", bootstrap,
                   mt_config.base_dir(), mt_config.env_path(), script, *args]
        if os.name == "nt":
            from ctypes import windll
            windll.kernel32.SetDllDirectoryW(None)
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       encoding="utf-8", errors="replace",
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            if os.name == "nt":
                windll.kernel32.SetDllDirectoryW(getattr(sys, "_MEIPASS", None))
        with process:
            for line in process.stdout:
                cap.write(line)
            if process.wait() != 0:
                raise SystemExit(process.returncode)

    @staticmethod
    def _extracted_files():
        from pathlib import Path
        files = {}
        for path in Path(mt_config.base_dir()).glob("*[_.]extracted.json"):
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            if path.is_file():
                files[str(path)] = (info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        return files

    def _run_extractor(self, game_path, script):
        before = self._extracted_files()
        self.log(f"[extract] {script} {game_path}")

        def find_output(cap):
            outputs = [path for path, stamp in self._extracted_files().items()
                       if before.get(path) != stamp]
            if len(outputs) == 1:
                return "extracted", outputs[0]
            return "error", ("Could not identify the extracted JSON / 无法确定本次提取的 JSON\n"
                             + "\n".join(outputs or cap.tail(3)))

        args = [game_path]
        if script in ("engines/media_extract.py", "engines/comic_extract.py"):
            args.extend(("--source-language", dict(LANGS)[self.sl_var.get()]))
        if script in ("engines/subtitle_extract.py", "engines/media_extract.py"):
            args.extend(("--target-language", self._languages()[1]))
        self._run_engine_script(script, args, "extract", find_output)

    def pick(self):
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        path = filedialog.askopenfilename(
            title=self.T("pick_file_title"),
            filetypes=[("JSON / MTool", "*.json"),
                       ("Games / EXE", "*.exe"),
                       ("Subtitles", "*.srt *.ass *.ssa *.vtt"),
                       ("Video", "*.mp4 *.mkv *.avi *.mov *.ts *.webm *.wmv"),
                       ("Audio", "*.mp3 *.wav *.m4a *.flac *.ogg *.opus"),
                       ("Comics", "*.cbz *.cbr *.cb7"),
                       ("All files", "*.*")])
        if path:
            self.on_drop(path)

    def pick_folder(self):
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        path = filedialog.askdirectory(title=self.T("pick_folder_title"))
        if path:
            self.on_drop(path)

    def set_file(self, path):
        self.src_file, self.out_file, self.media_output = path, None, None
        self.output_languages = None
        self.source_var.set(path)
        self.detail_var.set("")
        self.barvar.set(0)
        self._set_stage("ready", os.path.basename(path))
        self._update_actions()
        self.log(f"[file] {path}")

    def _languages(self):
        codes = dict(LANGS)
        return codes[self.sl_var.get()], codes[self.tl_var.get()]

    def _translation_workdir(self, sl, tl):
        # Extracted JSON names can coincide across different source directories.
        identity = [os.path.normcase(os.path.realpath(p)) if p else ""
                    for p in (self.src_file, self.game_path)]
        key = json.dumps([*identity, sl, tl], ensure_ascii=False).encode("utf-8")
        return os.path.join(mt_config.base_dir(), "mt_work", hashlib.sha256(key).hexdigest()[:20])

    def run_queued(self, job, gate):
        """Capture UI settings on the Tk thread. Save neither tokens nor endpoints in history."""
        settings = dict(endpoint=self.url_var.get().strip(), api_key=self.key_var.get().strip(),
                        api_header=self.hdr_var.get().strip(), auto_names=self.autonames_var.get(),
                        lang=self.lang, api_type=dict(API_TYPES)[self.type_var.get()], model=self.model_var.get().strip())
        def execute():
            try:
                mt_config.validate_endpoint(settings["api_type"], settings["endpoint"], job["sl"], job["tl"])
                output = self._batch_item(job, gate, settings)
                self.q.put(("job_end", ("done", output, "")))
            except Cancel:
                self.q.put(("job_end", ("cancelled", "", "")))
            except (Exception, SystemExit) as exc:
                msg = str(exc)
                for key in ("api_key", "endpoint"):
                    if settings[key]:
                        msg = msg.replace(settings[key], "***")
                msg = re.sub(r"https?://\S+", "[URL]", msg)
                self.q.put(("job_end", ("failed", "", msg[-700:])))
        self._start_worker("queue", execute)

    def _batch_item(self, job, gate, settings):
        from pathlib import Path
        source = Path(job["src"])
        if not source.exists():
            raise FileNotFoundError(str(source))
        base = Path(mt_config.base_dir())
        folder = base / "mt_work" / "queue" / job["id"]
        folder.mkdir(parents=True, exist_ok=True)
        sl, tl = job["sl"], job["tl"]

        def checkpoint():
            if gate.is_set():
                raise Cancel()

        def engine(script, args):
            checkpoint()
            script_path = self._resolve_script(script)
            if not script_path:
                raise FileNotFoundError(script)
            cap = _StreamCap(self.q)
            token = mt_config.engine_context.set((str(folder), mt_config.env_path()))
            try:
                self._execute_engine(script, script_path, args, cap, gate)
            finally:
                mt_config.engine_context.reset(token)
            checkpoint()
            return getattr(cap, "outputs", [])

        checkpoint()
        kind = None
        if source.is_file() and source.suffix.lower() == ".json":
            src = folder / source.name
            import shutil
            shutil.copyfile(source, src)
            names = source.parent / "names.txt"
            if names.is_file():
                shutil.copyfile(names, folder / "names.txt")
        else:
            kind, name, available, reason = mt_config.detect_engine(str(source))
            if not available or not mt_config.engine_extractor(kind):
                raise ValueError(f"{name or 'Unknown format'} · {reason or source.name}")
            if source.is_file() and kind not in ("media", "subtitle", "comic"):
                source = source.parent
            if kind == "media" and source.is_file() and source.with_suffix(".srt").is_file():
                kind = "subtitle"
            args = [str(source)]
            if kind in ("media","comic"):
                args += ["--source-language",sl]
            if kind in ("media","subtitle"):
                args += ["--target-language",tl]
            engine(mt_config.engine_extractor(kind), args)
            matches = list(folder.glob("*[_.]extracted.json"))
            if len(matches) != 1:
                raise ValueError("无法确定提取文件 / Expected a single extraction")
            src = matches[0]
        pipe = Pipe(str(src), str(folder / "cache"), sl, tl, gate, self._cb, self.log, **settings)
        dst, ok, dropped = pipe.run()
        checkpoint()
        if dropped or pipe.policy_skips:
            self.log(f"Skipped · {dropped + pipe.policy_skips}")
        if job["export"] and kind in ("subtitle", "media", "comic"):
            script = mt_config.ENGINES[kind]["applier"]
            args = [str(source), dst, "--target-language", tl]
            if kind in ("subtitle", "media"):
                args += ["--mode", job.get("video_mode", "external")]
            outputs = engine(script, args)
            if outputs:
                return outputs[0]
        return dst

    def start(self):
        if self.task:
            return
        if not self.src_file:
            messagebox.showinfo("Info", self.T("msg_nofile"))
            self.nb.select(0)
            return
        sl, tl = self._languages()
        api_type = dict(API_TYPES)[self.type_var.get()]
        endpoint = self.url_var.get().strip()
        try:
            mt_config.validate_endpoint(api_type, endpoint, sl, tl)
        except ValueError as e:
            messagebox.showerror(self.T("msg_badurl"), str(e))
            return

        work = self._translation_workdir(sl, tl)
        self.pending_languages = (sl, tl)
        pipe = Pipe(self.src_file, work, sl, tl, self.cancel, self._cb, self.log,
                    endpoint=endpoint, api_key=self.key_var.get().strip(),
                    api_header=self.hdr_var.get().strip(), auto_names=self.autonames_var.get(),
                    lang=self.lang, api_type=api_type, model=self.model_var.get().strip())
        self.cancel.clear()
        self.barvar.set(0)
        self.detail_var.set("")
        self._set_stage("stage_clean")
        self.log(self.T("log_start").format(self.sl_var.get(), self.tl_var.get()))
        self._start_worker("translate", self._work, pipe)

    def _work(self, pipe):
        try:
            self.q.put(("done", pipe.run()))
        except Cancel:
            self.q.put(("cancelled", None))
        except mt_config.ApiError as e:
            self.q.put(("error", e.args[0]))
        except Exception:
            self.q.put(("error", traceback.format_exc()))

    def _cb(self, stage, done, total, note):
        self.q.put(("prog", (stage, done, total, note)))

    def cancel_now(self):
        if self.task == "queue":
            self.tasks.cancel()
            self.cancel.set()
            self._set_stage("log_cancel", tone="hint")
            self._update_actions()
        elif self.task in ("translate", "video") and not self.cancel.is_set():
            self.cancel.set()
            self._set_stage("log_cancel", tone="hint")
            self._update_actions()
            self.log(self.T("log_cancel"))

    def _pick_translation(self):
        if self.out_file and os.path.isfile(self.out_file):
            return self.out_file
        return self._choose_translation()

    def _choose_translation(self):
        return filedialog.askopenfilename(title=self.T("rv_pick"), initialdir=mt_config.base_dir(),
                                          filetypes=[("JSON", "*.json")])

    def _browse_review(self):
        path = self._choose_translation()
        if path:
            self.rv_load(path)

    def export_mtool(self):
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        trfile = self._pick_translation()
        if not trfile:
            return
        args = [trfile]
        if self.game_path and os.path.isdir(self.game_path):
            args += ["--dir", self.game_path]
        else:
            self.log("[mtool] " + self.T("g_mtool_nogame"))
        self.log(f"[mtool] {trfile}")

        def exported(cap):
            match = re.search(r"导出 (\d+) 键.*?→ (.+)", "\n".join(cap.tail(20)))
            return "mtool_done", (match[1], match[2].strip()) if match else None

        self._run_engine_script("engines/mtool_export.py", args, "export", exported)

    def apply_to_game(self):
        if not self.game_path or not self.apply_script:
            messagebox.showwarning("Info", self.T("g_drop"))
            return
        if self.task:
            messagebox.showwarning("Info", self.T("busy"))
            return
        trfile = self._pick_translation()
        if trfile:
            self._offer_apply(trfile)

    def _offer_apply(self, trfile):
        kind = self._engine_kind()
        action, confirm = ("g_apply", "apply_confirm") if kind == "game" else (
            f"{kind}_apply", f"{kind}_apply_confirm")
        extra = ()
        if kind == "media":
            mode = self._export_mode(self.game_path)
            extra = (self.T("video_" + mode), self.T("hint_" + mode))
        if messagebox.askyesno(self.T(action), self.T(confirm).format(
                os.path.basename(trfile), self.game_path, *extra)):
            self._run_applier(self.game_path, trfile, self.apply_script)

    def _export_mode(self, path):
        if os.path.isdir(path) or path.lower().endswith(mt_config.VIDEO_EXTS):
            return self.video_mode.get()
        return "external"

    def _run_applier(self, game_path, trfile, script):
        self.log(f"[apply] {script} {game_path} {trfile}")
        args = [game_path, trfile]
        if script == "engines/subtitle_apply.py":
            args.extend(("--mode", self._export_mode(game_path)))
        if script in ("engines/subtitle_apply.py", "engines/comic_apply.py"):
            languages = self.output_languages if trfile == self.out_file else None
            args.extend(("--target-language", (languages or self._languages())[1]))
        if script == "engines/subtitle_apply.py":
            self._run_engine_script(script, args, "video", lambda cap: ("media_exported", cap.outputs))
        else:
            self._run_engine_script(script, args, "apply", lambda cap: ("applied", game_path))

    def open_out(self):
        path = self.media_output or self.out_file
        if path and os.path.exists(path):
            os.startfile(os.path.dirname(os.path.abspath(path)))

    def save_env(self):
        try:
            sl, tl = self._languages()
            mt_config.save_env({
                "MT_SL": sl,
                "MT_TL": tl,
                "MT_ENDPOINT": self.url_var.get().strip(),
                "MT_API_KEY": self.key_var.get().strip(),
                "MT_API_HEADER": self.hdr_var.get().strip(),
                "MT_AUTO_NAMES": "1" if self.autonames_var.get() else "0",
                "MT_LANG": self.lang,
                "MT_API_TYPE": dict(API_TYPES)[self.type_var.get()],
                "MT_MODEL": self.model_var.get().strip(),
            })
            self.log(self.T("log_cfg").format(mt_config.env_path()))
            messagebox.showinfo(self.T("msg_saved"), self.T("msg_saved_b").format(mt_config.env_path()))
        except Exception as e:
            messagebox.showerror(self.T("msg_savefail"), str(e))

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._poll)

    def _handle_event(self, kind, payload):
        if kind == "job_end":
            self.tasks.finish(*payload)
            return
        if kind == "log":
            self.logbox.config(state="normal")
            self.logbox.insert("end", f"[{time.strftime('%H:%M:%S')}] {payload}\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
            return
        if kind == "export_progress":
            if not self.cancel.is_set():
                self.barvar.set(payload)
                self._set_stage("export_progress", payload)
            return
        if kind == "prog":
            if not self.cancel.is_set():
                stage, done, total, note = payload
                phase = {"clean": "stage_clean", "trans": "stage_trans", "apply": "stage_apply"}[stage]
                pct = done * 100 // max(total, 1)
                self.barvar.set(pct)
                self.detail_var.set(note)
                self._set_stage("progress", phase, done, total, pct)
            return

        self.task = None
        self._update_actions()
        if kind == "done":
            dst, ok, drop = payload
            self.out_file = dst
            self.media_output = None
            self.output_languages = self.pending_languages
            self.pending_languages = None
            self._update_actions()
            self.library_add(dst, ok, drop)
            self.barvar.set(100)
            self._set_stage("done_stage", tone="ok")
            self.detail_var.set(f"ok={ok}, skipped={drop}")
            self.log(f"[output] {dst}")
            if self.game_path and self.apply_script:
                self.nb.select(self._engine_page())
                self._offer_apply(dst)
            else:
                messagebox.showinfo(self.T("msg_done_t"), self.T("msg_done_b").format(ok, drop, dst))
        elif kind == "media_exported":
            self.media_output = payload[0]
            self.library_mark_applied(self.game_path)
            self._update_actions()
            self.barvar.set(100)
            self._set_stage("media_applied", tone="ok")
            self.detail_var.set(os.path.basename(self.media_output))
            files = "\n".join(payload[:5]) + ("\n…" if len(payload) > 5 else "")
            messagebox.showinfo(self.T("media_applied"), files)
        elif kind == "applied":
            self.log(f"[applied] {payload}")
            self.library_mark_applied(payload)
            self.barvar.set(100)
            engine = self._engine_kind()
            done = "applied" if engine == "game" else f"{engine}_applied"
            self._set_stage(done, tone="ok")
            messagebox.showinfo(self.T(done), payload)
        elif kind == "mtool_done":
            self.barvar.set(100)
            self._set_stage("exported", tone="ok")
            if payload:
                messagebox.showinfo(self.T("g_mtool"), self.T("g_mtool_ok").format(*payload))
        elif kind == "reco":
            key, items, errors = payload
            for error in errors:
                self.log("[reco] " + error)
            if items:
                self.it_reco[key] = items
                self._set_stage("reco_done", len(items), tone="ok")
            else:
                self._set_stage("reco_failed", tone="err")
            self._interest_show_online()
        elif kind == "cancelled":
            self._set_stage("cancelled", tone="hint")
            self.log(self.T("log_cancelled"))
        elif kind == "extracted":
            self.set_file(payload)
            self._set_stage("g_extracted", os.path.basename(payload), tone="ok")
        elif kind == "error":
            self._set_stage("error", tone="err")
            self.log(payload)
            messagebox.showerror(self.T("error"), payload[:1500])

# Keep one handle per frozen process, including the speech worker, until Windows
# releases it on exit. The installer checks this name before changing files.
APP_MUTEX = r"Local\OmniTrans.Running.93621BA1-7D07-47DD-A745-6EE4E6BC6586"


def _mark_running():
    import ctypes
    from ctypes import wintypes
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateMutexW
    create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    if not create(None, False, APP_MUTEX):
        raise ctypes.WinError(ctypes.get_last_error())


def _media_worker(engine):
    # Execute only a fixed bundled engine. The working directory is the current
    # queue item's output folder. Configuration always stays next to the EXE.
    import runpy
    script = os.path.join(sys._MEIPASS, "engines", engine)
    sys.argv = [script, *sys.argv[2:]]
    mt_config.engine_context.set((os.getcwd(), mt_config.env_path()))
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    try:
        runpy.run_path(script, run_name="__main__")
    except (Exception, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code in (0, None):
            return
        print(str(exc), flush=True)
        raise SystemExit(1) from None


def main():
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            _mark_running()
        if sys.argv[1:2] == ["--speech-worker"]:
            return _media_worker("media_extract.py")
        if sys.argv[1:2] == ["--export-subtitles"]:
            return _media_worker("subtitle_apply.py")
    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
