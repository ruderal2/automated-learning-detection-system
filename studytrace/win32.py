from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    from PIL import Image, ImageGrab
except Exception:  # pragma: no cover - Pillow is a runtime requirement
    Image = None  # type: ignore[assignment]
    ImageGrab = None  # type: ignore[assignment]

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
wtsapi32 = ctypes.windll.wtsapi32

SW_RESTORE = 9
DWMWA_EXTENDED_FRAME_BOUNDS = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DESKTOP_READOBJECTS = 0x0001
DESKTOP_SWITCHDESKTOP = 0x0100
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
PBT_APMSUSPEND = 0x0004
PBT_APMRESUMEAUTOMATIC = 0x0012
WTS_SESSION_LOCK = 0x0007
WTS_SESSION_UNLOCK = 0x0008
NOTIFY_FOR_THIS_SESSION = 0


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wt.DWORD),
    ]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HANDLE
_WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [_WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.OpenInputDesktop.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
user32.OpenInputDesktop.restype = wt.HANDLE
user32.CloseDesktop.argtypes = [wt.HANDLE]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
wtsapi32.WTSRegisterSessionNotification.argtypes = [wt.HWND, wt.DWORD]
wtsapi32.WTSUnRegisterSessionNotification.argtypes = [wt.HWND]
kernel32.GetTickCount64.restype = ctypes.c_ulonglong
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    exe_path: str
    process_name: str
    app_name: str
    rect: tuple[int, int, int, int]
    monitor_rect: tuple[int, int, int, int]
    fullscreen: bool
    is_self: bool
    is_desktop: bool

    @property
    def width(self) -> int:
        return max(0, self.rect[2] - self.rect[0])

    @property
    def height(self) -> int:
        return max(0, self.rect[3] - self.rect[1])

    @property
    def window_key(self) -> str:
        raw = f"{self.process_name}|{self.title[:160]}|{self.width}x{self.height}".encode(
            "utf-8", "replace"
        )
        return hashlib.sha1(raw).hexdigest()[:20]


def set_process_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def set_app_user_model_id(app_id: str = "StudyTrace.Desktop.1") -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    # Remove control characters and normalize whitespace, cap for safety.
    text = "".join(ch for ch in buf.value if ch >= " " or ch == "\t")
    return " ".join(text.split())[:300]


def get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value[:128]


def _process_path(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = RECT()
    # DWM extended bounds excludes the invisible resize border/shadow.
    try:
        if dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
        ) == 0:
            if rect.right > rect.left and rect.bottom > rect.top:
                return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception:
        pass
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    return 0, 0, 0, 0


def _monitor_rect(hwnd: int) -> tuple[int, int, int, int]:
    mon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        r = info.rcMonitor
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def get_active_window() -> WindowInfo | None:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = _process_path(int(pid.value))
    process = Path(exe).name if exe else ""
    app = _friendly_app_name(process)
    title = get_window_text(hwnd)
    cls = get_class_name(hwnd)
    rect = _window_rect(hwnd)
    mon = _monitor_rect(hwnd)
    fullscreen = False
    if rect[2] > rect[0] and rect[3] > rect[1]:
        fullscreen = (
            rect[0] <= mon[0] + 2
            and rect[1] <= mon[1] + 2
            and rect[2] >= mon[2] - 2
            and rect[3] >= mon[3] - 2
        )
    is_self = int(pid.value) == os.getpid()
    is_desktop = cls in {"Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"} and (
        not title or "Program Manager" in title
    )
    return WindowInfo(
        hwnd=int(hwnd),
        title=title,
        class_name=cls,
        pid=int(pid.value),
        exe_path=exe,
        process_name=process,
        app_name=app,
        rect=rect,
        monitor_rect=mon,
        fullscreen=fullscreen,
        is_self=is_self,
        is_desktop=is_desktop,
    )


def _friendly_app_name(process: str) -> str:
    if not process:
        return "未知应用"
    stem = process[:-4] if process.lower().endswith(".exe") else process
    mapping = {
        "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "code": "VS Code",
        "devenv": "Visual Studio", "pycharm64": "PyCharm", "idea64": "IntelliJ IDEA",
        "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint",
        "acrobat": "Acrobat", "acrord32": "Acrobat Reader", "sumatrapdf": "SumatraPDF",
        "notion": "Notion", "obsidian": "Obsidian", "typora": "Typora",
        "potplayer": "PotPlayer", "vlc": "VLC", "bilibili": "哔哩哔哩",
        "wechat": "微信", "qq": "QQ", "telegram": "Telegram", "discord": "Discord",
        "explorer": "文件资源管理器", "studytrace": "学迹",
    }
    return mapping.get(stem.lower(), stem[:40])


def is_locked() -> bool:
    if os.name != "nt":
        return False
    try:
        desktop = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS | DESKTOP_SWITCHDESKTOP)
        if not desktop:
            return True
        user32.CloseDesktop(desktop)
        return False
    except Exception:
        return False


def idle_seconds() -> int:
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    tick = int(kernel32.GetTickCount64())
    last = int(info.dwTime)
    # GetTickCount64 is 64-bit while dwTime is the low 32 bits of the same clock.
    last64 = (tick & ~0xFFFFFFFF) | last
    if last64 > tick:
        last64 -= 0x100000000
    return max(0, int((tick - last64) / 1000))


def capture_rect(rect: tuple[int, int, int, int]) -> "Image.Image":
    if ImageGrab is None:
        raise RuntimeError("Pillow is not available")
    left, top, right, bottom = rect
    if right <= left or bottom <= top:
        raise ValueError("invalid capture rectangle")
    # Keep a small context margin but never outside the virtual desktop.
    vx = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    vy = user32.GetSystemMetrics(77)
    vw = user32.GetSystemMetrics(78)
    vh = user32.GetSystemMetrics(79)
    if vw > 0 and vh > 0:
        left = max(vx, left)
        top = max(vy, top)
        right = min(vx + vw, right)
        bottom = min(vy + vh, bottom)
    return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)


_PET_TITLE_RE = re.compile(
    r"(桌宠|桌面宠物|dsh-pet|desktop\s*pet|shimeji|live2d|bongo\s*cat|desktop\s*goose)",
    re.IGNORECASE,
)


def pet_overlay_rects(exclude_hwnd: int = 0) -> list[tuple[int, int, int, int]]:
    """Find visible desktop-pet windows so their pixels can be blurred out.

    The app also has a title rule that stops capturing a pet when it is the
    active window. This second layer handles always-on-top pets overlapping an
    otherwise legitimate study window.
    """
    found: list[tuple[int, int, int, int]] = []

    @_WNDENUMPROC
    def _callback(hwnd, _lparam):
        try:
            if int(hwnd) == int(exclude_hwnd) or not user32.IsWindowVisible(hwnd):
                return True
            title = get_window_text(hwnd)
            if not title or not _PET_TITLE_RE.search(title):
                return True
            rect = _window_rect(hwnd)
            if rect[2] - rect[0] >= 20 and rect[3] - rect[1] >= 20:
                found.append(rect)
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(_callback, 0)
    except Exception:
        pass
    return found[:10]


def image_is_blank(img: "Image.Image") -> bool:
    try:
        gray = img.convert("L")
        lo, hi = gray.getextrema()
        return hi <= 10 or (hi - lo) <= 1
    except Exception:
        return False


def register_session_notification(hwnd: int) -> bool:
    try:
        return bool(wtsapi32.WTSRegisterSessionNotification(int(hwnd), NOTIFY_FOR_THIS_SESSION))
    except Exception:
        return False


def unregister_session_notification(hwnd: int) -> None:
    try:
        wtsapi32.WTSUnRegisterSessionNotification(int(hwnd))
    except Exception:
        pass


def register_hotkey(hwnd: int, hotkey_id: int, modifiers: int, vk: int) -> bool:
    try:
        return bool(user32.RegisterHotKey(int(hwnd), hotkey_id, modifiers, vk))
    except Exception:
        return False


def unregister_hotkey(hwnd: int, hotkey_id: int) -> None:
    try:
        user32.UnregisterHotKey(int(hwnd), hotkey_id)
    except Exception:
        pass


def focus_window(hwnd: int) -> None:
    try:
        user32.ShowWindow(int(hwnd), SW_RESTORE)
        user32.SetForegroundWindow(int(hwnd))
    except Exception:
        pass


def open_folder(path: str | Path) -> None:
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        pass


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    script = Path(sys.argv[0]).resolve()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{script}" --background'


def set_autostart(enabled: bool) -> bool:
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, "StudyTrace", 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, "StudyTrace")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def is_autostart_enabled() -> bool:
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "StudyTrace")
            return bool(value)
    except OSError:
        return False


def apply_private_acl(path: Path) -> None:
    """Best-effort current-user-only ACL for the data directory.

    Windows inherits the user's LOCALAPPDATA ACL by default. This adds an
    explicit protected DACL when icacls is available; failures are non-fatal.
    """
    if os.name != "nt":
        return
    import subprocess

    user = os.environ.get("USERNAME", "")
    if not user:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F"],
            capture_output=True,
            timeout=5,
            creationflags=0x08000000,
        )
    except Exception:
        pass
