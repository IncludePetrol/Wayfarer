"""Translate Elite Dangerous key names into Windows virtual-key codes.

The binds file spells keys as ``Key_F6``, ``Key_LeftShift``, ``Key_Numpad_4`` and so
on. Only the irregular names need a table; letters, digits and function keys follow
rules.
"""

from __future__ import annotations

# Keys whose ED name does not map onto a virtual-key code mechanically.
_NAMED: dict[str, int] = {
    "escape": 0x1B,
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "backspace": 0x08,
    "capslock": 0x14,
    "leftshift": 0xA0,
    "rightshift": 0xA1,
    "leftcontrol": 0xA2,
    "rightcontrol": 0xA3,
    "leftalt": 0xA4,
    "rightalt": 0xA5,
    "leftwin": 0x5B,
    "rightwin": 0x5C,
    "uparrow": 0x26,
    "downarrow": 0x28,
    "leftarrow": 0x25,
    "rightarrow": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "insert": 0x2D,
    "delete": 0x2E,
    "pause": 0x13,
    "printscreen": 0x2C,
    "scrolllock": 0x91,
    "numlock": 0x90,
    "grave": 0xC0,
    "minus": 0xBD,
    "equals": 0xBB,
    "leftbracket": 0xDB,
    "rightbracket": 0xDD,
    "semicolon": 0xBA,
    "apostrophe": 0xDE,
    "hash": 0xBF,
    "backslash": 0xDC,
    "comma": 0xBC,
    "period": 0xBE,
    "slash": 0xBF,
    "numpadenter": 0x0D,
    "numpadadd": 0x6B,
    "numpadsubtract": 0x6D,
    "numpadmultiply": 0x6A,
    "numpaddivide": 0x6F,
    "numpaddecimal": 0x6E,
}

# Keys the OS treats as "extended"; they need the extended flag in the scancode.
EXTENDED = {
    0x25, 0x26, 0x27, 0x28,   # arrows
    0x21, 0x22, 0x23, 0x24,   # page up/down, end, home
    0x2D, 0x2E,               # insert, delete
    0xA3, 0xA5,               # right control, right alt
    0x6F,                     # numpad divide
    0x5B, 0x5C,               # windows keys
}


def to_virtual_key(ed_key_name: str) -> int | None:
    """Virtual-key code for an ED key name, or None if it is not a keyboard key."""
    if not ed_key_name:
        return None

    name = ed_key_name.strip()
    if name.lower().startswith("key_"):
        name = name[4:]
    key = name.replace("_", "").lower()
    if not key:
        return None

    if len(key) == 1:
        if key.isalpha():
            return ord(key.upper())
        if key.isdigit():
            return 0x30 + int(key)

    # Numpad digits.
    if key.startswith("numpad") and key[6:].isdigit():
        digit = int(key[6:])
        if 0 <= digit <= 9:
            return 0x60 + digit

    # Function keys F1-F24.
    if key.startswith("f") and key[1:].isdigit():
        index = int(key[1:])
        if 1 <= index <= 24:
            return 0x6F + index

    return _NAMED.get(key)


def is_keyboard_key(ed_key_name: str) -> bool:
    return to_virtual_key(ed_key_name) is not None


def describe(ed_key_name: str) -> str:
    """Readable label for a key name, for showing in the settings window."""
    if not ed_key_name:
        return "unbound"
    name = ed_key_name
    if name.lower().startswith("key_"):
        name = name[4:]
    return name.replace("_", " ")
