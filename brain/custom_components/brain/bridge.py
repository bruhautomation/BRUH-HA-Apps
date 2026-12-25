"""File-based bridge for communicating with the brAIn add-on.

The add-on and this integration share /config/.brain/ for IPC:
  - requests/   : conversation requests  (integration -> add-on)
  - responses/  : conversation responses  (add-on -> integration)
  - tasks/      : automation task requests (integration -> add-on)
  - task_results/: automation task results (add-on -> integration)
  - sessions/   : conversation_id -> Claude session uuid (written by add-on)

Request/response files are named by a per-request unique id (NOT the
conversation_id). Reusing the conversation_id as the filename caused a nasty
bug: a response written after the bridge stopped waiting (timeout, cancelled
voice pipeline) was consumed by the NEXT turn, leaving the conversation
permanently one answer behind.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid

from homeassistant.core import HomeAssistant

from .addon_address import async_host
from .const import (
    API_ENDPOINT_FILENAME,
    API_PORT,
    API_TOKEN_FILENAME,
    DEFAULT_TASK_TIMEOUT,
    DEFAULT_TIMEOUT,
    REQUESTS_DIR,
    RESPONSES_DIR,
    SESSIONS_DIR,
    SHARED_DIR,
    TASK_RESULTS_DIR,
    TASKS_DIR,
)

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = 0.1  # seconds — local stat() is cheap, keep responses snappy


# Maximum number of conversation turns (user+assistant pairs) to retain per
# session. Only used for the fallback history replay (when the add-on can't
# resume the Claude session); keep it small — replayed history is prepended
# as plain text to every request and slows time-to-first-token.
MAX_HISTORY_TURNS = 6

# Cap stored message length so one verbose answer doesn't bloat every
# subsequent request in the fallback replay path.
HISTORY_MSG_MAX_CHARS = 1500

# Evict the oldest conversation histories beyond this many sessions so the
# in-memory map doesn't grow forever (each voice session gets a fresh id).
MAX_TRACKED_CONVERSATIONS = 50


class _StreamBrokenError(RuntimeError):
    """The pool accepted the request but the stream failed afterwards —
    re-sending is NOT safe (the command may already be executing)."""


class BrainRunError(RuntimeError):
    """The add-on ran the request and it FAILED, in the add-on's own words.

    The text is the sentence a person should read — "Claude's saved login
    has expired…", "Claude timed out after 100s…" — and `code` is the
    closed word for which failure it was (`auth`, `timeout`, `empty`,
    `refused`, `partial`, …), written by the listener or the pool beside
    the text.

    It exists because until it did, no failure crossed into Home Assistant
    as a failure: the listener wrote `status: completed` over an expired
    login, the bridge never read the status, and the services handed the
    sentence back as `response` with `data: None` — so an automation that
    branched on `brain.ask`'s data read "nothing unusual" off a run that
    never happened, and an insight job pushed the login error to a phone
    as that morning's report. The bridge raises; whoever called it decides
    what a failure looks like on their surface (a service raises
    `HomeAssistantError` so the trace shows the sentence, the conversation
    agent sets an error response, an insight job records `error`).
    """

    def __init__(self, text: str, code: str = "error") -> None:
        super().__init__(text)
        self.text = str(text or "")
        self.code = str(code or "error")


class TaskUnansweredError(TimeoutError):
    """No result came back for a TASK, in the sentence a person should read.

    A `TimeoutError`, because callers tell one by its type. Raised for tasks
    only: a conversation goes down another channel and says nothing about
    what picks up tasks.
    """


# The file the task listener rewrites every 30 seconds, under the shared
# folder, and how old it may be (three of those) before nothing is listening.
TASK_LISTENER_MARK = os.path.join("cache", "automation_listener.json")
TASK_LISTENER_STALE_S = 90
NOBODY_TAKES_TASKS = (
    "Nothing in brAIn is picking up tasks, so there is no answer. Check that "
    "the brAIn add-on is running and that its “Automation tasks” option is on.")


# The listener's word for a task that ran to its end. Anything else in
# `status` is a failure; a result file with NO status is from a listener
# that predates the field and is read as completed, which is exactly what
# every result it ever wrote claimed.
TASK_COMPLETED = "completed"
# Beside a task's file in tasks/: "nobody is waiting, stop it" (the listener
# kills that task's CLI). Not `.json`, so the listener never takes it for a task.
TASK_CANCEL_SUFFIX = ".cancel"


class ClaudeBridge:
    """Handles file-based communication with the Claude Terminal add-on."""

    def __init__(self, hass: HomeAssistant, timeout: int = DEFAULT_TIMEOUT) -> None:
        self._hass = hass
        self._timeout = timeout
        self._base = hass.config.path(SHARED_DIR)
        # In-memory conversation history keyed by conversation_id
        self._conversation_history: dict[str, list[dict[str, str]]] = {}

    @property
    def requests_dir(self) -> str:
        return os.path.join(self._base, REQUESTS_DIR)

    @property
    def responses_dir(self) -> str:
        return os.path.join(self._base, RESPONSES_DIR)

    @property
    def tasks_dir(self) -> str:
        return os.path.join(self._base, TASKS_DIR)

    @property
    def task_results_dir(self) -> str:
        return os.path.join(self._base, TASK_RESULTS_DIR)

    @property
    def task_image_dir(self) -> str:
        """Where a task's pictures wait for the listener (its
        `TASK_IMAGE_DIR`, /config/.brain/task_images)."""
        return os.path.join(self._base, "task_images")

    @property
    def sessions_dir(self) -> str:
        return os.path.join(self._base, SESSIONS_DIR)

    @property
    def available(self) -> bool:
        """Return True if the shared directory exists (add-on is running)."""
        return os.path.isdir(self._base)

    async def async_send_conversation(
        self,
        text: str,
        conversation_id: str | None = None,
        timeout: int | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
        denied_services: list | None = None,
        access: str | None = None,
        context: dict | None = None,
        later: dict | None = None,
    ) -> str:
        """Send a conversation request and wait for the response.

        `later` (`conversation.answer_later`) lets the add-on answer a long
        request with a promise and tell the person when it is done. Without
        it the answer is the answer, however long it takes.

        Raises `BrainRunError` when the add-on says the turn failed, and
        `TimeoutError` when nothing came back in time — never returns a
        failure as if it were an answer.
        """
        conv_id = conversation_id or uuid.uuid4().hex
        # Unique per request so concurrent/stale files can never collide
        request_id = uuid.uuid4().hex
        timeout = timeout or self._timeout

        # Snapshot the history for this request; the shared list may gain
        # entries from concurrent turns while we await the response.
        history = list(self._conversation_history.get(conv_id, []))

        request: dict = {
            "id": request_id,
            "conversation_id": conv_id,
            "text": text,
            "type": "conversation",
            "ts": time.time(),
            "timeout": timeout,
            "conversation_history": history,
        }
        if system_prompt:
            request["system_prompt"] = system_prompt
        if model:
            request["model"] = model
        if denied_services:
            request["denied_services"] = denied_services
        if access:
            request["access"] = access
        if context:
            request["context"] = context
        if later is not None:
            request["later"] = later

        req_file = os.path.join(self.requests_dir, f"{request_id}.json")
        resp_file = os.path.join(self.responses_dir, f"{request_id}.json")

        # Write request file
        await self._hass.async_add_executor_job(
            self._write_json, req_file, request
        )

        _LOGGER.debug(
            "Conversation request %s written (conversation=%s, history: %d turns)",
            request_id,
            conv_id,
            len(history) // 2,
        )

        # Poll for response
        answer = await self._poll_for_result(resp_file, timeout)
        if answer.get("error"):
            # A failure is not an exchange worth replaying to the next turn.
            raise BrainRunError(answer["text"], answer["error"])
        response_text = answer["text"]

        self._append_history(conv_id, text, response_text)

        return response_text

    # ------------------------------------------------------------------
    # HTTP transport (3.0): streaming via the add-on's internal API, with
    # transparent fallback to the file protocol above.
    # ------------------------------------------------------------------

    async def async_api_config(self) -> tuple[str, str] | None:
        """Return (base_url, token) when the add-on publishes its API."""
        api = await self._hass.async_add_executor_job(self._read_api_config)
        if api is None:
            return None
        said, token = api
        host = await async_host(self._hass, said)
        return (f"http://{host}:{API_PORT}", token) if host else None

    def _read_api_config(self) -> tuple[str, str] | None:
        """(the host the add-on's file names, token) while its API is up."""
        try:
            with open(os.path.join(self._base, API_ENDPOINT_FILENAME)) as fh:
                endpoint = json.load(fh)
            with open(os.path.join(self._base, API_TOKEN_FILENAME)) as fh:
                token = fh.read().strip()
            host = endpoint.get("host")
            if host and token:
                return str(host), token
        except (OSError, ValueError, AttributeError):
            # No endpoint file, no token, or a half-written one all mean the same
            # thing: the pool's HTTP API is not up, so the caller uses file IPC.
            pass
        return None

    async def async_api_health(self) -> dict | None:
        """GET /health from the add-on API; None when unreachable."""
        api = await self.async_api_config()
        if not api:
            return None
        base_url, token = api
        try:
            import aiohttp
            from homeassistant.helpers.aiohttp_client import async_get_clientsession

            session = async_get_clientsession(self._hass)
            async with session.get(
                f"{base_url}/health",
                headers={"X-BRUH-Token": token},
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                if resp.status != 200:
                    return None
                return await resp.json()
        except Exception:  # noqa: BLE001 — any failure means "not healthy via HTTP"
            return None

    async def async_llm_tool(self, name: str, args: dict,
                             timeout: int = 45) -> dict:
        """One of brAIn's read-only measurements, from the add-on's API.

        For the LLM API other agents use (`llm_api.py`). Answers with the
        tool's own result, or ``{"error": ...}`` — a measurement that could
        not be fetched is a sentence the asking model can repeat, never an
        exception in somebody else's conversation.
        """
        api = await self.async_api_config()
        if not api:
            return {"error": ("brAIn's add-on API is not up (it runs with "
                              "the add-on's fast voice mode), so its "
                              "measurements cannot be read right now.")}
        base_url, token = api
        try:
            import aiohttp
            from homeassistant.helpers.aiohttp_client import async_get_clientsession

            session = async_get_clientsession(self._hass)
            async with session.post(
                f"{base_url}/llm/tool",
                json={"name": name, "args": args},
                headers={"X-BRUH-Token": token},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status != 200:
                    return {"error": f"brAIn's add-on answered HTTP {resp.status}"}
                payload = await resp.json()
        except Exception as exc:  # noqa: BLE001
            return {"error": f"brAIn's add-on did not answer: {exc}"}
        result = payload.get("result") if isinstance(payload, dict) else None
        return result if isinstance(result, dict) else {
            "error": "brAIn's add-on answered with nothing readable"}

    async def async_send_conversation_streaming(
        self,
        text: str,
        conversation_id: str | None = None,
        timeout: int | None = None,
        system_prompt: str | None = None,
        model: str | None = None,
        delta_listener=None,
        denied_services: list | None = None,
        access: str | None = None,
        context: dict | None = None,
        later: dict | None = None,
    ) -> str:
        """Send a conversation over HTTP/SSE when available (deltas pushed to
        delta_listener as they arrive), else fall back to the file protocol.

        A turn the add-on says failed raises `BrainRunError` on either
        transport, and so does a stream that broke after the pool accepted
        it — that one with code `partial`, because the command may already
        have run and the caller must not present the apology as an answer.
        """
        api = await self.async_api_config()
        if api:
            try:
                return await self._http_conversation(
                    api, text, conversation_id, timeout, system_prompt, model,
                    delta_listener, denied_services, access, context, later,
                )
            except BrainRunError:
                raise
            except _StreamBrokenError as exc:
                # The pool ACCEPTED the request before the stream broke — it
                # may already be executing the command, so re-sending could
                # run it twice. Report instead of retrying.
                _LOGGER.warning("Conversation stream broke mid-flight: %s", exc)
                raise BrainRunError(
                    "Sorry, the connection to Claude dropped mid-response. "
                    "The command may still have completed — check before retrying.",
                    "partial",
                ) from exc
            except Exception as exc:  # noqa: BLE001 — pre-acceptance: safe to retry
                _LOGGER.warning(
                    "HTTP transport unavailable (%s) — falling back to file IPC", exc
                )
        return await self.async_send_conversation(
            text,
            conversation_id=conversation_id,
            timeout=timeout,
            system_prompt=system_prompt,
            model=model,
            denied_services=denied_services,
            access=access,
            context=context,
            later=later,
        )

    async def _http_conversation(
        self, api, text, conversation_id, timeout, system_prompt, model,
        delta_listener, denied_services=None, access=None, context=None,
        later=None,
    ) -> str:
        import aiohttp
        from homeassistant.helpers.aiohttp_client import async_get_clientsession

        base_url, token = api
        conv_id = conversation_id or uuid.uuid4().hex
        timeout = timeout or self._timeout
        request: dict = {
            "id": uuid.uuid4().hex,
            "conversation_id": conv_id,
            "text": text,
            "type": "conversation",
            "ts": time.time(),
            "timeout": timeout,
            "conversation_history": list(self._conversation_history.get(conv_id, [])),
        }
        if system_prompt:
            request["system_prompt"] = system_prompt
        if model:
            request["model"] = model
        if denied_services:
            request["denied_services"] = denied_services
        if access:
            request["access"] = access
        if context:
            request["context"] = context
        if later is not None:
            request["later"] = later

        session = async_get_clientsession(self._hass)
        result_text: str | None = None
        result_error = ""
        accepted = False
        try:
            async with session.post(
                f"{base_url}/conversation",
                json=request,
                headers={"X-BRUH-Token": token},
                timeout=aiohttp.ClientTimeout(total=timeout + 10, sock_read=timeout + 10),
            ) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"API returned HTTP {resp.status}")
                # 200 means the pool claimed the request and is processing it
                accepted = True
                async for raw_line in resp.content:
                    line = raw_line.decode(errors="replace").strip()
                    if not line.startswith("data: "):
                        continue
                    try:
                        event = json.loads(line[6:])
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type")
                    if etype == "delta" and delta_listener is not None:
                        try:
                            delta_listener(event.get("text") or "")
                        except Exception:  # noqa: BLE001 — listener bugs can't kill the turn
                            _LOGGER.exception("delta listener failed")
                    elif etype == "result":
                        result_text = event.get("text") or ""
                        # The pool's word for a turn that failed, beside
                        # the sentence it wrote about it. Absent on every
                        # answer and on every pool that predates it.
                        result_error = str(event.get("error") or "")
                        break
                    elif etype == "error":
                        raise RuntimeError(event.get("message") or "stream error")
        except Exception as exc:
            if accepted:
                raise _StreamBrokenError(str(exc)) from exc
            raise

        if result_text is None:
            # `accepted` is necessarily True here: the only way out of the
            # block above without an exception is past the status check that
            # sets it. So a stream that ends with no result event is always
            # the broken-stream case, and always falls back to file IPC —
            # the `RuntimeError` this used to raise instead was unreachable.
            raise _StreamBrokenError("stream ended without a result event")
        if result_error:
            raise BrainRunError(result_text, result_error)
        self._append_history(conv_id, text, result_text)
        return result_text

    def _append_history(self, conv_id: str, user_text: str, response: str) -> None:
        """Record an exchange, trimming length and evicting old sessions.

        Mutates the shared list via setdefault so concurrent turns for the
        same conversation don't overwrite each other's exchanges.
        """
        history = self._conversation_history.setdefault(conv_id, [])
        history.append(
            {"role": "user", "content": user_text[:HISTORY_MSG_MAX_CHARS]}
        )
        history.append(
            {"role": "assistant", "content": response[:HISTORY_MSG_MAX_CHARS]}
        )
        # Trim in place to the most recent turns
        if len(history) > MAX_HISTORY_TURNS * 2:
            del history[: len(history) - MAX_HISTORY_TURNS * 2]

        # Evict the oldest conversations (dicts preserve insertion order)
        while len(self._conversation_history) > MAX_TRACKED_CONVERSATIONS:
            oldest = next(iter(self._conversation_history))
            if oldest == conv_id:
                break
            self._conversation_history.pop(oldest, None)

    async def async_clear_conversation(
        self, conversation_id: str | None = None
    ) -> None:
        """Clear the conversation history and Claude session for a session.

        If conversation_id is None, clears ALL sessions. Removes both the
        in-memory history (fallback replay) and the add-on's session mapping
        file so the assist listener starts a fresh Claude session instead of
        resuming the old one.
        """
        if conversation_id:
            self._conversation_history.pop(conversation_id, None)
        else:
            self._conversation_history.clear()

        await self._hass.async_add_executor_job(
            self._remove_session_files, self.sessions_dir, conversation_id
        )
        _LOGGER.info(
            "Cleared conversation history: %s", conversation_id or "ALL"
        )

    async def async_send_task(
        self,
        prompt: str,
        notify: bool = False,
        notify_entity: str | None = None,
        timeout: int | None = None,
        model: str | None = None,
        tools: str | None = None,
        schema: dict | None = None,
        memory: bool = False,
        scheduled: bool = False,
        cameras: bool = False,
        effort: str | None = None,
        unattended: bool = False,
    ) -> str:
        """Send an automation task and wait for the result's text."""
        answer = await self.async_send_task_full(
            prompt, notify=notify, notify_entity=notify_entity,
            timeout=timeout, model=model, tools=tools, schema=schema,
            memory=memory, scheduled=scheduled, cameras=cameras, effort=effort,
            unattended=unattended)
        return answer["text"]

    async def async_send_task_full(
        self,
        prompt: str,
        notify: bool = False,
        notify_entity: str | None = None,
        timeout: int | None = None,
        model: str | None = None,
        tools: str | None = None,
        schema: dict | None = None,
        memory: bool = False,
        scheduled: bool = False,
        cameras: bool = False,
        effort: str | None = None,
        speaker: dict | None = None,
        session_id: str | None = None,
        thought: dict | None = None,
        stop_on_cancel: bool = False,
        player: str | None = None,
        images: list[str] | None = None,
        image_cameras: list[str] | None = None,
        unattended: bool = False,
        lean: bool = False,
    ) -> dict:
        """Send a task and wait for the whole result: ``{"text", "data"}``.

        `unattended` says nobody is waiting on this answer (an automation's
        call, an AI Task): the listener holds it to the account's usage-limit
        pause and answers "paused until …" without starting a run, where a
        task a person asked for still tries.

        `lean` says this is one question rather than a job: the listener
        gives a `read_only` run a short prompt of its own instead of
        /config/CLAUDE.md and Claude Code's own tools, so it costs what the
        question costs.

        `images` are pictures already written into the task image folder
        (`task_image_dir`); the listener hands them to the run as pictures
        and deletes them. `image_cameras` names the cameras any of them are
        frames of, which the listener asks the camera policy about first.

        `schema` is a JSON Schema the listener hands the CLI as
        `--json-schema`; the object the CLI validated comes back as
        `data`, and is `None` when the run carried no schema, the CLI was
        too old for the flag, or the reply did not validate — the text is
        still the text either way, so `brain.ask` never answers with
        nothing.

        `memory` asks the listener to put what brAIn knows about this
        house in front of the prompt — the panel's own retrieval, read by
        the listener, rather than a byte-cut of memory.md here. `scheduled`
        says nobody pressed anything: the listener holds such a task to
        the panel's pause switch and usage budget, the gate every other
        unattended run answers to.

        `session_id` resumes a CLI session the game's scopes (`minecraft`,
        `minecraft_trusted`) were answered in before: the Minecraft faculty
        keeps one per player. The result's `session_id` is the session the
        run ended in, for the next line to resume — and a session the CLI
        no longer holds is started fresh by the listener, never failed.

        `stop_on_cancel` says nobody wants this run once its waiter is
        cancelled: a cancel then leaves `tasks/<id>.cancel`, and the listener
        stops the CLI within seconds rather than letting it run out its
        window (the Minecraft faculty's stop and cancel; #672). Off, a
        cancelled waiter leaves the run to finish, which a half-made house
        change needs.

        Raises `BrainRunError` when the listener says the task failed —
        refused, timed out, signed out, produced nothing — and
        `TaskUnansweredError` when nothing came back at all.
        """
        task_id = uuid.uuid4().hex
        # Tasks default to a longer window than conversations — the add-on
        # listener allows up to BRAIN_AUTOMATION_TIMEOUT (300s default), and
        # waiting less than that orphans results we asked for.
        timeout = timeout or max(self._timeout, DEFAULT_TASK_TIMEOUT)

        task = {
            "id": task_id,
            "prompt": prompt,
            "notify": notify,
            "ts": time.time(),
            "timeout": timeout,
        }
        if notify_entity:
            task["notify_entity"] = notify_entity
        if model and model != "default":
            task["model"] = model
        # The CLI's --effort, written only when asked for (the Minecraft
        # faculty's own setting); the listener passes nothing it cannot name.
        if effort in ("low", "medium", "high", "xhigh", "max"):
            task["effort"] = effort
        # Written only when it narrows something. The listener reads a
        # missing key as `full`, which is what every task before this field
        # existed asked for and what BRight's director still writes, so the
        # default path puts the same JSON on disk it always did.
        if tools and tools != "full":
            task["tools"] = tools
        if isinstance(schema, dict) and schema:
            task["schema"] = schema
        # Both written only when true, for `tools`' reason: a task that asks
        # for neither puts the same JSON on disk it always did.
        if memory:
            task["memory"] = True
        if scheduled:
            task["scheduled"] = True
        if unattended:
            task["unattended"] = True
        if lean:
            task["lean"] = True
        # The snapshot tool on a narrow scope, which the listener otherwise
        # denies. Every frame is still asked of the panel's opt-in list and
        # daily count at the MCP server; this only lets the run ask.
        if cameras:
            task["cameras"] = True
        # Who asked, for a request a trusted grown-up typed in Minecraft's
        # chat (`minecraft_trusted`): the listener hands it to the action
        # gate, so a house change that waits for approval can be answered
        # back to them in the game. Plain names only; anything else is
        # dropped rather than carried.
        if isinstance(speaker, dict):
            who = {k: str(speaker.get(k) or "")[:40] for k in ("person", "player")}
            if re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", who["player"]) and who["person"]:
                task["speaker"] = who
        # Who a game run's steps are shown to, as thoughts (the Minecraft
        # companion's bubble): the player and the line's key ("talk" or a
        # job id). Plain names only; the listener hands them to the MCP
        # server, which shows each game tool the run calls as a step.
        if isinstance(thought, dict):
            to = str(thought.get("player") or "")
            key = str(thought.get("key") or "")
            if re.fullmatch(r"[A-Za-z0-9_.*]{1,17}", to) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,24}", key):
                task["thought"] = {"player": to, "key": key}
        # Whose line a game run is for (both game scopes): the account the
        # MCP server holds a skin change to on the guarded one. Plain names only.
        if isinstance(player, str) and re.fullmatch(r"[A-Za-z0-9_.]{1,17}", player):
            task["player"] = player
        # A CLI session uuid or nothing: it becomes an argv entry there.
        if isinstance(session_id, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", session_id):
            task["session_id"] = session_id

        task_file = os.path.join(self.tasks_dir, f"{task_id}.json")
        result_file = os.path.join(self.task_results_dir, f"{task_id}.json")
        # Pictures: full paths, each a plain file directly inside the task
        # image folder (the listener checks again, and reads nothing else).
        if images:
            root = os.path.realpath(self.task_image_dir)
            kept = [p for p in images if isinstance(p, str)
                    and os.path.dirname(os.path.realpath(p)) == root]
            if kept:
                task["images"] = kept[:4]
                cams = [c for c in (image_cameras or [])
                        if isinstance(c, str) and re.fullmatch(r"camera\.[a-z0-9_]+", c)]
                if cams:
                    task["image_cameras"] = sorted(set(cams))[:4]

        await self._hass.async_add_executor_job(
            self._write_json, task_file, task
        )

        _LOGGER.debug("Task %s written (timeout=%ds)", task_id, timeout)

        try:
            answer = await self._poll_for_result(result_file, timeout)
        except TimeoutError as exc:
            raise TaskUnansweredError(await self._hass.async_add_executor_job(
                self._why_unanswered, task_file, timeout)) from exc
        except asyncio.CancelledError:
            if stop_on_cancel:
                cancel_file = os.path.join(self.tasks_dir, f"{task_id}{TASK_CANCEL_SUFFIX}")
                # Shielded: the marker is written even if this is cancelled again.
                await asyncio.shield(self._hass.async_add_executor_job(
                    self._write_json, cancel_file, {"id": task_id, "ts": time.time()}))
            raise
        status = answer.get("status")
        if status and status != TASK_COMPLETED:
            raise BrainRunError(answer["text"], answer.get("error") or status)
        return answer

    def _why_unanswered(self, task_file: str, timeout: float) -> str:
        """Why a task got no answer: nothing takes tasks, or brAIn took this
        one and never answered. Only the first has to do with the option.

        The mark is aged by its file and never by the stamp inside it
        (`assist_health`'s rule). No mark is an add-on from before it, which
        says nothing; a task nobody claimed in its whole window says enough.
        """
        try:
            beat = os.path.getmtime(os.path.join(self._base, TASK_LISTENER_MARK))
        except OSError:
            beat = time.time()
        if (os.path.exists(task_file)
                or time.time() - beat > TASK_LISTENER_STALE_S):
            return NOBODY_TAKES_TASKS
        window = (f"{round(timeout)} seconds" if timeout < 120
                  else f"{round(timeout / 60)} minutes")
        return (f"brAIn is running, but it did not answer within {window}. "
                "The brAIn add-on log says what happened.")

    async def _poll_for_result(self, path: str, timeout: int) -> dict:
        """Poll for a result or response file and return the whole of it.

        One reader for both directories: a conversation's response and a
        task's result are the same shape (`text`, and beside it the
        `status`/`error` a failure carries), and a second reader is how one
        of them stopped reading the failure.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = await self._hass.async_add_executor_job(
                self._read_json_and_remove, path
            )
            if result is not None:
                return result
            await asyncio.sleep(POLL_INTERVAL)

        raise TimeoutError(
            f"No response within {timeout}s for {os.path.basename(path)}"
        )

    # ------------------------------------------------------------------
    # Synchronous filesystem helpers (run via executor)
    # ------------------------------------------------------------------

    @staticmethod
    def _write_json(path: str, data: dict) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)  # atomic on POSIX

    @classmethod
    def _read_json_and_remove(cls, path: str) -> dict | None:
        """A result file as ``{"text", "data", "status", "error"}``, deleted once read.

        `data` is the listener's `data` field when it wrote one — the
        object the CLI validated against the task's schema — and `None`
        otherwise. A corrupt file is a failure (`error: corrupt`), never
        an answer.
        """
        if not os.path.isfile(path):
            return None
        try:
            with open(path) as fh:
                data = json.load(fh)
        except json.JSONDecodeError as exc:
            _LOGGER.warning("Corrupt response file %s: %s", path, exc)
            try:
                os.remove(path)
            except OSError:
                # The retry loop is what this delete protects. If the file
                # will not go, the next pass reports the same corruption —
                # no worse than now.
                pass
            return {"text": "Error: received corrupt response from Claude Terminal.",
                    "data": None, "status": "failed", "error": "corrupt"}
        except OSError as exc:
            _LOGGER.warning("Failed to read response %s: %s", path, exc)
            return None
        try:
            os.remove(path)
        except OSError as exc:
            _LOGGER.warning("Could not remove response %s: %s", path, exc)
        if not isinstance(data, dict):
            return {"text": json.dumps(data), "data": None, "status": None,
                    "error": ""}
        structured = data.get("data")
        status = data.get("status")
        return {"text": data.get("text", data.get("result", json.dumps(data))),
                "data": structured if isinstance(structured, (dict, list)) else None,
                # `status` is the task listener's ("completed" | "failed");
                # `error` is the closed word either half writes beside a
                # failure. Both absent on everything an older add-on wrote,
                # which every caller reads as an answer.
                "status": status if isinstance(status, str) else None,
                "error": str(data.get("error") or ""),
                # The CLI session a resumable task (a conversation, a game
                # line) ended in, for the next one to pick up; "" for every
                # other task.
                "session_id": str(data.get("session_id") or "")}

    @staticmethod
    def _remove_session_files(sessions_dir: str, conversation_id: str | None) -> None:
        """Remove the add-on's Claude session mapping file(s).

        The id is whatever the caller of `brain.clear_conversation` wrote,
        and any signed-in user may call it, so it is never used as a path:
        it is reduced by the rule both listeners name the file with.
        """
        try:
            if conversation_id:
                name = "".join(
                    c for c in str(conversation_id) if c.isalnum() or c in "_-")
                if name:
                    os.remove(os.path.join(sessions_dir, name))
            else:
                for name in os.listdir(sessions_dir):
                    try:
                        os.remove(os.path.join(sessions_dir, name))
                    except OSError:
                        # Clearing a conversation is a courtesy; a session file that outlives
                        # it is resumed at most once more.
                        pass
        except OSError:
            # One unremovable session file must not stop the sweep clearing the rest.
            pass
