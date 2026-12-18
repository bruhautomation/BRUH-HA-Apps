"""The chat's microphone: speech into the message box (#2242).

The terminal's Talk button hands the phone's microphone to Claude Code's
own `/voice` (`voice_mic.py`), which types what it hears into the CLI's
prompt. The chat drives the same CLI through stream-json, where there is
no `/voice` and no prompt to type into, so the words have to come back to
the page instead.

The capture is the terminal's: the page records the microphone in the
same 16 kHz mono S16LE (`toPcm16`, box-averaged) and sends it here when
the person taps the mic again. The words come from the speech-to-text
engine this house's own voice assistant already uses: the preferred Assist
pipeline's `stt_engine` and `stt_language`, asked of Home Assistant, which
is what turns speech into text for Assist on every phone and speaker in
the house. brAIn adds no service and no model of its own, nothing is
written to disk, and the audio goes only to Home Assistant.

A house whose voice assistant has no speech-to-text gets a sentence saying
where to set one up, never a silent nothing.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("brain.dictation")

RATE = 16000
BYTES_PER_S = RATE * 2  # S16LE, mono
# The page stops itself at a minute; anything longer is not our page.
MAX_SECONDS = 60
MAX_BYTES = MAX_SECONDS * BYTES_PER_S
# Shorter than this is a tap and a release with nothing said.
MIN_BYTES = BYTES_PER_S // 4

NO_ENGINE = ("Home Assistant's voice assistant has no speech-to-text set "
             "up, so there is nothing to turn speech into words. Choose one "
             "in Settings › Voice assistants and the mic here uses it.")
NOTHING_HEARD = "Nothing was heard. Tap the mic, speak, then tap it again."
TOO_LONG = f"That was longer than {MAX_SECONDS} seconds. Tap the mic again for the rest."


def pick_engine(listing: Any) -> tuple[str, str] | None:
    """(engine, language) from `assist_pipeline/pipeline/list`'s answer:
    the preferred pipeline's speech-to-text, else the first pipeline that
    has one. None when no pipeline does."""
    if not isinstance(listing, dict):
        return None
    pipelines = [p for p in listing.get("pipelines") or [] if isinstance(p, dict)]
    preferred = listing.get("preferred_pipeline")
    pipelines.sort(key=lambda p: p.get("id") != preferred)
    for p in pipelines:
        engine = p.get("stt_engine")
        if isinstance(engine, str) and engine.strip():
            language = p.get("stt_language") or p.get("language") or "en"
            return engine.strip(), str(language)
    return None


def speech_header(language: str) -> str:
    """What Core's `/api/stt/<engine>` is told about the body: the raw PCM
    the Assist pipeline itself streams (format wav, codec pcm)."""
    return (f"format=wav; codec=pcm; sample_rate={RATE}; bit_rate=16; "
            f"channel=1; language={language}")


async def transcribe(pcm: bytes, *, timeout: int = 60) -> dict:
    """{ok, text, error}. Never raises: every failure is a sentence."""
    if len(pcm) < MIN_BYTES:
        return {"ok": False, "text": "", "error": NOTHING_HEARD}
    if len(pcm) > MAX_BYTES:
        return {"ok": False, "text": "", "error": TOO_LONG}
    pcm = pcm[: len(pcm) - (len(pcm) % 2)]  # whole samples only
    import aiohttp  # noqa: PLC0415 — deferred, as every route that needs it

    import ha_data  # noqa: PLC0415

    try:
        async with aiohttp.ClientSession() as session:
            listing = (await ha_data._ws_commands(
                session, [{"type": "assist_pipeline/pipeline/list"}]))[0]
            picked = pick_engine(listing)
            if picked is None:
                return {"ok": False, "text": "", "error": NO_ENGINE}
            engine, language = picked
            headers = {**ha_data._headers(),
                       "Content-Type": "application/octet-stream",
                       "X-Speech-Content": speech_header(language)}
            async with session.post(
                f"{ha_data.CORE_API}/stt/{engine}", data=pcm, headers=headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 404:
                    return {"ok": False, "text": "", "error": NO_ENGINE}
                resp.raise_for_status()
                out = await resp.json()
    except Exception as exc:  # noqa: BLE001 — any failure is said, not raised
        log.warning("dictation failed: %s", exc)
        return {"ok": False, "text": "",
                "error": "Home Assistant's speech-to-text did not answer. "
                         "Try again, or type it."}
    text = str((out or {}).get("text") or "").strip() if isinstance(out, dict) else ""
    if not text or (isinstance(out, dict) and out.get("result") == "error"):
        return {"ok": False, "text": "", "error": NOTHING_HEARD}
    return {"ok": True, "text": text, "error": ""}
