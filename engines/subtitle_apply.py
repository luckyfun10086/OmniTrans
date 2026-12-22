# -*- coding: utf-8 -*-
"""
字幕回写器（SRT / WebVTT / ASS·SSA）
====================================
把译文 {"原文": "译文"} 重建为新字幕文件，写到原文件旁边：
    ep01.srt → ep01.zh.srt（后缀 = 当前目标语言，非破坏性，原文件不动）

- 时间轴 / VTT 头 / ASS 样式完整保留（sidecar 或重新解析原文件）
- 未翻译或译文为空的条目自动保持原文 —— 半成品也能安全输出
- --bi 追加参数生成双语字幕（译文在上，原文在下）

用法：
    python subtitle_apply.py <目录或单个字幕文件> <译文json> [--bi]
"""
import os, sys
_ENG = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_ENG))    # 项目根：mt_config 等
sys.path.insert(0, _ENG)                     # 引擎同目录：subtitle_lib 等
import argparse
import json
import mt_config
import subtitle_lib as lib
import subtitle_extract as sx

def find_sidecar(trfile):
    return mt_config.translation_manifest(trfile, "_subs.json")

def out_path(fname, tl):
    stem, ext = os.path.splitext(fname)
    return f"{stem}.{tl}{ext}"

def write_new_subtitle(src, tl, text, protected):
    """Never truncate input subtitles or earlier exports, even after a language change."""
    number = 1
    while True:
        dst = out_path(src, tl if number == 1 else f"{number}.{tl}")
        number += 1
        if mt_config.project_path(dst) in protected:
            continue
        try:
            with open(dst, "x", encoding="utf-8", newline="") as f:
                f.write(text)
        except FileExistsError:
            continue
        return dst

def _restore_timeline(path, trfile):
    """Only recover a missing sibling SRT when both source and entry match."""
    side = find_sidecar(trfile)
    if not side or not path.lower().endswith(mt_config._MEDIA_EXTS):
        return []
    sibling = os.path.splitext(path)[0] + ".srt"
    if os.path.exists(sibling):
        return []
    with open(side, encoding="utf-8") as f:
        manifest = json.load(f)
    if not manifest.get("src") or mt_config.project_path(manifest["src"]) not in {
            mt_config.project_path(sibling), mt_config.project_path(path)}:
        return []
    entries = manifest.get("files", [])
    if (len(entries) == 1 and entries[0]["format"] == "srt"
            and mt_config.project_path(entries[0]["file"]) == mt_config.project_path(sibling)):
        print(f"从清单恢复时间轴 / Restored timing from {side}")
        return entries
    return []


def _videos(path, entries, mode):
    if mode == "external":
        return {}
    if os.path.isfile(path):
        if path.lower().endswith(mt_config.VIDEO_EXTS):
            return {mt_config.project_path(entries[0]["file"]): [path]}
        return {}
    from media_extract import collect_media
    videos = {}
    for media in collect_media(path):
        if media.lower().endswith(mt_config.VIDEO_EXTS) and mt_config.is_project_file(path, media):
            stem = os.path.splitext(media)[0]
            for ext in lib.SUB_EXTS:
                videos.setdefault(mt_config.project_path(stem + ext), []).append(media)
    return videos


def main(*, checkpoint=lambda: None, progress=lambda percent: None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # Windows 控制台防 GBK 乱码；不换 wrapper 避免 GC 关流
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="Export subtitles")
    parser.add_argument("path")
    parser.add_argument("translation")
    parser.add_argument("--bi", action="store_true")
    parser.add_argument("--mode", choices=("hard", "soft", "external"), default="external")
    parser.add_argument("--target-language")
    args = parser.parse_args()
    path, trfile, bi = args.path, args.translation, args.bi
    tr = mt_config.load_loose_json(trfile)
    tl = sx.tl_suffix(args.target_language)

    if os.path.isfile(path):
        # 单文件入口只处理选中的字幕或媒体的同名字幕，避免使用其他文件的清单。
        _, entries, _ = sx.extract(path, tl)
        if not entries:
            entries = _restore_timeline(path, trfile)
        if not entries:
            raise SystemExit(f"无法读取选定文件的字幕 / No readable subtitles for: {path}")
    elif side := find_sidecar(trfile):
        with open(side, encoding="utf-8") as f:
            manifest = json.load(f)
        if manifest.get("src") and mt_config.project_path(manifest["src"]) != mt_config.project_path(path):
            raise SystemExit("字幕清单与所选素材不匹配，请重新提取 / Subtitle source mismatch")
        entries = manifest["files"]
        print(f"sidecar: {side}（{len(entries)} 个文件的时间轴）")
    else:
        print("未找到 sidecar，重新解析原字幕文件…")
        _, entries, _ = sx.extract(path, tl)

    # Validate the entire batch before opening any output, including legacy manifests.
    if os.path.isdir(path) and any(not mt_config.is_project_file(path, e["file"]) for e in entries):
        raise SystemExit("字幕清单包含其他项目的文件，请重新提取 / Subtitle file outside project")
    if not entries or not os.path.exists(path):
        raise SystemExit("没有找到可导出的字幕 / No subtitles to export")

    protected = {mt_config.project_path(e["file"]) for e in entries}
    videos = _videos(path, entries, args.mode)
    outputs = []
    napplied = ntotal = 0
    for entry in entries:
        checkpoint()
        src = entry["file"]
        if os.path.isdir(path) and not os.path.isfile(src):
            print(f"  ! 原文件已不存在，跳过: {src}")
            continue
        text, applied, total = lib.rebuild(entry, tr, bi=bi)
        matches = videos.get(mt_config.project_path(src))
        if matches:
            from subtitle_cues import parsed_cues, timeline
            from video_export import export_video
            rows = list(timeline(parsed_cues(entry, tr), "both" if bi else "target"))
            for video in matches:
                print(f"  {args.mode} · {video}")
                dst = export_video(video, rows, args.mode, tl, checkpoint=checkpoint, progress=progress)
                outputs.append(dst)
                print(f"  + {dst}  {applied}/{total} 条已翻译")
        else:
            dst = write_new_subtitle(src, tl, text, protected)
            outputs.append(dst)
            print(f"  + {dst}  {applied}/{total} 条已翻译")
        napplied += applied
        ntotal += total
    if not outputs:
        raise SystemExit("原字幕已移走，请重新提取 / No source subtitles remain")
    print(f"字幕回写完成：{napplied}/{ntotal} 条已翻译，其余保持原文。"
          f"输出 {len(outputs)} 个文件，原文件未改动。")
    return outputs

if __name__ == "__main__":
    main()
