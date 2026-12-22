"""Run by verify_setup.ps1 on the private desktop with a disposable installation."""
import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys
import time

from _hidden import _bind, DESKTOP_NAME

user, kernel = _bind()
user.GetUserObjectInformationW.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user.IsWindowVisible.argtypes = [wt.HWND]
user.EnumChildWindows.argtypes = [wt.HWND, ctypes.c_void_p, wt.LPARAM]
user.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
                                    wt.UINT, wt.UINT, ctypes.c_void_p]
user.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
kernel.OpenProcess.restype = wt.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]


def owner_path(hwnd):
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return None
    try:
        path = ctypes.create_unicode_buffer(4096)
        size = wt.DWORD(len(path))
        if kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            return Path(path.value)
    finally:
        kernel.CloseHandle(process)


def windows(desktop, parent=None):
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def callback(hwnd, _):
        if user.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(1024)
            if parent:
                user.SendMessageTimeoutW(hwnd, 13, len(buf), ctypes.addressof(buf), 2, 500, None)
            else:
                user.GetWindowTextW(hwnd, buf, len(buf))
            found.append((hwnd, buf.value))
        return True

    if parent:
        user.EnumChildWindows(parent, callback, 0)
    else:
        user.EnumDesktopWindows(desktop, callback, 0)
    return found


def main():
    exe = Path(sys.argv[1]).resolve()
    assert exe.parent.parent.name.startswith("OmniTrans-check-") and exe.name == "OmniTrans.exe"
    desktop = user.GetThreadDesktop(kernel.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    assert user.GetUserObjectInformationW(desktop, 2, name, ctypes.sizeof(name), None)
    assert name.value == DESKTOP_NAME, name.value
    uninstaller = exe.with_name("unins000.exe")
    root = Path(os.environ["SystemRoot"])
    env = dict(os.environ, PATH=os.pathsep.join(map(str, (root/"System32", root))))
    app = subprocess.Popen([str(exe)], cwd=exe.parent, env=env)
    hwnd = None
    try:
        for _ in range(300):
            assert app.poll() is None, "Application exited prematurely"
            hwnd = next((w for w, title in windows(desktop)
                         if title.startswith("OmniTrans") and owner_path(w) == exe), None)
            if hwnd:
                break
            time.sleep(.1)
        assert hwnd, "No running OmniTrans window"
        print("Installed GUI started without Python on PATH", flush=True)
        for program, flags in ((uninstaller, []), (Path(sys.argv[2]), ["/LANG=zh", "/SP-"])):
            expected = "继续卸载" if program == uninstaller else "继续安装"
            preexisting = {w for w, _ in windows(desktop)}
            op = subprocess.Popen([str(program), "/VERYSILENT", "/NORESTART", *flags])
            try:
                text = ""
                for _ in range(160):
                    assert op.poll() is None, f"Expected a running-app notice from {program.name}"
                    for w, title in windows(desktop):
                        if w in preexisting or not title:
                            continue
                        text = " ".join(s for _, s in windows(desktop, w))
                        if "OmniTrans" not in text:
                            continue
                        if "正在运行" in text or "currently running" in text:
                            assert expected in text, text
                            print(program.name, text[:180], flush=True)
                            user.PostMessageW(w, 0x111, 2, 0)  # Cancel this test dialog
                            assert op.wait(timeout=15) != 0
                            break
                    else:
                        time.sleep(.1)
                        continue
                    break
                else:
                    raise AssertionError(f"No running-app notice: {windows(desktop)}")
            finally:
                if op.poll() is None:
                    for w, _ in windows(desktop):
                        if w not in preexisting and "OmniTrans" in " ".join(t for _, t in windows(desktop,w)):
                            user.PostMessageW(w, 0x111, 2, 0)
                    op.wait(timeout=15)
            assert exe.is_file() and uninstaller.is_file() and app.poll() is None
    finally:
        if hwnd and owner_path(hwnd) == exe:
            user.PostMessageW(hwnd, 0x10, 0, 0)  # WM_CLOSE
        assert app.wait(timeout=20) == 0
    print("Running-app detection, cancellation and normal exit PASS")


if __name__ == "__main__":
    main()
