"""Runtime and optional components used by the translation workbench."""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import mt_config

# Registry keys are the only valid input to the installer.
PACKAGES = {
    "speech": ("faster-whisper", "faster_whisper", "音视频听译", "Speech recognition"),
    "ocr": ("rapidocr-onnxruntime", "rapidocr_onnxruntime", "漫画文字识别", "Comic OCR"),
    "image": ("Pillow", "PIL", "漫画嵌字", "Lettering"),
    "unity": ("UnityPy", "UnityPy", "Unity 游戏", "Unity games"),
    "japanese": ("manga-ocr", "manga_ocr", "日漫竖排 · 可选", "Japanese OCR · optional"),
}
PROBE = """
import sys, json, importlib, importlib.metadata as md, site
site.addsitedir(site.getusersitepackages())
result = {"python": sys.version.split()[0]}
for key, (pkg, mod) in json.loads(sys.argv[1]).items():
    try:
        importlib.import_module(mod)
        result[key] = md.version(pkg)
    except ModuleNotFoundError as exc:
        result[key] = "" if exc.name == mod else "!" + str(exc)
    except Exception as exc:
        result[key] = "!" + str(exc)
print("OMNITRANS_PROBE " + json.dumps(result))
"""


def run(command, *, timeout=900):
    # A frozen process inherits the bootloader's DLL search directory.
    frozen = getattr(sys, "frozen", False) and os.name == "nt"
    if frozen:
        from ctypes import windll
        windll.kernel32.SetDllDirectoryW(None)
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        if frozen:
            windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
    with process:
        try:
            out = process.communicate(timeout=timeout)[0]
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError("操作超时 / Operation timed out")
        if process.returncode:
            raise RuntimeError(out.strip()[-900:] or f"Exit {process.returncode}")
        return out


def runtime():
    if not getattr(sys, "frozen", False):
        return sys.executable
    mt_config._external_python.cache_clear()
    return mt_config._external_python()[0]


def bundled_speech():
    return bool(getattr(sys, "frozen", False))


def probe(python, keys=None):
    modules = {key: PACKAGES[key][:2] for key in (PACKAGES if keys is None else keys)}
    status = {"python": ""}
    if bundled_speech() and "speech" in modules:
        modules.pop("speech")
        status["speech"] = "bundled" if mt_config.check_fasterwhisper() else "!Bundled runtime missing"
    if not python or not modules:
        return status
    result = run([python, "-I", "-X", "utf8", "-c", PROBE, json.dumps(modules)], timeout=120)
    for line in reversed(result.splitlines()):
        if line.startswith("OMNITRANS_PROBE "):
            status.update(json.loads(line.split(" ", 1)[1]))
            return status
    raise RuntimeError("组件检测无响应 / No component status")


def ready(value):
    return bool(value) and not value.startswith("!")


def ensure_runtime(report):
    python = runtime()
    if not python:
        winget = shutil.which("winget")
        if not winget:
            raise RuntimeError("请先安装 Python 3.11 或 Windows 应用安装程序，再点重新检测。"
                               " / Install Python 3.11 or Windows App Installer and rescan.")
        report("Python 3.11 · WinGet")
        run([winget, "install", "--id", "Python.Python.3.11", "--exact", "--source", "winget",
             "--scope", "user", "--silent", "--disable-interactivity",
             "--accept-package-agreements", "--accept-source-agreements"])
        python = runtime()
        if not python:
            raise RuntimeError("请重启后重新检测 Python / Restart and rescan Python")
    if getattr(sys, "frozen", False):
        dest = Path(os.environ["LOCALAPPDATA"]) / "OmniTrans" / "runtime"
        tool = dest / "Scripts" / "python.exe"
        if not tool.exists():
            report("OmniTrans · Python venv")
            run([python, "-I", "-m", "venv", "--system-site-packages", str(dest)])
        python = runtime()
        if not python or Path(python).resolve() != tool.resolve():
            raise RuntimeError("独立环境创建失败 / Failed to initialize private Python")
    return python


def install(keys, report):
    keys = list(dict.fromkeys(keys))
    if not keys or not set(keys) <= PACKAGES.keys():
        raise ValueError("Unknown component")
    if bundled_speech() and "speech" in keys:
        keys.remove("speech")
        if not keys:
            return None, probe(None, ["speech"])
    python = ensure_runtime(report)
    status = probe(python, keys)
    missing = [key for key in keys if not ready(status.get(key))]
    if missing:
        specs = [PACKAGES[key][0] for key in missing]
        report("pip · " + ", ".join(specs))
        run([python, "-I", "-m", "pip", "install", "--disable-pip-version-check",
             "--no-input", "--upgrade", *specs])
        importlib.invalidate_caches()
    status = probe(python)
    failed = [PACKAGES[key][0] + " " + status.get(key, "") for key in keys if not ready(status.get(key))]
    if failed:
        raise RuntimeError("安装后检测失败 / Import failed\n" + "\n".join(failed))
    return python, status


class Center:
    def __init__(self, app, page):
        self.app = app
        self.page = page
        self.events = queue.Queue()
        self.running = False
        self.status = {}
        self.runtime = ""
        self.note = tk.StringVar()
        self.path = tk.StringVar()
        row = ttk.Frame(page)
        row.pack(fill="x", pady=(0, 8))
        self.scan_btn = app._button(row, "rescan", self.scan)
        self.scan_btn.pack(side="left")
        self.install_btn = app._button(row, "install_selected", self.selected, style="Accent.TButton")
        self.install_btn.pack(side="right")
        self.all_btn = app._button(row, "install_common", lambda: self.start(list(PACKAGES)[:-1]))
        self.all_btn.pack(side="right", padx=6)
        self.tree = ttk.Treeview(page, columns=("use", "package", "state"), show="headings",
                                 height=5, selectmode="extended")
        for name, w in (("use", 150), ("package", 165), ("state", 180)):
            self.tree.column(name, width=w, minwidth=90)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.selected())
        ttk.Label(page, textvariable=self.path, style="Hint.TLabel").pack(fill="x", pady=(6, 2))
        ttk.Label(page, textvariable=self.note).pack(fill="x")
        self.render()

    def render(self):
        t = self.app.T
        for col, key in zip(self.tree["columns"], ("use_case", "package", "state")):
            self.tree.heading(col, text=t(key))
        for key, (pkg, _, zh, en) in PACKAGES.items():
            value = self.status.get(key)
            label = t("unchecked") if value is None else (
                "✓ " + value if ready(value) else t("broken") if value else t("dep_missing"))
            if key == "speech" and bundled_speech():
                label = t("speech_builtin").split(" · ")[0] if mt_config.check_fasterwhisper() else t("broken")
            row = (zh if self.app.lang == "zh" else en, pkg, label)
            if self.tree.exists(key):
                self.tree.item(key, values=row)
            else:
                self.tree.insert("", "end", iid=key, values=row)
        self.path.set(f"Python {self.status.get('python', '')}  {self.runtime or self.app.T('runtime_auto')}")
        if not self.running:
            self.note.set(t("component_tip"))

    def scan(self):
        if not self.running and not self.app.task:
            self._work([])

    def selected(self):
        keys = self.tree.selection()
        if keys:
            self.start(keys)
        else:
            self.note.set(self.app.T("select_component"))

    def start(self, keys, resume=None):
        if self.running or self.app.task:
            messagebox.showwarning("OmniTrans", self.app.T("busy"))
            return
        if bundled_speech() and "speech" in keys:
            keys = [key for key in keys if key != "speech"]
            if not keys:
                message = "speech_builtin" if mt_config.check_fasterwhisper() else "speech_repair"
                self.note.set(self.app.T(message))
                return False
        if messagebox.askyesno(self.app.T("tab_components"), self.app.T("component_confirm").format(
                ", ".join(PACKAGES[key][0] for key in keys)), parent=self.app.root):
            self.app.nb.select(self.app._page_index("tab_components"))
            self._work(keys, resume)
            return True
        return False

    def _work(self, keys, resume=None):
        self.running = True
        self.resume = resume
        self.note.set(self.app.T("checking"))
        for btn in (self.scan_btn, self.install_btn, self.all_btn):
            btn.state(["disabled"])
        if keys:
            self.app.task = "components"
            self.app._update_actions()

        def execute():
            try:
                if keys:
                    result = install(keys, lambda msg: self.events.put(("progress", msg)))
                else:
                    python = runtime()
                    result = (python, probe(python))
                self.events.put(("ok", result))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=execute, daemon=True).start()
        self.page.after(80, self._poll)

    def _poll(self):
        try:
            kind, data = self.events.get_nowait()
        except queue.Empty:
            self.page.after(80, self._poll)
            return
        if kind == "progress":
            self.note.set(data)
            self.app.log(data)
            self.page.after(80, self._poll)
            return
        self.running = False
        if self.app.task == "components":
            self.app.task = None
            self.app._update_actions()
        for btn in (self.scan_btn, self.install_btn, self.all_btn):
            btn.state(["!disabled"])
        if kind == "error":
            self.app.log(data)
            self.note.set(self.app.T("component_error"))
            messagebox.showerror(self.app.T("tab_components"), data, parent=self.app.root)
            return
        self.runtime, self.status = data
        self.render()
        self.app._refresh_dep_status()
        for key, value in self.status.items():
            if value.startswith("!"):
                self.app.log(f"{key} · {value[1:]}")
        if self.resume:
            self.resume()
