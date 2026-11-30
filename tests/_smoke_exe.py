# -*- coding: utf-8 -*-
"""打包版冒烟：在私有桌面上启动 exe，确认不崩、窗口不出现在用户桌面。
    python tests/_smoke_exe.py dist/OmniTrans-Interests.exe
（进程会在检查后被强制结束，退出码 0 = 启动存活且窗口全部在私有桌面）"""
import ctypes
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _hidden import _bind, _windows_of, DESKTOP_ALL_ACCESS, DESKTOP_NAME  # noqa: E402
from ctypes import wintypes  # noqa: E402
from _hidden import _STARTUPINFOW, _PROCESS_INFORMATION  # noqa: E402

PROCESS_TERMINATE = 0x0001


def main(exe_path):
    exe_path = os.path.abspath(exe_path)
    if not os.path.isfile(exe_path):
        print("exe 不存在:", exe_path)
        return 2
    user32, kernel32 = _bind()
    print("[smoke] creating desktop", flush=True)
    desktop = user32.CreateDesktopW(DESKTOP_NAME, None, None, 0, DESKTOP_ALL_ACCESS, None)
    if not desktop:
        print("无法创建私有桌面")
        return 3
    try:
        print("[smoke] starting exe", flush=True)
        startup = _STARTUPINFOW()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = DESKTOP_NAME
        info = _PROCESS_INFORMATION()
        line = ctypes.create_unicode_buffer('"%s"' % exe_path)
        if not kernel32.CreateProcessW(None, line, None, None, True, 0, None,
                                       os.path.dirname(exe_path),
                                       ctypes.byref(startup), ctypes.byref(info)):
            print("启动失败，GetLastError =", ctypes.get_last_error())
            return 4
        print("[smoke] polling", flush=True)
        user_desktop = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        alive = private_peak = user_peak = 0
        deadline = time.time() + 15
        while time.time() < deadline:
            code = ctypes.wintypes.DWORD()
            if kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code)) \
                    and code.value != 259:                     # STILL_ACTIVE
                alive = 0
                break
            alive = 1
            private_peak = max(private_peak,
                               _windows_of(kernel32, user32, desktop, info.dwProcessId))
            user_peak = max(user_peak,
                            _windows_of(kernel32, user32, user_desktop, info.dwProcessId))
            if private_peak and time.time() > deadline - 11:   # 窗口已出现，再稳 2 秒就收工
                time.sleep(2)
                private_peak = max(private_peak,
                                   _windows_of(kernel32, user32, desktop, info.dwProcessId))
                user_peak = max(user_peak,
                                _windows_of(kernel32, user32, user_desktop, info.dwProcessId))
                break
            time.sleep(0.4)
        print("[smoke] terminating", flush=True)
        kernel32.TerminateProcess(info.hProcess, 0)
        kernel32.WaitForSingleObject(info.hProcess, 5000)
        kernel32.CloseHandle(info.hProcess)
        kernel32.CloseHandle(info.hThread)
        print(f"启动存活: {alive} | 窗口峰值 私有桌面 {private_peak} / 用户桌面 {user_peak}")
        ok = alive and private_peak >= 1 and user_peak == 0
        print("SMOKE", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        user32.CloseDesktop(desktop)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist/OmniTrans-Interests.exe"))
