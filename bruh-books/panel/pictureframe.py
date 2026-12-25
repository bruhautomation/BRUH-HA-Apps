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
  of sizes and small shifts, which gives where the camera is (`_Camera`).
* The reader moves the video against the camera, so the painting stands still
  only as long as the two agree. A box a frame late, or a tenth of a second
  joined up by a straight line where the camera eases, is a shake. So every
  box carries the time its own frame is shown at, and where the camera's way
  bends every frame of the video is looked at (`_bends`).

The answer is a list of keys, [seconds, x, y, w, h], the painting's place as
fractions of the picture. Between two keys it moves in a straight line;
before the first and after the last (the closed cover, the credits) there is
no painting, and nothing is said about it. A video with no such border, or
one this cannot follow, answers [] and is shown whole, as it always was.

Numpy over arrays of frames, like pagebreaks.py; only `find_picture`,
`_shown_at` and `_read` run ffmpeg or wait for it.
"""
from __future__ import annotations

import asyncio
import json

import numpy as np

FPS = 10
WIDTH, HEIGHT = 160, 90
# Longer than this is a film, not a storybook: 30 minutes.
MAX_S = 60 * 30
# A spot whose grey level is usually further than this from its own median
# is part of the painting; the border only shimmers.
MOVES = 10.0
# A night sky is nearly the same on every page, so most of it moves less than
# MOVES. It still moves more than the border: a row that is on average this
# far from its usual self, and twice as far as the border's rows, is painting.
STIRS = 1.0
# The rules above, numbered. A book whose painting was found by older ones is
# looked at again when the app starts (server._find_pictures).
RULES = 3
# A painting smaller than this is a detail, and one larger has no border
# worth cutting away. Fractions of the picture's area.
SMALLEST, LARGEST = 0.12, 0.90
# How close the border must match, as a correlation, to say where it is.
MATCHES = 0.60
# The camera's reach: the border drawn at 0.6 to 1.25 times its usual size.
SIZES = np.arange(0.60, 1.2501, 0.01)
# Two places closer than this (a fraction of the picture) are one place, so
# a still camera gives a perfectly still page.
STILL = 0.002
# A camera still for less than this is only turning round.
REST_S = 0.3
# Followed for less than this between two gaps as long is a chance match.
LOST_S = 3.0
# A stretch in which the painting is followed for less than this is a guess.
SHORTEST_S = 8.0


async def _shown_at(path: str) -> np.ndarray:
    """The second each frame of the video is shown at, in their order. Read
    from the file and not worked out from a frame rate: a rate is rounded, and
    not every video has one."""
    proc = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0",
        "-show_entries", "packet=pts_time,flags", "-of", "json", path,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await proc.communicate()
    # D is a frame the file holds and says not to show.
    times = np.array(sorted(float(packet["pts_time"]) for packet in json.loads(out).get("packets", [])
                            if "pts_time" in packet and "D" not in packet.get("flags", "")))
    return times[times < times[0] + MAX_S] if len(times) else times


async def _read(path: str, wanted: np.ndarray, count: int) -> tuple[np.ndarray, int]:
    """The frames with these numbers (rising, none twice), grey and small, as
    an array of shape (n, HEIGHT, WIDTH), and how many of the video's first
    `count` frames there were."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
        "-i", path, "-map", "0:v:0", "-fps_mode", "passthrough",
        "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
        "-frames:v", str(count), "-f", "rawvideo", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    frames = np.empty((len(wanted), HEIGHT, WIDTH), dtype=np.uint8)
    seen = kept = 0
    try:
        while True:
            raw = await proc.stdout.readexactly(WIDTH * HEIGHT)
            if kept < len(wanted) and wanted[kept] == seen:
                frames[kept] = np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH)
                kept += 1
            seen += 1
    except asyncio.IncompleteReadError:
        await proc.wait()
    return frames[:kept], seen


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
    some = frames.astype(np.float32)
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

    def _plan(self, size: float, dx: float, dy: float):
        key = (round(size, 6), dx, dy)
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

    def score(self, flat: np.ndarray, size: float, dx: float, dy: float) -> float:
        plan = self._plan(size, dx, dy)
        if plan is None:
            return -1.0
        seen = flat[plan[0]]
        seen = seen - seen.mean()
        norm = float(np.sqrt((seen ** 2).sum()))
        return float(seen @ plan[1]) / norm if norm > 1 else -1.0


def _place(matcher: _Matcher, frame: np.ndarray, near: list | None) -> tuple[float, float, float, float]:
    """(score, size, dx, dy) of the border in one frame; `near` is where it
    was in a frame close to this one."""
    flat = frame.ravel().astype(np.float32)
    best = (-1.0, 1.0, 0, 0)
    if near:
        # Rounded, so the borders drawn for one frame serve the next.
        size, dx, dy = round(near[0], 2), round(near[1]), round(near[2])
        best = max((matcher.score(flat, size + step * 0.01, dx, dy), size + step * 0.01, dx, dy)
                   for step in range(-2, 3))
    if best[0] < 0.93:
        best = max(best, max((matcher.score(flat, float(size), 0, dy), float(size), 0, dy)
                             for size in SIZES for dy in (-4, 0, 4)))
    # Climb to the best size and shift from there: by 0.01 of the size and one
    # spot at a time, then finer.
    step = 0.01
    while step > 0.002:
        _, size, dx, dy = best
        shift = step * 100
        around = [(size + ds, dx + ex, dy + ey) for ds, ex, ey in
                  ((step, 0, 0), (-step, 0, 0), (0, shift, 0), (0, -shift, 0), (0, 0, shift), (0, 0, -shift))
                  if SIZES[0] <= size + ds <= SIZES[-1] and abs(dx + ex) <= 24 and abs(dy + ey) <= 16]
        better = max((matcher.score(flat, *spot), *spot) for spot in around)
        if better[0] > best[0] + 1e-6:
            best = better
        else:
            step /= 2
    # The rest of the way is the top of the curve through the score here and on
    # either side, because a quarter of a spot off is a shake that is seen.
    # Smaller steps find the same place, and draw the border anew for each.
    score, *here = best
    top = list(here)
    for part, reach in enumerate((0.01, 1.0, 1.0)):
        low, high = (matcher.score(flat, *(value + side * reach * (index == part) for index, value in enumerate(here)))
                     for side in (-1, 1))
        if min(low, high) > 0 and low < score > high:
            top[part] += reach * 0.5 * (low - high) / (low - 2 * score + high)
    return (score, *top)


class _Camera:
    """Follows the camera by the border. `seen` maps the time of each frame
    the border was found in to its (size, dx, dy)."""

    def __init__(self, usual: np.ndarray, border: np.ndarray, box: tuple):
        self.usual, self.border, self.box = usual, border, box
        self.plain = float(usual[border].std()) < 6      # bars of one colour: nothing to match
        self.matcher = _Matcher(usual, border)
        self.seen: dict[float, list] = {}
        self.rests: list[tuple] = []

    def follow(self, frames: np.ndarray, when: np.ndarray) -> None:
        """Look at these frames, starting from the nearest one seen before."""
        known, near = np.array(sorted(self.seen)), None
        for frame, time in zip(frames, when.tolist()):
            if self.plain:
                if np.abs(frame[self.border].astype(np.float32) - self.usual[self.border]).mean() <= 12:
                    self.seen[time] = [1.0, 0, 0]
                continue
            if len(known):
                near = self.seen[known[np.abs(known - time).argmin()]]
            score, *place = _place(self.matcher, frame, near)
            near = place if score >= MATCHES else None
            if near:
                self.seen[time] = near

    def track(self) -> tuple[np.ndarray, np.ndarray]:
        """The times, and where the painting was then: (n, 4), in fractions."""
        height, width = self.usual.shape
        when = np.array(sorted(self.seen))
        size, dx, dy = np.array([self.seen[time] for time in when.tolist()]).T
        x0, y0, x1, y1 = self.box
        cx, cy = (width - 1) / 2, (height - 1) / 2
        # From spot numbers (their middles) to edges.
        track = np.stack([((x0 - 0.5 - cx) * size + cx + dx + 0.5) / width,
                          ((y0 - 0.5 - cy) * size + cy + dy + 0.5) / height,
                          (x1 - x0) * size / width, (y1 - y0) * size / height], axis=1)
        return when, _without_jumps(when, track)

    def steady(self) -> tuple[np.ndarray, np.ndarray]:
        """The same with the noise taken out: a camera at rest is still."""
        when, track = self.track()
        return when, _steady(when, track, self.rests)

    def keys(self) -> list[list[float]]:
        when, track = self.steady()
        return [[round(float(when[k]), 3), *(round(float(v), 5) for v in track[k])] for k in _keys(when, track)]


def _without_jumps(when: np.ndarray, track: np.ndarray) -> np.ndarray:
    """One frame that jumps away and back is a leaf or a flash, not the
    camera: it is put back at its nearer neighbour. Where the camera turns
    straight round the farthest frame is beyond its neighbours too, and is
    kept: it lies where both the frames before it and those after it lead."""
    gap = np.diff(when)[:, None]
    speed = np.diff(track, axis=0) / gap
    before, after = track[:-2], track[2:]
    onward = before[1:] + speed[:-2] * gap[1:-1]
    back = after[:-1] - speed[2:] * gap[1:-1]
    # The second frame has one before it and the last but one has one after
    # it: too few to lead anywhere, so the other side speaks for both.
    onward, back = np.concatenate([back[:1], onward]), np.concatenate([back, onward[-1:]])
    low = np.minimum(np.minimum(before, after), np.maximum(onward, back))
    high = np.maximum(np.maximum(before, after), np.minimum(onward, back))
    return np.concatenate([track[:1], np.clip(track[1:-1], low, high), track[-1:]])


def _rests(when: np.ndarray, track: np.ndarray) -> list[tuple[float, float, np.ndarray]]:
    """From when to when the camera is still, and where, in order. For
    samples evenly apart, so a leaf over the border is never most of them."""
    runs, start = [], 0
    for index in range(1, len(track) + 1):
        if index < len(track) and np.abs(track[index] - np.median(track[start:index], axis=0)).max() <= STILL:
            continue
        # The camera leaves softly: its first and last steps are not rest.
        a, b = start, index
        away = np.abs(track[a:b] - np.median(track[a:b], axis=0)).max(axis=1)
        limit = max(STILL / 4, 3 * float(np.median(away)))
        while b - a > 1 and away[a - start] > limit:
            a += 1
        while b - a > 1 and away[b - 1 - start] > limit:
            b -= 1
        # A slow pan stays near one place for a while, and is moving.
        third = max(1, (b - a) // 3)
        drift = np.abs(np.median(track[b - third:b], axis=0) - np.median(track[a:a + third], axis=0)).max()
        if b - a >= REST_S * FPS and drift <= STILL / 4:
            runs.append((float(when[a]), float(when[b - 1]), np.median(track[a:b], axis=0)))
        start = index
    # The same resting place, come back to on every page, is one place: the
    # one it was longest at.
    places: list[np.ndarray] = []
    rests = []
    for start, end, place in sorted(runs, key=lambda run: run[0] - run[1]):
        same = next((known for known in places if np.abs(known - place).max() <= STILL), None)
        if same is None:
            places.append(same := place)
        rests.append((start, end, same))
    return sorted(rests, key=lambda rest: rest[0])


def _steady(when: np.ndarray, track: np.ndarray, rests: list) -> np.ndarray:
    """Hold the place still wherever the camera is still, and take it straight
    from one resting place to the next."""
    out = track.copy()
    for start, end, place in rests:
        out[(when >= start) & (when <= end)] = place
    # A zoom, or any one move, takes all four numbers along one straight line:
    # what is off the line is noise. A bend larger than noise is a real pan.
    for (_, start, one), (end, _, two) in zip(rests, rests[1:]):
        moving = (when > start) & (when < end)
        if not moving.any():
            continue
        gone, way = track[moving] - one, two - one
        if np.abs(way).max() <= STILL:      # out and back: the way is to the far end
            far = np.abs(gone).max(axis=1)
            way = np.median(gone[far >= 0.8 * far.max()], axis=0)
        line = np.outer(gone @ way / max(float(way @ way), STILL ** 2), way)
        if np.abs(line - gone).max() <= 2 * STILL:
            out[moving] = one + line
    return out


def _off_line(when: np.ndarray, track: np.ndarray, before, at, after) -> np.ndarray:
    """How far the samples `at` are from the straight line between two others."""
    part = ((when[at] - when[before]) / (when[after] - when[before]))[..., None]
    return np.abs(track[before] + (track[after] - track[before]) * part - track[at]).max(axis=-1)


def _bends(when: np.ndarray, track: np.ndarray) -> list[tuple[float, float]]:
    """The gaps between samples in which the camera did not go straight from
    one to the next: it set off, stopped, eased or turned round."""
    at = np.arange(1, len(when) - 1)
    bent = at[_off_line(when, track, at - 1, at, at + 1) > STILL / 2]
    gaps = sorted({int(k) for k in bent - 1} | {int(k) for k in bent})
    # A longer one is a stretch the border was not found in.
    return [(when[k], when[k + 1]) for k in gaps if when[k + 1] - when[k] < 2.5 / FPS]


def _keys(times: np.ndarray, track: np.ndarray) -> list[int]:
    """The fewest samples that keep every other on the straight line between
    two of them: half a pixel off on a tablet, at most."""
    keep, waiting = {0, len(track) - 1}, [(0, len(track) - 1)]
    while waiting:
        a, b = waiting.pop()
        if b - a < 2:
            continue
        off = _off_line(times, track, a, np.arange(a, b + 1), b)
        worst = int(off.argmax())
        if off[worst] > STILL / 8:
            keep.add(a + worst)
            waiting += [(a, a + worst), (a + worst, b)]
    return sorted(keep)


def _in_the_book(when: np.ndarray) -> np.ndarray:
    """Which of the times the border was seen at, FPS a second, are the open
    book; none when they are too few to go by."""
    # A match for a moment, far from any other, is chance (a cover, the
    # credits). A gap inside the book is bridged: the page is still there,
    # only hidden, by a flash or a page going over.
    cuts = [0, *(np.flatnonzero(np.diff(when) > LOST_S) + 1), len(when)]
    kept = [when[a:b] for a, b in zip(cuts, cuts[1:]) if (b - a) / FPS >= LOST_S]
    if not kept:
        return when[:0]
    when = np.concatenate(kept)
    long = when[-1] - when[0]
    return when if long >= SHORTEST_S and len(when) >= 0.6 * long * FPS else when[:0]


def _first_look(frames: np.ndarray, back: np.ndarray, when: np.ndarray,
                times: np.ndarray) -> tuple[_Camera | None, np.ndarray]:
    """The camera followed at FPS a second, and the numbers of the frames to
    look at as well; no camera when there is no border, or it could not be
    followed. `when` is the time of each sample, `back` which of `frames` it
    is (a video that holds still repeats one), `times` every frame's."""
    # A few hundred samples say what is usual as well as thousands do.
    found = _painting(frames[back[::max(1, len(back) // 300)]]) if len(back) else None
    if not found:
        return None, back[:0]
    camera = _Camera(*found)
    first = np.unique(back, return_index=True)[1]
    camera.follow(frames, when[first])
    for time, shown in zip(when.tolist(), when[first][back].tolist()):
        if shown in camera.seen:
            camera.seen[time] = camera.seen[shown]
    kept = _in_the_book(np.array(sorted(camera.seen))).tolist()
    if not kept:
        return None, back[:0]
    camera.seen = {time: camera.seen[time] for time in kept}
    camera.rests = _rests(*camera.track())
    wanted = np.zeros(len(times), dtype=bool)
    for start, end in _bends(*camera.steady()):
        wanted[np.searchsorted(times, start, "right"):np.searchsorted(times, end)] = True
    return camera, np.flatnonzero(wanted)


async def find_picture(path: str) -> list[list[float]]:
    """Where the painting is, as keys [seconds, x, y, w, h]; [] if it has no
    border to cut away."""
    times = await _shown_at(path)
    if not len(times) or times[-1] - times[0] < SHORTEST_S:
        return []
    in_thread = asyncio.get_running_loop().run_in_executor
    # What is on the screen at every tenth of a second, and since when.
    slots = np.arange(times[0], times[-1], 1 / FPS)
    number = np.searchsorted(times, slots + 1e-6, "right") - 1
    which, back = np.unique(number, return_inverse=True)
    frames, count = await _read(path, which, len(times))
    when = np.where(np.diff(number, prepend=-1) > 0, times[number], slots)
    if count != len(times):     # not every frame can be read: which is which is a guess
        back = back[back < len(frames)]
        when, times = slots[:len(back)], times[:0]
    camera, closer = await in_thread(None, _first_look, frames, back, when, times)
    if not camera:
        return []
    del frames                  # a long book's are 250 MB
    if 0 < len(closer) <= MAX_S * FPS:
        frames, _ = await _read(path, closer, count)
        await in_thread(None, camera.follow, frames, times[closer])
    return await in_thread(None, camera.keys)
