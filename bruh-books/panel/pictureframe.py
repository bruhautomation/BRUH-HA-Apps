"""Find the painting inside a video whose painting sits in a frame.

A storybook video often draws the open book itself: a decorated border and a
strip of page round the painting, sometimes with the table it lies on. On a
screen of another shape the player's own bars go round that border, and the
story ends up small in the middle of both. The reader fills the screen with
the painting instead, so it needs to know where the painting is.

* The border is the same on every page and the painting is not. So at each
  spot of the picture, how far it usually is from its own usual value tells
  the two apart (`_painting`).
* The camera moves: it pulls back for a page turn and pushes in again to
  read. The border is known, so each frame is matched against it at a range
  of sizes and small shifts, which gives where the camera is (`_track`).

The answer is a list of keys, [seconds, x, y, w, h], the painting's place as
fractions of the picture. Between two keys it moves in a straight line;
before the first and after the last (the closed cover, the credits) there is
no painting, and nothing is said about it. A video with no such border, or
one this cannot follow, answers [] and is shown whole, as it always was.

Pure numpy over an array of frames, like pagebreaks.py; `sample` is the only
part that runs ffmpeg.
"""
from __future__ import annotations

import asyncio

import numpy as np

FPS = 10
WIDTH, HEIGHT = 160, 90
# Longer than this is a film, not a storybook: 30 minutes.
MAX_FRAMES = FPS * 60 * 30
# A spot whose grey level is usually further than this from its own median
# is part of the painting; the border only shimmers.
MOVES = 10.0
# A night sky is nearly the same on every page, so most of it moves less than
# MOVES. It still moves more than the border: a row that is on average this
# far from its usual self, and twice as far as the border's rows, is painting.
STIRS = 1.0
# The rules above, numbered. A book whose painting was found by older ones is
# looked at again when the app starts (server._find_pictures).
RULES = 2
# A painting smaller than this is a detail, and one larger has no border
# worth cutting away. Fractions of the picture's area.
SMALLEST, LARGEST = 0.12, 0.90
# How close the border must match, as a correlation, to say where it is.
MATCHES = 0.60
# The camera's reach: the border drawn at 0.6 to 1.25 times its usual size.
SIZES = np.arange(0.60, 1.2501, 0.01)
# Two places closer than this (a fraction of the picture) are one place, so
# a still camera gives a perfectly still page.
STILL = 0.006
# Followed for less than this between two gaps as long is a chance match.
LOST_S = 3.0
# A stretch in which the painting is followed for less than this is a guess.
SHORTEST_S = 8.0


async def sample(path: str) -> np.ndarray:
    """Grey frames, FPS a second, as an array of shape (n, HEIGHT, WIDTH)."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
        "-i", path, "-an", "-sn",
        "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
        "-frames:v", str(MAX_FRAMES), "-f", "rawvideo", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    raw, _ = await proc.communicate()
    size = WIDTH * HEIGHT
    count = len(raw) // size
    return np.frombuffer(raw[:count * size], dtype=np.uint8).reshape(count, HEIGHT, WIDTH)


def _run_from_middle(busy: np.ndarray) -> tuple[int, int] | None:
    """The unbroken run of True around the middle, forgiving gaps of two."""
    middle = len(busy) // 2
    if not busy[max(0, middle - 3):middle + 4].any():
        return None

    def walk(step: int) -> int:
        edge, at, missed = middle, middle, 0
        while 0 <= at < len(busy) and missed <= 2:
            if busy[at]:
                edge, missed = at, 0
            else:
                missed += 1
            at += step
        return edge
    return walk(-1), walk(1) + 1


def _edges(loud: np.ndarray, moves: np.ndarray) -> tuple[int, int] | None:
    """The painting's first and last row (or column): the loud ones round the
    middle, and past them every one that still stirs more than the border."""
    if not _run_from_middle(loud):
        return None
    rows = np.flatnonzero(loud)
    outside = np.r_[moves[:rows[0]], moves[rows[-1] + 1:]]
    if not len(outside):
        return _run_from_middle(loud)
    return _run_from_middle(loud | (moves > max(STIRS, 2 * float(np.median(outside)))))


def _painting(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple] | None:
    """The usual picture, which spots of it are border, and the painting's
    box in it (x0, y0, x1, y1, in spots); None when there is no border."""
    # A few hundred frames say what is usual as well as thousands do.
    some = frames[::max(1, len(frames) // 300)].astype(np.float32)
    usual = np.median(some, axis=0)
    moves = np.median(np.abs(some - usual), axis=0)
    restless = moves > MOVES
    height, width = usual.shape
    middle = slice(width // 4, width - width // 4)
    down = _edges(restless[:, middle].mean(axis=1) > 0.4, moves[:, middle].mean(axis=1))
    if not down:
        return None
    rows = slice(*down)
    across = _edges(restless[rows].mean(axis=0) > 0.4, moves[rows].mean(axis=0))
    if not across:
        return None
    x0, x1, y0, y1 = *across, *down
    share = (x1 - x0) * (y1 - y0) / (width * height)
    if not SMALLEST <= share <= LARGEST:
        return None
    border = np.ones_like(restless)
    border[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2] = False
    if not border.any() or restless[border].mean() > 0.15:
        return None
    return usual, border & ~restless, (x0, y0, x1, y1)


class _Matcher:
    """How well a frame matches the border drawn at a size and a shift."""

    def __init__(self, usual: np.ndarray, border: np.ndarray):
        self.usual, self.border = usual, border
        self.height, self.width = usual.shape
        self.plans: dict[tuple, tuple | None] = {}

    def _plan(self, size: float, dx: int, dy: int):
        key = (round(size, 4), dx, dy)
        if key not in self.plans:
            if len(self.plans) >= 400:          # about 45 MB: a small machine
                self.plans.clear()
            ys, xs = np.mgrid[0:self.height, 0:self.width]
            cx, cy = (self.width - 1) / 2, (self.height - 1) / 2
            fx = (xs - cx - dx) / size + cx
            fy = (ys - cy - dy) / size + cy
            inside = (fx >= 0) & (fx < self.width - 1) & (fy >= 0) & (fy < self.height - 1)
            inside[inside] = self.border[np.rint(fy[inside]).astype(int), np.rint(fx[inside]).astype(int)]
            where = np.flatnonzero(inside).astype(np.int32)
            if len(where) < 300:
                self.plans[key] = None
            else:
                x, y = fx.ravel()[where], fy.ravel()[where]
                x0, y0 = x.astype(int), y.astype(int)
                a, b = x - x0, y - y0
                u = self.usual
                drawn = (u[y0, x0] * (1 - a) * (1 - b) + u[y0, x0 + 1] * a * (1 - b)
                         + u[y0 + 1, x0] * (1 - a) * b + u[y0 + 1, x0 + 1] * a * b)
                drawn = drawn - drawn.mean()
                norm = float(np.sqrt((drawn ** 2).sum()))
                self.plans[key] = (where, (drawn / norm).astype(np.float32)) if norm > 1 else None
        return self.plans[key]

    def score(self, flat: np.ndarray, size: float, dx: int, dy: int) -> float:
        plan = self._plan(size, dx, dy)
        if plan is None:
            return -1.0
        seen = flat[plan[0]]
        seen = seen - seen.mean()
        norm = float(np.sqrt((seen ** 2).sum()))
        return float(seen @ plan[1]) / norm if norm > 1 else -1.0


def _place(matcher: _Matcher, frame: np.ndarray, near: tuple | None) -> tuple[float, float, float, float]:
    """(score, size, dx, dy) of the border in one frame."""
    flat = frame.ravel().astype(np.float32)
    best = (-1.0, 1.0, 0, 0)
    if near:
        best = max((matcher.score(flat, near[0] + step * 0.01, near[1], near[2]), near[0] + step * 0.01,
                    near[1], near[2]) for step in range(-2, 3))
    if best[0] < 0.93:
        best = max(best, max((matcher.score(flat, float(size), 0, dy), float(size), 0, dy)
                             for size in SIZES for dy in (-4, 0, 4)))
    # Climb to the best size and shift from there.
    step = 0.01
    while step > 0.002:
        _, size, dx, dy = best
        around = [(size + ds, dx + ex, dy + ey) for ds, ex, ey in
                  ((step, 0, 0), (-step, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
                  if SIZES[0] <= size + ds <= SIZES[-1] and abs(dx + ex) <= 24 and abs(dy + ey) <= 16]
        better = max((matcher.score(flat, *spot), *spot) for spot in around)
        if better[0] > best[0] + 1e-4:
            best = better
        else:
            step /= 2
    return best


def _steady(track: np.ndarray) -> np.ndarray:
    """Hold the place still wherever the camera is still. `track` is (n, 4)."""
    out = track.copy()
    start = 0
    for index in range(1, len(track) + 1):
        if index < len(track) and np.abs(track[index] - np.median(track[start:index], axis=0)).max() <= STILL:
            continue
        if index - start >= 3:
            out[start:index] = np.median(track[start:index], axis=0)
        start = index
    # The same resting place, come back to on every page, is one place.
    rests: list[list] = []
    for row in out:
        for rest in rests:
            if np.abs(rest[0] - row).max() <= STILL:
                rest[1] += 1
                break
        else:
            rests.append([row.copy(), 1])
    rests = [rest for rest in rests if rest[1] >= FPS * 2]
    for index, row in enumerate(out):
        for rest, _ in rests:
            if np.abs(rest - row).max() <= STILL:
                out[index] = rest
                break
    return out


def _keys(times: np.ndarray, track: np.ndarray) -> list[int]:
    """The fewest samples that keep every other within STILL of the line."""
    keep, waiting = {0, len(track) - 1}, [(0, len(track) - 1)]
    while waiting:
        a, b = waiting.pop()
        if b - a < 2:
            continue
        part = ((times[a:b + 1] - times[a]) / (times[b] - times[a]))[:, None]
        off = np.abs(track[a] + (track[b] - track[a]) * part - track[a:b + 1]).max(axis=1)
        worst = int(off.argmax())
        if off[worst] > STILL / 2:
            keep.add(a + worst)
            waiting += [(a, a + worst), (a + worst, b)]
    return sorted(keep)


def find_picture(frames: np.ndarray, fps: float = FPS) -> list[list[float]]:
    """Where the painting is, as keys [seconds, x, y, w, h]; [] if it has no
    border to cut away."""
    if len(frames) < SHORTEST_S * fps:
        return []
    found = _painting(frames)
    if not found:
        return []
    usual, border, (x0, y0, x1, y1) = found
    height, width = usual.shape
    cx, cy = (width - 1) / 2, (height - 1) / 2
    plain = float(usual[border].std()) < 6      # bars of one colour: nothing to match
    matcher = _Matcher(usual, border)
    times, rows, near = [], [], None
    for index, frame in enumerate(frames):
        if plain:
            if np.abs(frame[border].astype(np.float32) - usual[border]).mean() > 12:
                continue
            size, dx, dy = 1.0, 0, 0
        else:
            score, size, dx, dy = _place(matcher, frame, near)
            if score < MATCHES:
                near = None
                continue
            near = (size, dx, dy)
        times.append(index / fps)
        # From spot numbers (their middles) to edges, as fractions.
        rows.append(((((x0 - 0.5) - cx) * size + cx + dx + 0.5) / width,
                     (((y0 - 0.5) - cy) * size + cy + dy + 0.5) / height,
                     (x1 - x0) * size / width, (y1 - y0) * size / height))
    if not times:
        return []
    when, track = np.array(times), np.array(rows)
    # A match for a moment, far from any other, is chance (a cover, the
    # credits). A gap inside the book is bridged: the page is still there,
    # only hidden, by a flash or a page going over.
    cuts = [0, *(np.flatnonzero(np.diff(when) > LOST_S) + 1), len(when)]
    kept = [np.arange(a, b) for a, b in zip(cuts, cuts[1:]) if (b - a) / fps >= LOST_S]
    if not kept:
        return []
    kept = np.concatenate(kept)
    when, track = when[kept], _steady(track[kept])
    if len(when) < 0.6 * (when[-1] - when[0]) * fps:
        return []
    if when[-1] - when[0] < SHORTEST_S:
        return []
    return [[round(float(when[k]), 2), *(round(float(v), 4) for v in track[k])] for k in _keys(when, track)]
