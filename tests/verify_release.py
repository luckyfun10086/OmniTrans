"""Run the Windows translation release tests without using personal project data.

Set RENPY_SDK to the extracted SDK directory. FFmpeg, UnityPy and the build
dependencies should be available in this Python environment. To test the
installer itself, use verify_setup.ps1 on an account without OmniTrans.
"""
import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CORE = """components updates export_isolation marker_spacing subtitle media video_export comic
routing rpg rva rva_pipeline krkr renpy tyrano mtoolexport unity_roundtrip
aibatch engine_matrix autonames custom loosejson""".split()
GUI = """gui_feedback tasks subtitle_studio comic_studio gui_workspace
gui_click gui_dnd hardening""".split()


def stage(folder):
    for sub in ("", "engines", "scripts", "tests"):
        (folder / sub).mkdir(exist_ok=True)
        for file in (ROOT / sub).glob("*.py"):
            if file.name not in {"interest.py", "catalog.py"}:
                shutil.copy2(file, folder / sub / file.name)
    for name in ("LICENSE", "README.md", "README.zh-CN.md"):
        shutil.copy2(ROOT / name, folder / name)


def command(folder, suite):
    test = f"tests/_test_{suite}.py"
    cmd = [sys.executable, "-B", test]
    if suite in GUI:
        cmd = [sys.executable, "-B", "tests/_hidden.py", *cmd]
    if suite == "gui_workspace":
        # The public build contains only the translation workspace.
        tree = ast.parse((folder / test).read_text(encoding="utf-8"))
        methods = [f"WorkspaceTest.{n.name}" for n in ast.walk(tree)
                   if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
                   and not n.name.startswith("test_interest")]
        if not methods:
            raise ValueError("No workspace tests found")
        cmd.extend(methods)
    return cmd


def main():
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    if env.get("RENPY_SDK"):
        env["RENPY_SDK"] = str(Path(env["RENPY_SDK"]).resolve())
    failures = []
    with tempfile.TemporaryDirectory(prefix="OmniTrans-release-") as temp:
        folder = Path(temp)
        stage(folder)
        for suite in CORE + GUI:
            try:
                run = subprocess.run(command(folder, suite), cwd=folder, env=env, timeout=240,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     encoding="utf-8", errors="replace")
                log = run.stdout
                ok = not run.returncode and "skipped=" not in log and "SKIP：" not in log
                if suite == "engine_matrix":
                    ok = ok and not any(line.startswith("△") and "跳过" in line for line in log.splitlines())
                    for line in log.splitlines():
                        if "media：" in line or "media→字幕" in line:
                            print(line, flush=True)
            except subprocess.TimeoutExpired:
                ok, log = False, "Timeout"
            if not ok:
                failures.append(suite)
                print(log[-2500:])
            print(suite, "PASS" if ok else "FAIL", flush=True)
        # Windows can hold the final subprocess's working directory open for
        # a moment. Wait for its release before TemporaryDirectory cleans up.
        for attempt in range(51):
            try:
                shutil.rmtree(folder)
                break
            except PermissionError as exc:
                if exc.winerror != 32 or attempt == 50:
                    raise
                time.sleep(.1)
    print(f"{len(CORE)+len(GUI)} suites, failures: {failures}")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
