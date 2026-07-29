"""Synthesise keystrokes and mouse input for Elite Dangerous on Windows.

Elite reads the keyboard through DirectInput, which looks at hardware scan codes and
ignores the virtual-key field, so every event here is sent with KEYEVENTF_SCANCODE and
a scan code derived from the virtual key. Anything else gets silently dropped by the
game.

The galaxy map also needs the mouse: plotting a route is a click-and-hold on the system
the map has flown to, which sits in the middle of the screen. Those events go through
the same SendInput call, in absolute coordinates normalised over the primary monitor.
"""

from __future__ import annotations

import logging
import time

from . import keycodes

log = logging.getLogger(__name__)

try:
    import ctypes
    import ctypes.wintypes as wt

    _WINDOWS = True
except ImportError:  # pragma: no cover - non-Windows development
    _WINDOWS = False

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MAPVK_VK_TO_VSC = 0

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
ABSOLUTE_MAX = 65535   # the coordinate space SendInput expects, per axis

# Down/up flag pairs, keyed by the names the sequence file may use.
MOUSE_BUTTONS: dict[str, tuple[int, int]] = {
    "left": (0x0002, 0x0004),
    "right": (0x0008, 0x0010),
    "middle": (0x0020, 0x0040),
}

DEFAULT_HOLD = 0.045   # long enough for the game's input sampling to notice


if _WINDOWS:

    class _KeyBdInput(ctypes.Structure):
        _fields_ = [
            ("wVk", wt.WORD),
            ("wScan", wt.WORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _HardwareInput(ctypes.Structure):
        _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]

    class _MouseInput(ctypes.Structure):
        _fields_ = [
            ("dx", wt.LONG),
            ("dy", wt.LONG),
            ("mouseData", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _InputUnion(ctypes.Union):
        _fields_ = [("ki", _KeyBdInput), ("mi", _MouseInput), ("hi", _HardwareInput)]

    class _Input(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("union", _InputUnion)]


_prototypes_ready = False


def _declare_prototypes() -> None:
    """Declare the real signatures.

    ctypes defaults every return value to a C ``int``, which silently truncates the
    64-bit HWND that GetForegroundWindow hands back. Declaring the prototypes keeps
    handles intact.
    """
    global _prototypes_ready
    if _prototypes_ready:
        return

    user32 = ctypes.windll.user32
    user32.MapVirtualKeyW.argtypes = [wt.UINT, wt.UINT]
    user32.MapVirtualKeyW.restype = wt.UINT
    user32.SendInput.argtypes = [wt.UINT, ctypes.c_void_p, ctypes.c_int]
    user32.SendInput.restype = wt.UINT
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wt.HWND
    user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int

    _prototypes_ready = True


def available() -> bool:
    return _WINDOWS


def _scan_code(virtual_key: int) -> int:
    _declare_prototypes()
    return ctypes.windll.user32.MapVirtualKeyW(virtual_key, MAPVK_VK_TO_VSC)


def _send(virtual_key: int, key_up: bool) -> bool:
    scan = _scan_code(virtual_key)
    if not scan:
        log.debug("no scan code for virtual key 0x%02X", virtual_key)
        return False

    flags = KEYEVENTF_SCANCODE
    if virtual_key in keycodes.EXTENDED:
        flags |= KEYEVENTF_EXTENDEDKEY
    if key_up:
        flags |= KEYEVENTF_KEYUP

    event = _Input(
        type=INPUT_KEYBOARD,
        union=_InputUnion(
            ki=_KeyBdInput(
                wVk=0, wScan=scan, dwFlags=flags, time=0,
                dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0)),
            )
        ),
    )
    sent = ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))
    return sent == 1


def tap(ed_key_name: str, *, hold: float = DEFAULT_HOLD,
        modifiers: tuple[str, ...] = ()) -> bool:
    """Press and release a key named the way the binds file names it."""
    if not _WINDOWS:
        log.info("keystroke synthesis is only implemented on Windows")
        return False

    virtual_key = keycodes.to_virtual_key(ed_key_name)
    if virtual_key is None:
        log.info("%r is not a keyboard key", ed_key_name)
        return False

    modifier_keys = [keycodes.to_virtual_key(m) for m in modifiers]
    modifier_keys = [m for m in modifier_keys if m is not None]

    for modifier in modifier_keys:
        _send(modifier, key_up=False)
    try:
        if not _send(virtual_key, key_up=False):
            return False
        time.sleep(hold)
        _send(virtual_key, key_up=True)
    finally:
        for modifier in reversed(modifier_keys):
            _send(modifier, key_up=True)
    return True


def paste(hold: float = DEFAULT_HOLD) -> bool:
    """Ctrl+V, for dropping a system name into the galaxy map search box."""
    return tap("Key_V", hold=hold, modifiers=("Key_LeftControl",))


# --------------------------------------------------------------------------- #
# Mouse
# --------------------------------------------------------------------------- #

def _send_mouse(flags: int, dx: int = 0, dy: int = 0) -> bool:
    _declare_prototypes()
    event = _Input(
        type=INPUT_MOUSE,
        union=_InputUnion(
            mi=_MouseInput(
                dx=dx, dy=dy, mouseData=0, dwFlags=flags, time=0,
                dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0)),
            )
        ),
    )
    sent = ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_Input))
    return sent == 1


def move_mouse(x: float = 0.5, y: float = 0.5, *, virtual: bool = False) -> bool:
    """Move the pointer to a fraction of the screen; 0.5, 0.5 is the centre.

    Absolute coordinates rather than SetCursorPos: the game sees a real movement
    event, which is what makes its interface notice the pointer.

    ``virtual`` measures the fraction across every monitor together rather than across
    the primary one. Steps that aim for the middle of the game window want the primary
    screen, which is where the game is; a position picked off the desktop by hand has
    to be able to land on a second monitor, so it wants the virtual one.
    """
    if not _WINDOWS:
        log.info("mouse synthesis is only implemented on Windows")
        return False

    def clamp(value: float) -> int:
        return int(round(max(0.0, min(1.0, value)) * ABSOLUTE_MAX))

    flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE
    if virtual:
        flags |= MOUSEEVENTF_VIRTUALDESK
    return _send_mouse(flags, clamp(x), clamp(y))


def mouse_button(button: str = "left", *, press: bool) -> bool:
    """Push a mouse button down or let it back up, without moving the pointer."""
    if not _WINDOWS:
        log.info("mouse synthesis is only implemented on Windows")
        return False

    flags = MOUSE_BUTTONS.get(str(button).strip().lower())
    if flags is None:
        log.info("%r is not a mouse button this tool can press", button)
        return False
    return _send_mouse(flags[0] if press else flags[1])


# --------------------------------------------------------------------------- #
# Foreground window checks
# --------------------------------------------------------------------------- #

GAME_WINDOW_TITLES = ("elite - dangerous", "elite dangerous")


def foreground_window_title() -> str:
    if not _WINDOWS:
        return ""
    try:
        _declare_prototypes()
        user32 = ctypes.windll.user32
        handle = user32.GetForegroundWindow()
        if not handle:
            return ""
        length = user32.GetWindowTextLengthW(handle)
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        return buffer.value or ""
    except Exception:
        log.debug("could not read the foreground window title", exc_info=True)
        return ""


def game_has_focus() -> bool:
    """True when Elite Dangerous is the window that would receive keystrokes."""
    title = foreground_window_title().casefold()
    return any(candidate in title for candidate in GAME_WINDOW_TITLES)
