"""Host keyboard -> PS/2 scancode (set 2) translation.

Oberon decodes raw PS/2 scancodes with a US-layout table (Input.Mod).
Instead of mapping physical keys (which would force a US layout on the
user), we map *characters* back to the scancode that produces them in
Oberon, adding a fake Shift press when needed. So whatever the host
keyboard layout is (AZERTY, QWERTZ...), the typed character arrives.
"""

# Oberon's keyboard table from Input.Mod: 128 unshifted + 128 shifted entries.
_KTAB_HEX = """
00 00 00 00 00 1A 00 00  00 00 00 00 00 09 60 00
00 00 00 00 00 71 31 00  00 00 7A 73 61 77 32 00
00 63 78 64 65 34 33 00  00 20 76 66 74 72 35 00
00 6E 62 68 67 79 36 00  00 00 6D 6A 75 37 38 00
00 2C 6B 69 6F 30 39 00  00 2E 2F 6C 3B 70 2D 00
00 00 27 00 5B 3D 00 00  00 00 0D 5D 00 5C 00 00
00 00 00 00 00 00 08 00  00 00 00 00 00 00 00 00
00 7F 00 00 00 00 1B 00  00 00 00 00 00 00 00 00
00 00 00 00 00 00 00 00  00 00 00 00 00 09 7E 00
00 00 00 00 00 51 21 00  00 00 5A 53 41 57 40 00
00 43 58 44 45 24 23 00  00 20 56 46 54 52 25 00
00 4E 42 48 47 59 5E 00  00 00 4D 4A 55 26 2A 00
00 3C 4B 49 4F 29 28 00  00 3E 3F 4C 3A 50 5F 00
00 00 22 00 7B 2B 00 00  00 00 0D 7D 00 7C 00 00
00 00 00 00 00 00 08 00  00 00 00 00 00 00 00 00
00 7F 00 00 00 00 1B 00  00 00 00 00 00 00 00 00
"""
_KTAB = [int(x, 16) for x in _KTAB_HEX.split()]

SHIFT = 0x12
CTRL = 0x14

# character code -> (scancode, needs_shift)
CHAR_TO_KEY = {}
for _i, _ch in enumerate(_KTAB):
    if _ch and _ch not in CHAR_TO_KEY:
        CHAR_TO_KEY[_ch] = (_i & 0x7F, _i >= 0x80)

# Named keys (KeyboardEvent.key values in the browser, Tk keysyms on desktop)
NAMED_KEYS = {
    "Enter": 0x0D, "Return": 0x0D, "KP_Enter": 0x0D,
    "Backspace": 0x08, "BackSpace": 0x08,
    "Tab": 0x09,
    "Escape": 0x1B,
    "Delete": 0x7F,
    "F1": 0x1A,   # Oberon: F1 sets the global marker (star)
}


def press(code):
    return [code, 0xF0, code]


def char_scancodes(ch, ctrl=False):
    """Scancode sequence for one character (an int code), or None."""
    key = CHAR_TO_KEY.get(ch)
    if key is None:
        return None
    code, shift = key
    seq = []
    if ctrl:
        seq += [CTRL]
    if shift and not ctrl:
        seq += [SHIFT]
    seq += press(code)
    if shift and not ctrl:
        seq += [0xF0, SHIFT]
    if ctrl:
        seq += [0xF0, CTRL]
    return seq


def key_scancodes(key, ctrl=False):
    """Translate a browser KeyboardEvent.key (or Tk keysym) to scancodes."""
    if key in NAMED_KEYS:
        return char_scancodes(NAMED_KEYS[key], ctrl)
    if len(key) == 1:
        return char_scancodes(ord(key), ctrl)
    return None


def text_to_scancodes(text):
    """List of scancode sequences, one per character of text."""
    out = []
    for ch in text:
        c = 0x0D if ch == "\n" else ord(ch)
        seq = char_scancodes(c)
        if seq:
            out.append(seq)
    return out
