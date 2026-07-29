"""Put the next system name on the clipboard.

Uses the Win32 clipboard directly rather than Qt's, for two reasons: it works from the
watcher thread without marshalling to the GUI thread, and the text survives Wayfarer
being closed mid-trip.
"""

from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

try:
    import ctypes
    import ctypes.wintypes as wt

    _WINDOWS = True
except ImportError:  # pragma: no cover - non-Windows development
    _WINDOWS = False

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

_OPEN_RETRIES = 6
_RETRY_DELAY = 0.02

_prototypes_ready = False


def _declare_prototypes() -> None:
    """Give ctypes the real signatures.

    Without these, ctypes assumes a C ``int`` for every handle, and a 64-bit HGLOBAL
    then raises OverflowError on the way into GlobalUnlock or SetClipboardData.
    """
    global _prototypes_ready
    if _prototypes_ready:
        return

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wt.HWND]
    user32.OpenClipboard.restype = wt.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wt.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wt.BOOL
    user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    user32.SetClipboardData.restype = wt.HANDLE

    kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wt.HGLOBAL
    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalUnlock.restype = wt.BOOL
    kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
    kernel32.GlobalFree.restype = wt.HGLOBAL

    _prototypes_ready = True


def copy(text: str) -> bool:
    """Copy ``text``. Returns False if the clipboard could not be written."""
    if not text:
        return False
    if _WINDOWS and _copy_win32(text):
        return True
    return _copy_qt(text)


def _copy_win32(text: str) -> bool:
    _declare_prototypes()
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    # Another process can hold the clipboard open for a moment; a few retries turn a
    # spurious failure into a success.
    for _ in range(_OPEN_RETRIES):
        if user32.OpenClipboard(None):
            break
        time.sleep(_RETRY_DELAY)
    else:
        log.debug("clipboard was locked by another process")
        return False

    try:
        user32.EmptyClipboard()
        buffer = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buffer)

        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False

        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(pointer, ctypes.byref(buffer), size)
        finally:
            kernel32.GlobalUnlock(handle)

        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            return False
        # Ownership passed to the clipboard; the handle must not be freed here.
        return True
    except Exception:
        log.warning("win32 clipboard write failed", exc_info=True)
        return False
    finally:
        user32.CloseClipboard()


def _copy_qt(text: str) -> bool:
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return False
        app.clipboard().setText(text)
        return True
    except Exception:
        log.debug("Qt clipboard write failed", exc_info=True)
        return False
