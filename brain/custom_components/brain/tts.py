"""A voice with a backup: one text-to-speech engine that speaks through two.

An Assist pipeline has one text-to-speech engine. When a paid one runs out of
credits every reply is silent: the pipeline writes an error and has nothing
else to try. This entity stands in the pipeline's place for that engine. Each
request goes to the pipeline's own engine first, and where that raises, is
gone or gives no sound, the same words go to the second one. Nothing has to be
switched back: the next request starts with the first engine again.

It exists only for a pipeline somebody switched it on for (`voice_backup.py`).
When both engines fail the request fails, as it would without this: silence is
never handed on as speech.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time

from homeassistant.components import tts
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.restore_state import ExtraStoredData
from homeassistant.util import language as language_util

from . import voice_backup
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# How long an engine has to make its first sound once it has all the words.
# One that speaks as it goes answers in a second or two; one that hands over
# the whole recording at once needs longer for a long answer.
FIRST_SOUND_S = 20
WHOLE_SOUND_S = 60
# A WAV file's own header. A file of that and nothing more has no sound in it.
WAV_HEADER = 44
# The one option of ours in Home Assistant's cache key (`default_options`).
KEY = "brain_voice"


async def async_setup_entry(hass, config_entry, async_add_entities) -> None:
    """One voice for each pipeline that has a backup, and a way to add more."""
    rows = await voice_backup.load(hass)
    hass.data[DOMAIN][voice_backup.ADD] = async_add_entities
    async_add_entities([BackedVoice(pid, row) for pid, row in rows.items()])


class _Text:
    """The words of one request, readable by two engines. The first may have
    taken some, or all, before it failed; the second reads from the start."""

    def __init__(self, hass, source) -> None:
        self._parts: list[str] = []
        self._moved = asyncio.Event()
        self._error: BaseException | None = None
        self.whole = asyncio.Event()
        self._task = hass.async_create_background_task(
            self._pump(source), "brain_voice_text")

    async def _pump(self, source) -> None:
        try:
            async for part in source:
                self._parts.append(part)
                self._move()
        except Exception as err:  # noqa: BLE001 — each reader raises it
            self._error = err
        finally:
            self.whole.set()
            self._move()

    def _move(self) -> None:
        self._moved.set()
        self._moved = asyncio.Event()

    async def read(self):
        at = 0
        while True:
            moved, whole = self._moved, self.whole.is_set()
            while at < len(self._parts):
                at += 1
                yield self._parts[at - 1]
            if whole:
                if self._error:
                    raise self._error
                return
            await moved.wait()

    def close(self) -> None:
        self._task.cancel()


class _Try:
    """One engine at work on one request, in a task of its own, so that it
    can be stopped and its first sound waited for."""

    def __init__(self, hass, engine: str, language: str, options: dict,
                 text: _Text) -> None:
        self._hass, self._engine = hass, engine
        self._language, self._options, self._text = language, options, text
        self._sound: asyncio.Queue = asyncio.Queue()
        self._started = hass.loop.create_future()
        self._wait_s = WHOLE_SOUND_S
        self._task = hass.async_create_background_task(
            self._run(), f"brain_voice_{engine}")

    async def _run(self) -> None:
        held: list[bytes] = []
        try:
            extension, sound = await self._ask()
            need = WAV_HEADER if extension == "wav" else 0
            async for chunk in sound:
                if self._started.done():
                    self._sound.put_nowait(chunk)
                    continue
                held.append(chunk)
                if sum(map(len, held)) > need:
                    for part in held:
                        self._sound.put_nowait(part)
                    self._started.set_result(extension)
            if not self._started.done():
                raise HomeAssistantError("it gave no sound")
            self._sound.put_nowait(None)
        except Exception as err:  # noqa: BLE001 — handed to whoever waits
            if not self._started.done():
                self._started.set_exception(err)
            else:
                self._sound.put_nowait(err)

    async def _ask(self):
        """(extension, sound) from the engine, through the calls Home
        Assistant itself makes."""
        engine = tts.get_engine_instance(self._hass, self._engine)
        if engine is None:
            raise HomeAssistantError("it is not in Home Assistant now")
        language, options = options_for(self._hass, engine, self._language,
                                        self._options)
        if streams(engine):
            self._wait_s = FIRST_SOUND_S
            said = await engine.internal_async_stream_tts_audio(
                tts.TTSAudioRequest(language, options, self._text.read()))
            return said.extension, said.data_gen
        message = "".join([part async for part in self._text.read()])
        ask = getattr(engine, "async_internal_get_tts_audio", None) \
            or getattr(engine, "internal_async_get_tts_audio", None) \
            or engine.async_get_tts_audio
        extension, data = await ask(message, language, options)

        async def once():
            if data:
                yield data

        return extension, once()

    async def started(self) -> str:
        """The extension, once there is sound. Raises where there is none."""
        whole = self._hass.async_create_background_task(
            self._text.whole.wait(), "brain_voice_whole")
        try:
            await asyncio.wait({self._started, whole},
                               return_when=asyncio.FIRST_COMPLETED)
            if not self._started.done():
                await asyncio.wait({self._started}, timeout=self._wait_s)
            if not self._started.done():
                raise HomeAssistantError("it did not answer in time")
            return self._started.result()
        except BaseException:
            self.stop()
            raise
        finally:
            whole.cancel()

    async def sound(self):
        try:
            while (chunk := await self._sound.get()) is not None:
                if isinstance(chunk, Exception):
                    raise chunk
                yield chunk
        finally:
            self.stop()

    def stop(self) -> None:
        self._task.cancel()
        if self._started.done() and not self._started.cancelled():
            self._started.exception()  # read, or asyncio logs it as lost


def streams(engine) -> bool:
    ask = getattr(engine, "async_supports_streaming_input", None)
    return bool(ask and ask())


def language_for(hass, engine, language: str) -> str | None:
    """`language` as this engine writes it, or None where it has none like
    it: one engine says "en" and another "en_US"."""
    ours = list(engine.supported_languages or [])
    if language in ours:
        return language
    found = language_util.matches(language, ours, hass.config.country)
    return found[0] if found else None


def options_for(hass, engine, language: str, options: dict) -> tuple[str, dict]:
    """The language and options for one engine: its own defaults, and what
    was asked for where it has such an option."""
    spoken = language_for(hass, engine, language)
    if spoken is None:
        raise HomeAssistantError(
            f"it does not speak {language}")
    takes = engine.supported_options or []
    return spoken, {**(engine.default_options or {}),
                    **{k: v for k, v in options.items() if k in takes}}


class _Marker(ExtraStoredData):
    def __init__(self, mark: str) -> None:
        self._mark = mark

    def as_dict(self) -> dict:
        return {"mark": self._mark}


class BackedVoice(tts.TextToSpeechEntity):
    """The pipeline's own engine, and another when that one cannot speak."""

    _attr_icon = "mdi:account-voice"

    def __init__(self, pipeline: str, row: dict) -> None:
        self._row = row
        self._attr_unique_id = f"voice_backup_{pipeline}"
        self._attr_name = f"{row.get('name') or 'Assist'} voice with backup"
        # Changed by every reply the backup spoke. Home Assistant keeps what
        # was said and plays it again for the same words, and a reply kept
        # from the backup would be played long after the first is back.
        self._mark = ""
        self._since = 0.0
        self._why = ""

    # -- what the two of them are ----------------------------------------

    def _engine(self, which: str) -> str:
        return voice_backup.engine_now(self.hass, self._row.get(which) or "")

    def _called(self, which: str) -> str:
        return voice_backup.called(self.hass, self._row, which)

    @property
    def _first(self):
        return tts.get_engine_instance(self.hass, self._engine("first"))

    @property
    def supported_languages(self) -> list[str]:
        """The first engine's. What they were when this was switched on while
        it is not there, or the pipeline would refuse before it asked."""
        first = self._first
        return list((first.supported_languages if first else None)
                    or self._row.get("languages") or [])

    @property
    def default_language(self) -> str:
        first = self._first
        return (first.default_language if first else None) \
            or (self._row.get("languages") or ["en"])[0]

    @property
    def supported_options(self) -> list[str]:
        """The first engine's, less the wishes for a format: the two may
        differ there, and Home Assistant converts what it gets."""
        first = self._first
        takes = (first.supported_options if first else None) \
            or self._row.get("options") or ["voice"]
        return [o for o in takes if not str(o).startswith("preferred_")]

    @property
    def default_options(self) -> dict:
        """Nothing an engine reads: what Home Assistant's kept recordings
        depend on beside the words (which engines, their settings, `_mark`)."""
        first = self._first
        basis = json.dumps([
            self._engine("first"), self._engine("second"), self._mark,
            dict((first.default_options if first else None) or {}),
        ], sort_keys=True, default=str)
        return {KEY: hashlib.sha1(basis.encode()).hexdigest()[:16]}

    @callback
    def async_get_supported_voices(self, language: str):
        first = self._first
        return first.async_get_supported_voices(language) if first else None

    @callback
    def async_supports_streaming_input(self) -> bool:
        engine = self._first or tts.get_engine_instance(
            self.hass, self._engine("second"))
        return streams(engine)

    @property
    def extra_state_attributes(self) -> dict:
        first, second = self._engine("first"), self._engine("second")
        return {"first": first, "backup": second,
                "speaking_with": second if self._since else first,
                **({"backup_since": int(self._since), "backup_why": self._why}
                   if self._since else {})}

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return _Marker(self._mark)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        kept = await self.async_get_last_extra_data()
        self._mark = str((kept.as_dict() if kept else {}).get("mark") or "")

    # -- speaking ---------------------------------------------------------

    async def _speak(self, source, language: str, options: dict):
        """(extension, sound) from the first engine that has some."""
        text = _Text(self.hass, source)
        options = {k: v for k, v in options.items() if k != KEY}
        failed = None
        try:
            for which in ("first", "second"):
                engine = self._engine(which)
                # A voice is one engine's own: the backup speaks with its own.
                wants = options if which == "first" else {
                    k: v for k, v in options.items() if k != "voice"}
                one = _Try(self.hass, engine, language, wants, text)
                try:
                    extension = await one.started()
                except Exception as err:  # noqa: BLE001 — the next one speaks
                    if failed is not None:
                        raise HomeAssistantError(
                            f"Neither voice could speak. {self._called('first')}: "
                            f"{failed}. {self._called(which)}: {err}") from err
                    failed = err
                    continue
                self._spoke(which, failed)
                return extension, self._sound(one, text)
        except BaseException:
            text.close()
            raise
        raise HomeAssistantError("no voice")  # not reached: the second raises

    @staticmethod
    async def _sound(one: _Try, text: _Text):
        try:
            async for chunk in one.sound():
                yield chunk
        finally:
            text.close()

    def _spoke(self, which: str, failed) -> None:
        if which == "second":
            self._mark = str(time.time_ns())
            if not self._since:
                self._since = time.time()
                _LOGGER.warning(
                    "%s could not speak (%s), so %s did. The first is asked "
                    "again every time", self._called("first"), failed,
                    self._called("second"))
            self._why = str(failed)[:200]
        elif self._since:
            _LOGGER.info("%s speaks again", self._engine("first"))
            self._since, self._why = 0.0, ""
        self.async_write_ha_state()

    async def async_stream_tts_audio(self, request):
        """Speech for words that may still be on their way."""
        return tts.TTSAudioResponse(*await self._speak(
            request.message_gen, request.language, request.options))

    async def async_get_tts_audio(self, message: str, language: str,
                                  options: dict | None = None):
        """Speech for words that are all there, whole."""
        async def words():
            yield message

        extension, sound = await self._speak(words(), language, options or {})
        return extension, b"".join([chunk async for chunk in sound])
