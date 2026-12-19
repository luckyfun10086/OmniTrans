# -*- coding: utf-8 -*-
r"""
漫画回写器（嵌字）
==================
把译文 {"原文": "译文"} 嵌回页面：每个 OCR 区域用边缘取样底色填充后，
按框自动排版绘制译文（竖长框 + 中日文 → 竖排；字号自动收缩）。
未翻译的条目保持原文重绘，半成品也能安全输出。

输出非破坏性：
    文件夹  MyManga/  → 同级 MyManga.zh/
    单档案  vol1.cbz  → 同级 vol1.zh.cbz

用法：
    python comic_apply.py <漫画文件夹或 .cbz> <译文json>
依赖：
    pip install Pillow     （GUI 会弹窗自动安装；字体用系统 CJK 字体，可用 .env MT_FONT 指定）
"""
import os, sys, zipfile
_ENG = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_ENG))    # 项目根：mt_config 等
sys.path.insert(0, _ENG)                     # 引擎同目录：comic_lib 等
import argparse
import json
import mt_config
import comic_lib as lib
import subtitle_extract as sx    # tl_suffix 复用

def reserve_output(stem, tl, archive):
    """Reserve a new sibling even when a queued input already has the target suffix."""
    number = 1
    while True:
        suffix = "" if number == 1 else f".{number}"
        target = f"{stem}{suffix}.{tl}"
        try:
            if archive:
                return target + ".cbz", zipfile.ZipFile(target + ".cbz", "x", zipfile.ZIP_STORED)
            os.mkdir(target)
            return target, None
        except FileExistsError:
            number += 1


def find_sidecar(trfile):
    return mt_config.translation_manifest(trfile, "_comic.json")

def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="Export translated comic")
    parser.add_argument("path")
    parser.add_argument("translation")
    parser.add_argument("--target-language")
    args = parser.parse_args()
    path, trfile = args.path, args.translation
    tr = mt_config.load_loose_json(trfile)
    tl = sx.tl_suffix(args.target_language)
    side = find_sidecar(trfile)
    if not side:
        raise SystemExit(f"未找到 sidecar（*_comic.json）。请先运行 comic_extract.py，"
                         f"译文应来自其输出 {os.path.basename(trfile)}。")
    with open(side, encoding="utf-8") as f:
        src = json.load(f)
    if not os.path.exists(path) or mt_config.project_path(src["src"]) != mt_config.project_path(path):
        raise SystemExit("漫画清单与所选素材不匹配，请重新提取 / Comic source mismatch")
    pages = src["pages"]
    # Old manifests may contain relative page references. Match against the actual
    # project before writing, then use the newly collected paths for rendering.
    archive = os.path.isfile(path)
    def page_key(pg):
        if archive and pg["kind"] == "zip" and mt_config.project_path(pg["zip"]) == mt_config.project_path(path):
            return pg["ref"]
        if not archive and pg["kind"] == "file" and mt_config.is_project_file(path, pg["ref"]):
            return mt_config.project_path(pg["ref"])
        raise SystemExit("漫画页面不属于所选素材 / Comic page outside project")

    current = {page_key(pg): pg for pg in lib.collect_pages(path)}
    for page in pages:
        key = page_key(page)
        if key not in current:
            raise SystemExit("找不到漫画页面，请重新提取 / Comic page missing")
        page.update(current[key])
    if not pages:
        raise SystemExit("sidecar 里没有页面数据（提取时一页都没 OCR 成功？）")
    if lib.find_font(20) is None:
        raise SystemExit("未找到可用的 CJK 字体。请在 .env 里用 MT_FONT 指定一个字体文件路径"
                         "（如 C:\\Windows\\Fonts\\msyh.ttc）。")

    from PIL import Image, ImageDraw

    nreg = napplied = nskip_frag = nskip_art = 0

    def try_render(d, img, r):
        nonlocal nreg, napplied, nskip_frag, nskip_art
        result = lib.paint_region(d, img, r, tr, tl)
        nreg += 1
        napplied += result == "translated"
        nskip_frag += result == "fragment"
        nskip_art += result == "art"


    if archive:
        out_path, output = reserve_output(os.path.splitext(src["src"])[0], tl, True)
        with output as zout:
            for pg in pages:
                img = lib.load_page_image(pg)
                d = ImageDraw.Draw(img)
                for r in pg["regions"]:
                    try_render(d, img, r)
                data, _ = lib.page_bytes(pg, img)
                zout.writestr(pg["ref"], data)
    else:
        out_path, _ = reserve_output(src["src"].rstrip("\\/"), tl, False)
        for pg in pages:
            img = lib.load_page_image(pg)
            d = ImageDraw.Draw(img)
            for r in pg["regions"]:
                try_render(d, img, r)
            rel = os.path.relpath(pg["ref"], src["src"])
            data, ext = lib.page_bytes(pg, img)
            dstf = os.path.join(out_path, rel)
            os.makedirs(os.path.dirname(dstf) or out_path, exist_ok=True)
            root, _ = os.path.splitext(dstf)
            with open(root + ext, "xb") as f:
                f.write(data)
    lib.close_zips()
    print(f"嵌字完成：{napplied}/{nreg} 处已翻译；跳过残片 {nskip_frag}、画面上的字 {nskip_art}；"
          f"输出 {len(pages)} 页 → {out_path}（原文件未改动）")

if __name__ == "__main__":
    main()
