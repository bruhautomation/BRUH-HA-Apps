"""Find where the pages turn in a video of a picture book.

A read-aloud video (a "living picture book") shows one spread at a time and
turns the page between them. The reader plays one spread, stops, and waits
for a tap, so it needs the moment each turn BEGINS.

How a turn is told from everything else that moves:

* While a spread is read, the picture changes a little all the time (a slow
  camera push, snow, a tail) and sometimes a lot for a moment (a burst of
  glitter, a word popping in). Afterwards it is still the same painting.
* A page turn ends on a different painting. So the measure is not how much a
  frame differs from the one before, but how much the picture a second
  AFTER a moment differs from the picture a second BEFORE it.

`find_breaks` takes small grey frames at a fixed rate, computes that
before/after difference for every moment, keeps its peaks, and splits the
peaks into "turns" and "not turns" at the widest gap between their heights
(Otsu's threshold). Turns are not all the same height: one from a bright page
to a dark one stands far above one between two pages that look alike, and in
a video of still pictures there may be nothing else for the split to find. So
a peak under the split is a turn as well when it changes as much of the
picture as the turns above it do. Each kept peak is then walked back to where
the motion of the turn starts, which is where the reader stops.

Pure numpy over an array of frames: `sample_frames` is the only part that
runs ffmpeg, so the rest can be driven with frames made in a test.
"""
from __future__ import annotations

import asyncio

import numpy as np

FPS = 5
WIDTH, HEIGHT = 96, 54
# Half the before/after window, in seconds. A turn lasts under a second, so
# a second either side of its middle is the settled page before and after.
REACH_S = 1.0
# A spread is four lines of verse: never this short. A shorter piece (the
# opening ident, a title card, the closing hold) joins its neighbour.
MIN_PAGE_S = 8.0
# Peaks closer than this are one turn.
PEAK_GAP_S = 2.5
# Below this the "after" picture is the same painting, whatever Otsu says.
FLOOR = 0.035
# A turn replaces the whole picture; something that walks on, or a word that
# pops in and stays, replaces a part of it. A weak peak is a turn if the area
# it changes is at least this much of what the plain turns change.
TURN_AREA = 0.55
SENSITIVITY = {"low": 1.35, "normal": 1.0, "high": 0.7}


async def sample_frames(path: str, duration: float) -> np.ndarray:
    """Grey frames, FPS a second, as an array of shape (n, HEIGHT, WIDTH)."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
        "-i", path, "-an", "-sn",
        "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
        "-f", "rawvideo", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    size = WIDTH * HEIGHT
    # A cap, so a mislabelled ten-hour file cannot fill memory: 90 minutes.
    limit = size * FPS * 60 * 90
    chunks, got = [], 0
    while True:
        chunk = await proc.stdout.read(size * 64)
        if not chunk:
            break
        got += len(chunk)
        if got > limit:
            proc.kill()
            break
        chunks.append(chunk)
    await proc.wait()
    raw = b"".join(chunks)
    count = len(raw) // size
    if not count:
        return np.zeros((0, HEIGHT, WIDTH), dtype=np.uint8)
    return np.frombuffer(raw[:count * size], dtype=np.uint8).reshape(count, HEIGHT, WIDTH)


def _apart(frames: np.ndarray, gap: int) -> np.ndarray:
    """How different each frame is from the one `gap` later, 0 to 1. A piece at
    a time: all of a film's differences at once took a gigabyte."""
    out = np.zeros(len(frames) - gap)
    for at in range(0, len(out), 512):
        early = frames[at:min(at + 512, len(out))].astype(np.int16)
        late = frames[at + gap:at + gap + len(early)]
        out[at:at + len(early)] = np.abs(late - early).mean(axis=1) / 255.0
    return out


def _otsu(values: np.ndarray) -> float:
    """The threshold that best splits `values` into a low and a high group."""
    ordered = np.sort(values)
    best, best_score = float(ordered[-1]) + 1.0, -1.0
    for cut in range(1, len(ordered)):
        low, high = ordered[:cut], ordered[cut:]
        score = len(low) * len(high) * (high.mean() - low.mean()) ** 2
        if score > best_score:
            best_score, best = score, (ordered[cut - 1] + ordered[cut]) / 2.0
    return float(best)


def find_breaks(frames: np.ndarray, fps: float = FPS, sensitivity: str = "normal") -> list[float]:
    """Seconds at which a page turn begins, in order."""
    count = len(frames)
    reach = max(1, int(round(REACH_S * fps)))
    if count < reach * 4:
        return []
    pictures = frames.reshape(count, -1)
    step = np.zeros(count)
    step[1:] = _apart(pictures, 1)
    across = np.zeros(count)
    across[reach:count - reach] = _apart(pictures, 2 * reach)

    gap = max(1, int(round(PEAK_GAP_S * fps)))
    peaks = []
    for i in range(reach, count - reach):
        lo, hi = max(0, i - gap), min(count, i + gap + 1)
        if across[i] > 0 and across[i] == across[lo:hi].max() and (
                not peaks or i - peaks[-1] >= gap):
            peaks.append(i)
    if not peaks:
        return []
    heights = across[peaks]
    factor = SENSITIVITY.get(sensitivity, 1.0)
    if len(peaks) >= 3 and heights.max() > 2.5 * max(float(np.median(across)), 1e-4):
        threshold = _otsu(heights)
        # One painting all the way through has no "high" group: Otsu still
        # cuts somewhere, so the cut must clear the floor too.
        threshold = max(threshold, FLOOR) * factor
    else:
        threshold = max(FLOOR * 2, 6 * float(np.median(across))) * factor

    def change(one: int, other: int) -> np.ndarray:
        return np.abs(pictures[one].astype(np.int16) - pictures[other])

    def area(peak: int) -> float:
        """How much of the picture is different a second either side."""
        return float((change(peak + reach, peak - reach) > 6).mean())

    plain = [area(peak) for peak in peaks if across[peak] >= threshold]
    weakest = max(FLOOR, 6 * float(np.median(across))) * factor
    calm = float(np.median(step))
    breaks = []
    for peak in peaks:
        if across[peak] < threshold and (
                not plain or across[peak] < weakest
                or area(peak) < TURN_AREA * float(np.median(plain))):
            continue
        # Something big that comes and goes (a burst, a word filling the page)
        # also differs a second either side of its edge. Two seconds either
        # side it is the same painting again; after a turn it is not.
        far_lo, far_hi = max(0, peak - 2 * reach), min(count - 1, peak + 2 * reach)
        settled = float(change(far_hi, far_lo).mean()) / 255.0
        if settled < 0.6 * across[peak]:
            continue
        # The before/after difference peaks mid-turn. The turn is one unbroken
        # run of motion around that moment: find its strongest frame, then
        # walk back to where the run begins. (Looking for the first motion
        # near the peak instead would stop at a gag that ends just before.)
        lo, hi = max(1, peak - reach), min(count, peak + reach + 1)
        strongest = lo + int(np.argmax(step[lo:hi]))
        rise = max(calm * 3.0, float(step[strongest]) * 0.3)
        start = strongest
        while start > 1 and step[start - 1] >= rise and strongest - start < 2 * reach:
            start -= 1
        breaks.append(max(0.0, (start - 1) / fps))
    return breaks


def pages_from_breaks(breaks: list[float], duration: float,
                      min_page: float = MIN_PAGE_S) -> list[dict]:
    """Turn break times into pages, joining pieces too short to be a spread."""
    cuts = sorted({round(float(b), 2) for b in breaks if 0.5 < float(b) < duration - 0.5})
    kept: list[float] = []
    previous = 0.0
    for cut in cuts:
        # A piece too short to be a spread (the opening ident, a title card)
        # joins the page after it: its cut is dropped.
        if cut - previous >= min_page:
            kept.append(cut)
            previous = cut
    if kept and duration - kept[-1] < min_page:
        kept.pop()
    edges = [0.0] + kept + [round(float(duration), 2)]
    return [{"start": edges[i], "end": edges[i + 1]} for i in range(len(edges) - 1)]


def clean_pages(pages, duration: float) -> list[dict]:
    """Pages a person or a sidecar gave: ordered, inside the video, touching."""
    starts = set()
    for page in pages or []:
        try:
            start = float(page["start"] if isinstance(page, dict) else page)
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= start < duration - 0.2:
            starts.add(round(start, 2))
    starts.add(0.0)
    ordered = sorted(starts)
    edges = ordered + [round(float(duration), 2)]
    return [{"start": edges[i], "end": edges[i + 1]} for i in range(len(edges) - 1)]
