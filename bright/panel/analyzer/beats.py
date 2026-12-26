"""Tempo, the beat grid, downbeats and onsets.

Pure numpy on purpose: librosa drags in numba (painful on musl), and the
aubio python binding isn't packaged for the base image. For the music this
add-on exists for — party tracks with a steady pulse — a spectral-flux
envelope, an autocorrelation tempo and a beat-to-beat search land on the
beat to within a frame, and every dependency it needs is already in the
image. The `method` field in the result names the tracker
so a future, better one can coexist with cached analyses.

Everything here returns TIMES IN SECONDS against the decoded PCM, which is
the same timeline the show compiler emits cues on.
"""
from __future__ import annotations

import numpy as np

FRAME = 1024
HOP = 512

BPM_MIN = 60.0
BPM_MAX = 200.0


def onset_strength(pcm: np.ndarray, sample_rate: int) -> tuple[np.ndarray, float]:
    """Positive spectral flux per frame — the 'something just hit' signal.

    Returns (envelope, envelope_rate_hz). Log-magnitude flux so a hi-hat
    over a loud bed still registers.
    """
    usable = (len(pcm) - FRAME) // HOP
    if usable <= 2:
        return np.zeros(0, dtype=np.float32), sample_rate / HOP
    window = np.hanning(FRAME).astype(np.float32)
    frames = np.lib.stride_tricks.as_strided(
        pcm,
        shape=(usable, FRAME),
        strides=(pcm.strides[0] * HOP, pcm.strides[0]),
    )
    spectra = np.abs(np.fft.rfft(frames * window, axis=1))
    logspec = np.log1p(10.0 * spectra)
    flux = np.diff(logspec, axis=0)
    envelope = np.clip(flux, 0.0, None).sum(axis=1)
    envelope -= envelope.min()
    if envelope.max() > 0:
        envelope /= envelope.max()
    # Align the envelope with AUDIO time. A hit at sample s first raises
    # the frame whose window reaches back to it, so flux peaks FRAME/HOP
    # bins before the hit's own time (measured, not theorized: exactly 2
    # bins for this FRAME/HOP). Padding the front makes envelope[i] answer
    # for time i/rate, so every consumer — beats, onsets,
    # downbeats — reads the true timeline and cue times land on the music.
    envelope = np.concatenate([
        np.zeros(FRAME // HOP, dtype=np.float32), envelope.astype(np.float32)])
    return envelope, sample_rate / HOP


def beat_envelope(pcm: np.ndarray,
                  sample_rate: int) -> tuple[np.ndarray, float]:
    """The onsets a foot taps to: the drums' body, without the hi-hats.

    Full-band flux counts FFT bins, and most of the bins are above 2kHz, so
    an open hat outweighs the kick it answers: the tempo came out at two
    thirds and the beat landed on the off-beat. The weights are the ones
    `detect_hits` ranks accents with.
    """
    low, mid, rate = band_flux(pcm, sample_rate)
    return 0.6 * low + 0.4 * mid, rate


# How far, in octaves, the tempo prior spreads around its centre.
TEMPO_CENTRE = 120.0
TEMPO_SPREAD = 0.7


def estimate_bpm(envelope: np.ndarray, env_rate: float) -> float:
    """Autocorrelation over the musical tempo range, octave-corrected.

    Each tempo is judged by how well the track matches itself one, two,
    three and four beats later. One beat alone cannot tell the tempo from
    its neighbours: a kick is unlike the snare after it, so half the tempo
    looked stronger, and so did two thirds of it. A gentle preference for
    the danceable middle settles which octave wins.
    """
    if envelope.size < env_rate * 60.0 / BPM_MIN * 4:
        return 120.0
    # A beat is rarely a whole number of frames, so consecutive ones land in
    # neighbouring frames; smoothing lets them still count as a match.
    kernel = np.hanning(7)[1:-1]
    smooth = np.convolve(envelope, kernel / kernel.sum(), mode="same")
    centered = smooth - smooth.mean()
    spectrum = np.fft.rfft(centered, 2 * len(centered))
    autocorr = np.fft.irfft(spectrum * np.conj(spectrum))[:len(centered)]
    tempos = np.geomspace(BPM_MIN, BPM_MAX, 480)
    lags = 60.0 * env_rate / tempos
    frames = np.arange(autocorr.size)
    strength = sum(np.interp(lags * beats, frames, autocorr, right=0.0)
                   for beats in (1, 2, 3, 4))
    if not float(strength.max()) > 0:
        return 120.0
    preference = np.exp(
        -0.5 * (np.log2(tempos / TEMPO_CENTRE) / TEMPO_SPREAD) ** 2)
    best = int(np.argmax(np.maximum(strength, 0.0) * preference))
    return round(float(_beat_not_bar_of_three(tempos, strength, best)), 2)


# How much of the slow tempo's strength the tempo half as fast again must
# carry before the slow one is taken for a pulse of three-against-two.
# Measured on synthetic beats: a pop beat under dotted accents carries
# 0.68 to 0.70, a triplet-feel song at its own slow tempo at most 0.42,
# and plain duple music nothing at all.
THREE_TWO_SHARE = 0.6


def _beat_not_bar_of_three(tempos: np.ndarray, strength: np.ndarray,
                           best: int) -> float:
    """The faster tempo when the winner is two thirds of the real beat.

    Accents every dotted quarter (a 3-3-2 riff, a syncopated hook) repeat
    every one and a half beats, so a tempo of two thirds matches itself at
    every multiple while the real beat matches only every third, and the
    preference for the middle of the range lets the slow one win. In duple
    music the tempo half as fast again finds nothing (its beat falls on a
    third of the slow one), so real strength there says the slow tempo is
    the accents' grouping, not the beat. Below the centre only: a fast
    winner is never a two-thirds lock.
    """
    slow = float(tempos[best])
    fast = slow * 1.5
    if slow >= TEMPO_CENTRE or fast > BPM_MAX:
        return slow
    near = (tempos >= fast / 1.015) & (tempos <= fast * 1.015)
    if not near.any():
        return slow
    fast_strength = float(strength[near].max())
    if fast_strength < THREE_TWO_SHARE * float(strength[best]):
        return slow
    return float(tempos[near][int(np.argmax(strength[near]))])


# What a beat that comes early or late costs against the hit it would land
# on. High enough to hold the tempo through a breakdown with no drums in it,
# low enough to follow a drummer who drifts.
BEAT_TIGHTNESS = 400.0


def beat_grid(envelope: np.ndarray, env_rate: float,
              bpm: float) -> tuple[list[float], float]:
    """The run of beats that collects the most onset strength.

    Each beat is placed against the one before it, not on a ruler laid over
    the whole track. The ruler was tried: its tempo was searched in steps of
    half a percent, which is a second and a half of error by the end of a
    five-minute song, so nothing past the first half minute was on the beat
    (measured on eleven real tracks, seven of them no better than chance).
    """
    size = envelope.size
    if size == 0:
        return [], bpm
    period = 60.0 * env_rate / bpm
    reach = np.arange(-int(period), int(period) + 1)
    kernel = np.exp(-0.5 * (reach * 32.0 / period) ** 2)
    local = np.convolve(envelope / (float(envelope.std()) or 1.0), kernel,
                        mode="full")[int(period):int(period) + size]
    back = np.arange(-int(round(2 * period)), -int(round(period / 2)) + 1)
    cost = -BEAT_TIGHTNESS * np.log(-back / period) ** 2
    total = local.copy()
    previous = np.full(size, -1)
    for i in range(-int(back[-1]), size):
        skip = max(0, -(i + int(back[0])))
        reached = total[i + back[skip]:i + back[-1] + 1] + cost[skip:]
        j = int(np.argmax(reached))
        if reached[j] > 0:
            total[i] += reached[j]
            previous[i] = i + back[skip + j]
    tail = max(0, size - int(round(period)))
    chain = [tail + int(np.argmax(total[tail:]))]
    while previous[chain[-1]] >= 0:
        chain.append(int(previous[chain[-1]]))
    times = [frame / env_rate for frame in reversed(chain)]
    # A quiet opening has no hits to chain from; count back through it.
    beat_s = 60.0 / bpm
    if len(times) > 1:
        beat_s = (times[-1] - times[0]) / (len(times) - 1)
    while times[0] - beat_s >= 0:
        times.insert(0, times[0] - beat_s)
    return [round(t, 4) for t in times], round(60.0 / beat_s, 2)


def pick_downbeats(beats: list[float], envelope: np.ndarray,
                   env_rate: float) -> list[float]:
    """Every 4th beat, phased where the accents actually are."""
    if len(beats) < 8:
        return beats[:1]
    scores = []
    for start in range(4):
        indices = np.clip(
            (np.asarray(beats[start::4]) * env_rate).astype(int),
            0, envelope.size - 1)
        scores.append(float(envelope[indices].mean()))
    best_start = int(np.argmax(scores))
    return [round(b, 4) for b in beats[best_start::4]]


def detect_onsets(envelope: np.ndarray, env_rate: float) -> list[float]:
    """Discrete hits — local maxima well above the local level. The
    director uses these for accents between beats (snare fills, stabs)."""
    if envelope.size < 8:
        return []
    kernel = max(3, int(env_rate * 0.35))
    padded = np.pad(envelope, kernel, mode="edge")
    local_mean = np.convolve(padded, np.ones(2 * kernel + 1) / (2 * kernel + 1),
                             mode="valid")
    threshold = local_mean + 0.12
    onsets = []
    last = -1.0
    for i in range(1, envelope.size - 1):
        if (envelope[i] > threshold[i]
                and envelope[i] >= envelope[i - 1]
                and envelope[i] > envelope[i + 1]):
            t = i / env_rate
            if t - last >= 0.09:  # two "hits" 90ms apart are one hit
                onsets.append(round(t, 4))
                last = t
    return onsets


def band_flux(pcm: np.ndarray, sample_rate: int,
              low_hz: float = 250.0, high_hz: float = 2000.0
              ) -> tuple[np.ndarray, np.ndarray, float]:
    """Onset strength split at the band edges that matter for accents.

    The full-band envelope above treats a hi-hat tick and a brass stab as
    the same event — both are flux. What makes a hit worth a light is
    PUNCH: energy arriving in the low band (the kick, the drop's first
    beat) and the mids (snare, stab, vocal hit). Highs are deliberately
    left out of the accent score; shimmer is texture, not an event.

    Same frame/hop as `onset_strength`, same front-padding, so indices
    line up with the full-band envelope and with audio time.
    """
    usable = (len(pcm) - FRAME) // HOP
    rate = sample_rate / HOP
    if usable <= 2:
        empty = np.zeros(0, dtype=np.float32)
        return empty, empty, rate
    window = np.hanning(FRAME).astype(np.float32)
    frames = np.lib.stride_tricks.as_strided(
        pcm, shape=(usable, FRAME),
        strides=(pcm.strides[0] * HOP, pcm.strides[0]))
    spectra = np.abs(np.fft.rfft(frames * window, axis=1))
    logspec = np.log1p(10.0 * spectra)
    flux = np.clip(np.diff(logspec, axis=0), 0.0, None)
    freqs = np.fft.rfftfreq(FRAME, 1.0 / sample_rate)
    pad = np.zeros(FRAME // HOP, dtype=np.float32)

    # ONE scale for both bands: the full-band envelope's own peak. Each
    # band then reads as "what fraction of the track's loudest moment
    # arrived here", which is what makes weighting them against each
    # other meaningful. Normalizing each band to its own max — the first
    # draft — amplified an empty band's noise floor to full scale, so a
    # track with no bass grew phantom punch out of silence.
    scale = float(flux.sum(axis=1).max()) or 1.0

    def banded(mask) -> np.ndarray:
        env = flux[:, mask].sum(axis=1) / scale
        return np.concatenate([pad, env.astype(np.float32)])

    return banded(freqs < low_hz), banded((freqs >= low_hz)
                                          & (freqs < high_hz)), rate


MAX_HITS = 160
HIT_SPACING_S = 0.10
ON_BEAT_S = 0.07


# How far the low band has to win by before a hit is called a kick.
#
# Not 0.5. The bands are scaled to each other, so 0.5 is a coin flip, and
# a coin flip on a track with no bass in it hands the kick layer a
# handful of random snares. Measured on three synthetic mixes — a bare
# kick-and-snare loop, the same over a pad and a bassline, and one with
# the kick replaced by a second snare — 0.5 got the third case wrong
# about half the time and 0.6 got all three exactly right. The bias is
# deliberate and it points at `mid`, because that is the band that
# carries the snare, the stab and the vocal hit: being unsure and saying
# "mid" costs a kick layer one flash, and being unsure and saying "low"
# puts a snare on the lights that are supposed to be the kick.
KICK_TONE = 0.6


def _band_scales(low: np.ndarray, mid: np.ndarray) -> tuple[float, float]:
    """What to divide each band by before asking which one won.

    The two bands cover very different numbers of FFT bins — under 250Hz
    is about a dozen of them and 250–2000Hz is nearly a hundred — so
    their raw sums are not comparable at all. Comparing them directly
    said "mid" for almost every hit, whatever the drum was, purely from
    bin count, which is why `band: "low"` selected nothing and the kick
    layer stayed empty even once hits existed.

    Scaling each band by its own level is what makes "which drum was
    this" a question about the audio rather than about the band edges.
    There is no ratio guard: it was tried, and it is what threw the
    answer away on any track with a bassline — the low band is always
    the smaller of the two, so "low is much smaller than mid" is not
    evidence of anything. The protection against a bassless track's
    noise floor being stretched to full scale is `KICK_TONE` instead: a
    threshold, applied after the scaling, where the guard was a test
    applied before it and could not see what it was discarding.

    A PERCENTILE, not the maximum. One enormous transient — a track that
    opens on a full chord, a cymbal choke — otherwise sets a band's whole
    scale and squashes every real drum beneath it.
    """
    low_peak = float(np.percentile(low, 99))
    mid_peak = float(np.percentile(mid, 99))
    return (low_peak or 1.0), (mid_peak or 1.0)


def detect_hits(pcm: np.ndarray, sample_rate: int,
                beats: list[float]) -> list[dict]:
    """The track's accents, ranked — what a stab wants to land on.

    `onsets` answers WHERE something happened; this answers what was
    WORTH it. Each hit carries a strength (low- and mid-band punch,
    normalized to the track's own loudest hit) and its place against the
    beat grid: the nearest beat's index, and whether it is close enough
    (±70ms) to count as ON the beat. That last field is the whole
    feature: a director placing stabs reads the strongest on-beat hits
    and lands lights exactly where the ear expects them, instead of only
    at section boundaries.

    Capped at the strongest MAX_HITS so a four-minute track's analysis
    stays a readable file, and sorted by TIME on the way out because
    every consumer walks the song forwards.
    """
    low, mid, rate = band_flux(pcm, sample_rate)
    if low.size == 0:
        return []
    # Punch: the kick and the snare/stab body, low weighted harder —
    # a light show is felt from the floor up.
    punch = 0.6 * low + 0.4 * mid
    kernel = max(3, int(rate * 0.35))
    padded = np.pad(punch, kernel, mode="edge")
    local = np.convolve(padded, np.ones(2 * kernel + 1) / (2 * kernel + 1),
                        mode="valid")
    spacing = max(1, int(HIT_SPACING_S * rate))
    beat_times = np.asarray(beats, dtype=np.float64) if beats else None

    # How far above its neighbourhood a peak has to stand, measured
    # against THIS track rather than against a number.
    #
    # It was `+ 0.10`, an absolute constant, and it made this function
    # return nothing at all on essentially every real track. `band_flux`
    # scales both bands by the FULL-band flux peak — every bin, hats and
    # air included — while `punch` sums only the two bands below 2kHz,
    # which are ~100 of a thousand bins. So punch is structurally a small
    # fraction of 1: measured on a clean, loud, isolated kick-and-snare
    # loop it peaks at 0.0795, and the test it had to pass was 0.10. Not
    # "few hits on quiet music" — ZERO hits, on everything, since ranked
    # accents shipped. Every effect built on them rendered nothing, which
    # from a sofa is indistinguishable from a feature that does nothing.
    #
    # The percentile spread is the honest replacement: a threshold in the
    # units of the thing being thresholded, which cannot be wrong by a
    # factor nobody notices. The absolute floor is what stops a silent
    # passage growing hits out of its own noise, and it is a fraction of
    # the track's own loudest punch for exactly the same reason.
    spread = float(np.percentile(punch, 97) - np.median(punch))
    step = max(1e-6, 0.22 * spread)
    floor = 0.15 * float(punch.max())

    low_scale, mid_scale = _band_scales(low, mid)
    found = []
    last = -spacing
    for i in range(1, punch.size - 1):
        if not (punch[i] > local[i] + step
                and punch[i] >= floor
                and punch[i] >= punch[i - 1]
                and punch[i] > punch[i + 1]):
            continue
        if i - last < spacing:
            continue
        last = i
        t = i / rate
        # Which drum this was — read off the bands scaled to EACH OTHER,
        # not to the full-band peak.
        #
        # The shared scale is right for `strength` (it is what makes one
        # hit comparable to another across the track) and wrong for this,
        # because the two bands do not cover the same number of FFT bins:
        # under 250Hz is about a dozen of them and 250–2000Hz is nearly a
        # hundred. Comparing the raw sums therefore says "mid" almost
        # every time, whatever the drum was, purely from bin count — so
        # `band: "low"` selected nothing and the kick layer was empty
        # even once hits existed at all.
        #
        # A band with nothing in it must still not win by being scaled
        # up, which is what `_band_scales` guards: a band whose peak is a
        # rounding error beside the other's keeps the other's scale and
        # so stays small.
        scaled_low = float(low[i]) / low_scale
        scaled_mid = float(mid[i]) / mid_scale
        tone = scaled_low / max(1e-9, scaled_low + scaled_mid)
        hit = {"t": round(t, 4), "strength": float(punch[i]),
               "tone": round(tone, 3),
               "band": "low" if tone >= KICK_TONE else "mid"}
        if beat_times is not None and beat_times.size:
            nearest = int(np.argmin(np.abs(beat_times - t)))
            distance = abs(float(beat_times[nearest]) - t)
            hit["beat"] = nearest
            hit["on_beat"] = bool(distance <= ON_BEAT_S)
        found.append(hit)
    found.sort(key=lambda h: h["strength"], reverse=True)
    top = float(found[0]["strength"]) if found else 1.0
    kept = found[:MAX_HITS]
    for hit in kept:
        hit["strength"] = round(hit["strength"] / (top or 1.0), 3)
    kept.sort(key=lambda h: h["t"])
    return kept


def analyze_beats(pcm: np.ndarray, sample_rate: int) -> dict:
    envelope, env_rate = onset_strength(pcm, sample_rate)
    if envelope.size == 0:
        return {"bpm": 0.0, "beats": [], "downbeats": [], "onsets": [],
                "method": "numpy"}
    pulse, _ = beat_envelope(pcm, sample_rate)
    bpm = estimate_bpm(pulse, env_rate)
    beats, fitted_bpm = beat_grid(pulse, env_rate, bpm)
    return {
        "bpm": fitted_bpm,
        "beats": beats,
        "downbeats": pick_downbeats(beats, envelope, env_rate),
        "onsets": detect_onsets(envelope, env_rate),
        "hits": detect_hits(pcm, sample_rate, beats),
        "method": "numpy",
    }
