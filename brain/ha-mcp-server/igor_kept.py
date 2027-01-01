"""What brAIn changed on Igor, so that "undo that" can take it back, and sounds out of notes.

Each change is one row: when, by which channel, what it was in a sentence, and its
steps with what was there before. Igor keeps earlier versions of its panels itself; of a
setting, a name, a face or a theme nobody else knows what it was. A folder that cannot be
written costs the undo, never the change.
"""
import array
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import struct
import sys
import tempfile
import time

KEPT = os.environ.get("BRAIN_IGOR_CHANGES", "/config/.brain/igor_changes.json")
MOST = 30                       # changes that can be taken back
MOST_BYTES = 2 * 1024 * 1024


@contextlib.contextmanager
def _locked():
    fd = os.open(KEPT + ".lock", os.O_RDWR | os.O_CREAT, 0o664)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _read():
    try:
        with open(KEPT, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("steps")] \
        if isinstance(rows, list) else []


def _write(rows):
    rows = rows[-MOST:]
    text = json.dumps(rows)
    while len(text) > MOST_BYTES and len(rows) > 1:
        rows = rows[1:]
        text = json.dumps(rows)
    fd, new = tempfile.mkstemp(dir=os.path.dirname(KEPT), prefix=".igor_changes.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(new, 0o644)
        os.replace(new, KEPT)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(new)
        raise


def keep(channel, did, steps):
    """Writes a change down. Whether that worked, which is whether it can be undone."""
    if not steps:
        return False
    try:
        with _locked():
            _write([*_read(), {"id": f"{time.time():.6f}", "channel": channel, "did": did,
                               "steps": steps}])
        return True
    except OSError:
        return False


def changes():
    """The changes that can still be taken back, the newest first."""
    return _read()[::-1]


def drop(ident):
    """Forgets a change that was taken back."""
    with contextlib.suppress(OSError), _locked():
        _write([r for r in _read() if r.get("id") != ident])


def mark(*what):
    """A short word for what something is now, to see later whether it still is."""
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------ sounds out of notes
# The same notes and voices as Igor's own skills/customize-igor/scripts/tones.py.

RATE = 48000
LONGEST_S = 10
VOICES = {  # the parts of a tone: times its pitch, how loud, how fast it fades; and how long it takes to begin
    "bell": ([(1, 1, 3), (2.01, .5, 5), (3.02, .25, 8), (4.2, .12, 12)], .003),
    "soft": ([(1, 1, 2.2), (2, .18, 4)], .04),
    "wood": ([(1, 1, 16), (3.9, .35, 40), (9.2, .1, 70)], .001),
    "glass": ([(1, 1, 4), (2.76, .35, 7), (5.4, .2, 12), (8.9, .08, 20)], .002),
    "buzz": ([(1, 1, 3), (3, .33, 3), (5, .2, 3), (7, .14, 3)], .005),
}


def _note(one):
    words = one.split()
    named = re.fullmatch(r"([A-Ga-g])([#b]?)(\d)", words[0]) if len(words) in (3, 4) else None
    try:
        start, long, *loud = [float(w) for w in words[1:]]
    except ValueError:
        named = None
    if not named or start < 0 or long <= 0:
        raise ValueError(f"'{one.strip()}' is not a note: write its name, when it begins and how "
                         "long it sounds, such as E6 0 0.5")
    n = ("C D EF G A B".index(named[1].upper()) + {"#": 1, "b": -1, "": 0}[named[2]]
         + 12 * (int(named[3]) + 1))
    return 440 * 2 ** ((n - 69) / 12), start, long, (loud or [1.0])[0]


def sound(notes, voice="bell", length=0.0):
    """A WAV of these notes, as Igor's devices take one. A ValueError says what is wrong."""
    if voice not in VOICES:
        raise ValueError("voice is one of " + ", ".join(VOICES))
    parts, begins = VOICES[voice]
    played = [_note(one) for one in str(notes).split(",") if one.strip()]
    if not played:
        raise ValueError("there are no notes in it")
    seconds = max([float(length or 0), *(start + long for _hz, start, long, _l in played)])
    if seconds > LONGEST_S or len(played) > 40:
        raise ValueError(f"a sound is up to {LONGEST_S} seconds and 40 notes long")
    count = max(int(seconds * RATE), RATE // 50)
    out = [0.0] * count
    for hz, start, long, loud in played:
        at = int(start * RATE)
        for times, amp, fade in parts:
            if hz * times > RATE * .45:
                continue
            turn = 2 * math.pi * hz * times / RATE
            for i in range(min(int(long * RATE), count - at)):
                t = i / RATE
                out[at + i] += (loud * amp * math.exp(-fade * t)
                                * min(1, t / begins, (long - t) / .02) * math.sin(turn * i))
    top = max(map(abs, out)) or 1
    samples = array.array("h", (int(v / top * .5 * 32767) for v in out))
    if sys.byteorder == "big":
        samples.byteswap()
    data = samples.tobytes()
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
            + b"data" + struct.pack("<I", len(data)) + data)
