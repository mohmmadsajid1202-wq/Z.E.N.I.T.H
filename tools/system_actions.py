import ctypes
import os
import shutil
import subprocess
import webbrowser
from typing import Dict
from urllib.parse import urlparse

import pyperclip

# Explicit allowlist of safe Windows applications
APP_ALIASES: Dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "files": ["explorer.exe"],
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "paint": ["mspaint.exe"],
    "chrome": [
        "chrome.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ],
    "edge": [
        "msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ],
    "vscode": ["code.cmd", "code"],
    "code": ["code.cmd", "code"],
    "browser": ["msedge.exe", "chrome.exe"],
}


def launch_application(app_name: str) -> str:
    key = (app_name or "").strip().lower()
    candidates = APP_ALIASES.get(key)
    if not candidates:
        supported = ", ".join(sorted(APP_ALIASES.keys()))
        return f"Application '{app_name}' is not in the safe launcher allowlist. Supported: {supported}."

    for candidate in candidates:
        resolved = shutil.which(candidate) or (candidate if os.path.exists(candidate) else None)
        if resolved:
            try:
                subprocess.Popen([resolved], close_fds=True)
                return f"Launched {key} ({resolved})."
            except OSError as exc:
                return f"Failed to launch {key}: {exc}."

    return f"Could not find executable for '{key}' on this machine."


def open_web_url(url: str) -> str:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return "Refused to open URL: only valid http:// or https:// URLs are allowed."
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "Refused to open URL: only valid http:// or https:// URLs are allowed."
    webbrowser.open(parsed.geturl())
    return f"Opened {parsed.geturl()} in default browser."


def read_clipboard() -> str:
    try:
        content = pyperclip.paste()
        return content if content else "(Clipboard is empty)"
    except Exception as exc:
        return f"Could not read clipboard: {exc}"


def write_clipboard(text: str) -> str:
    try:
        pyperclip.copy(text)
        return f"Copied {len(text)} character(s) to clipboard."
    except Exception as exc:
        return f"Could not write clipboard: {exc}"


def get_active_window_info() -> Dict[str, object]:
    """Safely inspect the foreground window and top background windows via PyGetWindow."""
    info: Dict[str, object] = {"active_window": "", "recent_windows": []}
    try:
        import pygetwindow as gw

        active = gw.getActiveWindow()
        if active and active.title:
            info["active_window"] = active.title.strip()

        seen = set()
        recent = []
        for title in gw.getAllTitles():
            clean = (title or "").strip()
            if not clean or clean in seen:
                continue
            if clean.startswith("Z.E.N.I.T.H"):
                continue
            seen.add(clean)
            recent.append(clean)
            if len(recent) >= 4:
                break
        info["recent_windows"] = recent
    except Exception:
        pass
    return info


def get_desktop_context(max_clipboard_chars: int = 3500) -> Dict[str, object]:
    """Gather active/recent window titles and current clipboard text safely."""
    win_info = get_active_window_info()
    clip_text = ""
    try:
        raw = pyperclip.paste() or ""
        clip_text = raw.strip()[:max_clipboard_chars]
    except Exception:
        clip_text = ""

    content_kind = "empty"
    if clip_text:
        lowered = clip_text.lower()
        if "traceback (most recent call last)" in lowered or "error:" in lowered or "exception" in lowered:
            content_kind = "error_or_traceback"
        elif any(tok in clip_text for tok in ("def ", "class ", "import ", "function ", "{", "};", "</")):
            content_kind = "code"
        elif clip_text.startswith(("http://", "https://")):
            content_kind = "url"
        else:
            content_kind = "text"

    return {
        "active_window": win_info.get("active_window", ""),
        "recent_windows": win_info.get("recent_windows", []),
        "clipboard_text": clip_text,
        "clipboard_kind": content_kind,
        "clipboard_chars": len(clip_text),
    }


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_system_status() -> Dict[str, object]:
    disk = shutil.disk_usage(os.getcwd())
    info: Dict[str, object] = {
        "cpu_cores": os.cpu_count() or 1,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "cwd": os.getcwd(),
    }

    if os.name == "nt":
        try:
            mem = _MemoryStatusEx()
            mem.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                info["ram_used_percent"] = mem.dwMemoryLoad
                info["ram_total_gb"] = round(mem.ullTotalPhys / (1024 ** 3), 2)
                info["ram_avail_gb"] = round(mem.ullAvailPhys / (1024 ** 3), 2)
        except Exception:
            pass

    return info
