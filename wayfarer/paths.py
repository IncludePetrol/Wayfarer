"""Filesystem locations used by Wayfarer.

Everything the tool reads from the game is discovered here, so a commander with a
non-standard install only has to override a single setting.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "Wayfarer"


def _home() -> Path:
    return Path(os.path.expanduser("~"))


def default_journal_dir() -> Path:
    """Directory holding Journal.*.log, Status.json, NavRoute.json.

    Frontier writes these under the Windows "Saved Games" known folder. That folder
    can be relocated by the user, so ask the shell for it before falling back to the
    conventional path.
    """
    saved_games = _saved_games_dir()
    return saved_games / "Frontier Developments" / "Elite Dangerous"


def _saved_games_dir() -> Path:
    fallback = _home() / "Saved Games"
    if os.name != "nt":
        return fallback
    try:
        import ctypes
        import ctypes.wintypes as wt
        import uuid

        # FOLDERID_SavedGames
        folder_id = uuid.UUID("4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4")

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wt.DWORD),
                ("Data2", wt.WORD),
                ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        guid = GUID()
        guid.Data1, guid.Data2, guid.Data3 = (
            folder_id.fields[0],
            folder_id.fields[1],
            folder_id.fields[2],
        )
        rest = folder_id.bytes[8:]
        for i in range(8):
            guid.Data4[i] = rest[i]

        out = ctypes.c_wchar_p()
        res = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(guid), 0, None, ctypes.byref(out)
        )
        if res == 0 and out.value:
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            return path
    except Exception:
        pass
    return fallback


def game_options_dir() -> Path:
    """%LOCALAPPDATA%\\Frontier Developments\\Elite Dangerous\\Options."""
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else _home() / "AppData" / "Local"
    return base / "Frontier Developments" / "Elite Dangerous" / "Options"


def graphics_override_file() -> Path:
    """The XML holding the commander's custom HUD colour matrix, if they made one."""
    return game_options_dir() / "Graphics" / "GraphicsConfigurationOverride.xml"


def bindings_dir() -> Path:
    return game_options_dir() / "Bindings"


def app_data_dir() -> Path:
    """Where Wayfarer keeps its own settings and the saved route."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else _home() / ".config"
    path = base / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_file() -> Path:
    return app_data_dir() / "settings.json"


def route_file() -> Path:
    return app_data_dir() / "route.json"


def log_file() -> Path:
    return app_data_dir() / "wayfarer.log"
