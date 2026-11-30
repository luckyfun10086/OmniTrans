# -*- coding: utf-8 -*-
"""在不可见的私有桌面上运行命令：窗口不显示在用户桌面，也不抢键盘焦点。
==========================================================================
GUI 回归测试会创建真实 Tk 窗口并调用 focus_force；在办公环境里弹窗、抢焦点很扰人，
用户也明确要求不要出现测试画面。本脚本用 Win32 私有桌面做隔离：

    python tests/_hidden.py python tests/_test_gui_workspace.py

- 子进程继承本进程的标准输入输出，日志照常打印；退出码原样返回
- 运行期间统计子进程在私有桌面 / 用户桌面上创建的顶层窗口数并写到 stderr，
  作为“窗口确实没出现在用户桌面上”的证据
- 创建私有桌面失败时直接以退出码 97 结束，不退回可见运行；
  非 Windows 上没有可隔离的桌面，按普通方式运行
"""
import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

STARTF_USESTDHANDLES = 0x100
DESKTOP_ALL_ACCESS = 0x000F01FF
DESKTOP_NAME = "OmniTransTests"
INFINITE = 0xFFFFFFFF
DUPLICATE_SAME_ACCESS = 0x2
HIDDEN_FAILED = 97


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


def _bind():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.CreateDesktopW.restype = wintypes.HDESK
    user32.CreateDesktopW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
                                      wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    user32.CloseDesktop.argtypes = (wintypes.HDESK,)
    user32.GetThreadDesktop.restype = wintypes.HDESK
    user32.GetThreadDesktop.argtypes = (wintypes.DWORD,)
    user32.EnumDesktopWindows.argtypes = (wintypes.HDESK, ctypes.c_void_p, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentProcessId.restype = wintypes.DWORD
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    kernel32.GetStdHandle.argtypes = (wintypes.DWORD,)
    kernel32.DuplicateHandle.argtypes = (wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                         ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                                         wintypes.BOOL, wintypes.DWORD)
    kernel32.CreateProcessW.argtypes = (wintypes.LPWSTR, wintypes.LPWSTR, ctypes.c_void_p,
                                        ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD,
                                        ctypes.c_void_p, wintypes.LPCWSTR,
                                        ctypes.POINTER(_STARTUPINFOW),
                                        ctypes.POINTER(_PROCESS_INFORMATION))
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return user32, kernel32


def _inheritable_std_handles(kernel32):
    """把本进程的标准句柄复制成可继承的副本交给子进程；拿不到标准句柄时返回 None。"""
    me = kernel32.GetCurrentProcess()
    invalid = wintypes.HANDLE(-1).value      # INVALID_HANDLE_VALUE（c_void_p 作 restype 时返回 int）
    handles = []
    for which in (-10, -11, -12):          # STD_INPUT / OUTPUT / ERROR
        source = kernel32.GetStdHandle(which)
        copy = wintypes.HANDLE()
        if source in (None, 0, invalid) or not kernel32.DuplicateHandle(
                me, source, me, ctypes.byref(copy), 0, True, DUPLICATE_SAME_ACCESS):
            return None
        handles.append(copy)
    return handles


def _windows_of(kernel32, user32, desktop, pid):
    """desktop 上属于进程 pid 的顶层窗口数"""
    count = [0]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            count[0] += 1
        return True

    user32.EnumDesktopWindows(desktop, ctypes.cast(visit, ctypes.c_void_p), 0)
    return count[0]


def run_hidden(command, cwd):
    """在私有桌面上运行 command（列表），返回 (退出码, 私有桌面窗口峰值, 用户桌面窗口峰值)。"""
    user32, kernel32 = _bind()
    desktop = user32.CreateDesktopW(DESKTOP_NAME, None, None, 0, DESKTOP_ALL_ACCESS, None)
    if not desktop:
        raise OSError(ctypes.get_last_error(), "CreateDesktopW")
    try:
        startup = _STARTUPINFOW()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = DESKTOP_NAME      # 只给桌面名：沿用本进程的窗口站
        handles = _inheritable_std_handles(kernel32)
        if handles:
            startup.dwFlags = STARTF_USESTDHANDLES
            startup.hStdInput, startup.hStdOutput, startup.hStdError = handles
        info = _PROCESS_INFORMATION()
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        if not kernel32.CreateProcessW(None, line, None, None, True, 0, None, cwd,
                                       ctypes.byref(startup), ctypes.byref(info)):
            raise OSError(ctypes.get_last_error(), "CreateProcessW")
        try:
            user_desktop = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
            peak_private = peak_user = 0
            while kernel32.WaitForSingleObject(info.hProcess, 150) == 0x102:   # WAIT_TIMEOUT
                peak_private = max(peak_private,
                                   _windows_of(kernel32, user32, desktop, info.dwProcessId))
                if user_desktop:
                    peak_user = max(peak_user,
                                    _windows_of(kernel32, user32, user_desktop, info.dwProcessId))
            peak_private = max(peak_private,
                               _windows_of(kernel32, user32, desktop, info.dwProcessId))
            if user_desktop:
                peak_user = max(peak_user,
                                _windows_of(kernel32, user32, user_desktop, info.dwProcessId))
            code = wintypes.DWORD()
            kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
            for handle in handles or ():
                kernel32.CloseHandle(handle)
            return code.value, peak_private, peak_user
        finally:
            kernel32.CloseHandle(info.hProcess)
            kernel32.CloseHandle(info.hThread)
    finally:
        user32.CloseDesktop(desktop)


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if sys.platform != "win32":
        return subprocess.call(argv[1:])
    try:
        code, private, visible = run_hidden(argv[1:], os.getcwd())
    except OSError as exc:
        print(f"[hidden] 无法创建私有桌面（{exc}），为避免窗口出现在桌面上已中止；"
              f"退出码 {HIDDEN_FAILED}", file=sys.stderr)
        return HIDDEN_FAILED
    print(f"[hidden] 子进程窗口峰值：私有桌面 {private} 个，用户桌面 {visible} 个",
          file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
