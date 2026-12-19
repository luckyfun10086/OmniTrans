"""Explicit, user-initiated checks against the project's GitHub releases."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
import tempfile
import threading
from tkinter import messagebox
import urllib.request
import webbrowser

VERSION = "4.0.0"
REPO = "luckyfun10086/OmniTrans"
RELEASES = f"https://github.com/{REPO}/releases"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"


@dataclass(frozen=True)
class Update:
    tag: str
    name: str
    url: str
    sha256: str
    size: int


def _version(tag):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+",tag):
        raise ValueError("Invalid version")
    return tuple(map(int,tag.lstrip("v").split(".")))


def select_release(data, current=VERSION):
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease") or _version(tag)<=_version(current):
        return None
    name = f"OmniTrans-{tag.lstrip('v')}-Windows-x64-Setup.exe"
    url = f"{RELEASES}/download/{tag}/{name}"
    for entry in data.get("assets", []):
        if entry.get("name") != name:
            continue
        digest = entry.get("digest") or ""
        size = int(entry.get("size",0))
        if (entry.get("browser_download_url") != url or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}",digest)
                or not 0 < size <= 1024**3):
            raise ValueError("安装包地址或校验值异常 / Invalid release metadata")
        return Update(tag,name,url,digest[7:].lower(),size)
    raise ValueError("没有适用的 Windows 安装包 / No compatible Windows installer")


def check():
    request = urllib.request.Request(LATEST,headers={"Accept":"application/vnd.github+json",
                                                      "User-Agent":"OmniTrans/"+VERSION})
    with urllib.request.urlopen(request,timeout=20) as response:
        return select_release(json.load(response))


def download(release, report, folder=None):
    root = Path(folder or tempfile.mkdtemp(prefix="OmniTrans-update-"))
    path = root/release.name
    part = root/(release.name+".partial")
    if path.exists() or part.exists():
        raise FileExistsError(str(path))
    sha = hashlib.sha256()
    size = 0
    try:
        with urllib.request.urlopen(release.url,timeout=90) as response, part.open("xb") as f:
            while chunk := response.read(256*1024):
                size += len(chunk)
                if size>release.size:
                    raise ValueError("Unexpected installer size")
                sha.update(chunk)
                f.write(chunk)
                report(round(100*size/release.size))
        if size != release.size or sha.hexdigest()!=release.sha256:
            raise ValueError("安装包校验失败 / Installer verification failed")
        part.rename(path)
        return path
    finally:
        part.unlink(missing_ok=True)


def prompt(app):
    if app.task or getattr(app,"updating",False):
        messagebox.showinfo("OmniTrans",app.T("busy"))
        return
    app.updating = True
    events = Queue()
    button = app.update_btn
    button.state(["disabled"])
    tr = lambda zh,en: zh if app.lang=="zh" else en
    button.configure(text=tr("检测中…","Checking…"))
    def worker(release=None):
        try:
            if release is None:
                events.put(("result",check()))
            else:
                events.put(("installer",download(release,lambda p:events.put(("progress",p)))))
        except Exception as exc:
            events.put(("error",str(exc)))

    def finish():
        app.updating = False
        button.configure(text=app.T("check_update"))
        button.state(["!disabled"])

    def poll():
        try:
            kind,value = events.get_nowait()
        except Empty:
            app.root.after(150,poll)
            return
        if kind=="progress":
            button.configure(text=f"{value}%")
            app.root.after(10,poll)
            return
        if kind=="result" and value and messagebox.askyesno(
                "OmniTrans",tr("发现新版本，是否下载并校验安装包？","Download and verify the update?")+
                f"\n{value.tag}  ·  {value.size/1048576:.1f} MB"):
            threading.Thread(target=worker,args=(value,),daemon=True).start()
            app.root.after(100,poll)
            return
        finish()
        if kind=="error":
            if messagebox.askyesno("OmniTrans",value+"\n\n"+tr("打开官方发布页？","Open GitHub releases?")):
                webbrowser.open(RELEASES)
        elif kind=="result" and not value:
            messagebox.showinfo("OmniTrans",tr("当前已是最新版本。","You have the latest version."))
        elif kind=="installer":
            if app.task:
                os.startfile(str(value.parent))
                return
            if messagebox.askyesno("OmniTrans",tr("已校验 SHA-256。安装包未签名。现在关闭并启动安装向导？",
                                                  "SHA-256 verified. Unsigned installer. Close and run setup now?")):
                if not app.confirm_close(updating=True):
                    os.startfile(str(value.parent))
                    return
                try:
                    subprocess.Popen([str(value)],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                except OSError as exc:
                    messagebox.showerror("OmniTrans",str(exc))
                else:
                    app.root.destroy()
            else:
                os.startfile(str(value.parent))

    threading.Thread(target=worker,daemon=True).start()
    app.root.after(100,poll)
