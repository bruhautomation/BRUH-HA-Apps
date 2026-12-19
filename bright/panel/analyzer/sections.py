"""Song structure: where the sections are, how hard each one hits, and
where the drops land.

Boundaries come from novelty — how different the next stretch of music is
from the last — and the labels are honest energy tiers (`intro`, `quiet`,
`mid`, `peak`, `outro`), not guessed verse/chorus names. The director maps
tiers to scene intensity; a wrong guess at "chorus" would steer it harder
than a right answer about energy.
"""
from __future__ import annotations

import numpy as np

# Windows compared for novelty, seconds. Song sections run 8-30s; a 6s
# window sees enough context to call a change real.
WINDOW_S = 6.0
MIN_SECTION_S = 8.0

# A drop is found two ways. The whole mix jumps this much (of the track's
# loudest instant) out of a quieter stretch, led by the bass:
DROP_JUMP = 0.25
# Or the bass comes back, measured in the bass's own units (against the
# track's loud bass, its 95th percentile). A mastered track's energy is
# pushed to one ceiling, so the build into an electronic drop is as loud
# as the drop and the mix never jumps; what changes is the low end
# arriving. The bass after the moment has to reach most of its loud level
# and jump this much over the stretch before it.
BASS_JUMP = 0.4
BASS_LEVEL = 0.6
# Two drops are a section apart at least.
DROP_SPACING_S = 8.0


def _per_second(values: list[float], hop_s: float) -> np.ndarray:
    """Downsample a FEATURE_RATE track to one value per second."""
    if not values:
        return np.zeros(0, dtype=np.float32)
    per = max(1, int(round(1.0 / hop_s)))
    usable = (len(values) // per) * per
    if usable == 0:
        return np.asarray([np.mean(values)], dtype=np.float32)
    return np.asarray(values[:usable], dtype=np.float32).reshape(-1, per).mean(axis=1)


def find_sections(features: dict, duration_s: float) -> list[dict]:
    energy = _per_second(features["energy"], features["hop_s"])
    low = _per_second(features["low"], features["hop_s"])
    high = _per_second(features["high"], features["hop_s"])
    seconds = energy.size
    if seconds < MIN_SECTION_S * 2:
        return [{"start": 0.0, "end": round(duration_s, 2), "kind": "mid",
                 "energy": round(float(energy.mean()) if seconds else 0.0, 3)}]

    profile = np.stack([energy, low, high], axis=1)
    window = int(WINDOW_S)
    novelty = np.zeros(seconds, dtype=np.float32)
    for t in range(window, seconds - window):
        before = profile[t - window:t].mean(axis=0)
        after = profile[t:t + window].mean(axis=0)
        novelty[t] = float(np.linalg.norm(after - before))

    # Boundary = local novelty peak, spaced at least a section apart.
    threshold = novelty.mean() + novelty.std() * 0.8
    boundaries = [0]
    for t in range(window, seconds - window):
        if (novelty[t] >= threshold
                and novelty[t] == novelty[max(0, t - 3):t + 4].max()
                and t - boundaries[-1] >= MIN_SECTION_S):
            boundaries.append(t)
    boundaries.append(seconds)

    # Label by energy tier over the whole track's own distribution.
    quiet_cut, peak_cut = np.quantile(energy, [0.35, 0.75])
    sections = []
    for start, end in zip(boundaries, boundaries[1:]):
        mean_energy = float(energy[start:end].mean())
        if mean_energy >= peak_cut:
            kind = "peak"
        elif mean_energy <= quiet_cut:
            kind = "quiet"
        else:
            kind = "mid"
        sections.append({
            "start": float(start),
            "end": round(min(float(end), duration_s), 2),
            "kind": kind,
            "energy": round(mean_energy, 3),
        })
    if sections:
        sections[0]["kind"] = "intro" if sections[0]["kind"] != "peak" else "peak"
        if len(sections) > 1 and sections[-1]["kind"] == "quiet":
            sections[-1]["kind"] = "outro"
    return sections


def find_drops(features: dict) -> list[dict]:
    """The moments the whole room should hit: a sharp sustained jump out
    of a quieter stretch, led by the bass, or the bass arriving at its
    loud level out of a stretch without it (a build's risers and snare
    roll are often as loud as the drop they lead to).

    Each drop is placed where the jump is largest (the boundary itself),
    not where it first crosses the bar, which is a second early."""
    hop_s = features["hop_s"]
    energy = np.asarray(features["energy"], dtype=np.float32)
    low = np.asarray(features["low"], dtype=np.float32)
    if energy.size < int(8.0 / hop_s) or low.size != energy.size:
        return []
    span = int(round(2.0 / hop_s))  # compare 2s before vs 2s after

    def windows(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        sums = np.concatenate([[0.0], np.cumsum(values, dtype=np.float64)])
        at = np.arange(span, values.size - span)
        return ((sums[at] - sums[at - span]) / span,
                (sums[at + span] - sums[at]) / span)

    energy_before, energy_after = windows(energy)
    _, low_after = windows(low)
    mix_jump = energy_after - energy_before
    mix_hit = (mix_jump >= DROP_JUMP) & (low_after > energy_before)
    loud_bass = float(np.percentile(low, 95))
    bass_jump = np.zeros_like(mix_jump)
    bass_hit = np.zeros(mix_jump.size, dtype=bool)
    if loud_bass > 0:
        bass_before, bass_after = windows(low / loud_bass)
        bass_jump = bass_after - bass_before
        bass_hit = (bass_jump >= BASS_JUMP) & (bass_after >= BASS_LEVEL)
    hit = mix_hit | bass_hit
    strength = np.maximum(mix_jump * 2, bass_jump)
    drops: list[dict] = []
    index = 0
    while index < hit.size:
        if not hit[index]:
            index += 1
            continue
        end = index
        while end < hit.size and hit[end]:
            end += 1
        # The bass's arrival places the drop when it is what was heard.
        led = bass_jump if bass_hit[index:end].any() else mix_jump
        best = index + int(np.argmax(led[index:end]))
        t = (best + span) * hop_s
        if not drops or t - drops[-1]["t"] >= DROP_SPACING_S:
            drops.append({"t": round(t, 2),
                          "strength": round(min(1.0, float(strength[best])), 2)})
        index = end
    return drops
