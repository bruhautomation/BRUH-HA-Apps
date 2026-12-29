"""One open line to Home Assistant: how things are, as they change, and what
to do with them.

`house.py` asks a question and hangs up. A screen of room controls needs the
answer to a finger in a few milliseconds, so this keeps the connection. It
signs in as the app's own user, like everything else here."""
from __future__ import annotations

import asyncio
import logging

import aiohttp

from house import House, HouseError

_LOG = logging.getLogger("cast.line")


class Line:
    def __init__(self, house: House, changed) -> None:
        self.house, self._changed = house, changed     # changed(set of entity ids), or None for all
        self.states: dict[str, dict] = {}              # entity id -> {"s": state, "a": attributes}
        self.up = False
        self._wanted: frozenset[str] = frozenset()
        self._again = asyncio.Event()
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._asked: dict[int, asyncio.Future] = {}
        self._number = self._stream = 0

    def watch(self, entities) -> None:
        wanted = frozenset(entities)
        if wanted != self._wanted:
            self._wanted = wanted
            self._again.set()

    async def run(self) -> None:
        wait = 1.0
        while True:
            if not self._wanted or not self.house.token:
                self._again.clear()
                try:
                    await asyncio.wait_for(self._again.wait(), 5)
                except asyncio.TimeoutError:
                    pass
                continue
            try:
                await self._once()
                wait = 1.0
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, TypeError, ValueError, HouseError) as err:
                _LOG.info("The line to Home Assistant closed: %s", err or type(err).__name__)
                wait = 1.0 if self.up else min(wait * 2, 30)
            finally:
                self._ws = None
                for asked in self._asked.values():
                    if not asked.done():
                        asked.set_exception(HouseError("Home Assistant did not answer."))
                self._asked.clear()
                if self.up:
                    self.up = False
                    self._changed(None)
            await asyncio.sleep(wait)

    async def _once(self) -> None:
        async with self.house.session.ws_connect(
                f"ws{self.house.url[4:]}/api/websocket", ssl=False, max_msg_size=32 << 20, heartbeat=20) as ws:
            async with asyncio.timeout(10):
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": self.house.token})
                if (await ws.receive_json()).get("type") != "auth_ok":
                    self.house.refused = True
                    raise HouseError("Home Assistant no longer accepts BRUH Cast's sign-in.")
            self._ws, self._number = ws, 0
            reader = asyncio.create_task(self._read(ws))
            try:
                watching = 0
                while not reader.done():
                    self._again.clear()
                    wanted = self._wanted
                    if watching:
                        await self.ask("unsubscribe_events", subscription=watching)
                    self.states = {}
                    if not wanted:
                        return
                    watching = self._number + 1
                    self._stream = watching
                    await self.ask("subscribe_entities", entity_ids=sorted(wanted))
                    again = asyncio.create_task(self._again.wait())
                    await asyncio.wait({reader, again}, return_when=asyncio.FIRST_COMPLETED)
                    again.cancel()
                await reader
            finally:
                reader.cancel()

    async def _read(self, ws) -> None:
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                continue
            said = message.json()
            if said.get("type") == "result":
                asked = self._asked.pop(said.get("id"), None)
                if asked and not asked.done():
                    if said.get("success"):
                        asked.set_result(said.get("result"))
                    else:
                        why = (said.get("error") or {}).get("message") or "it gave no reason"
                        asked.set_exception(HouseError(f"Home Assistant refused: {why}"))
            elif said.get("type") == "event" and said.get("id") == self._stream:
                self._take(said.get("event") or {})
        raise HouseError("Home Assistant hung up.")

    def _take(self, event: dict) -> None:
        touched = set()
        for name, row in (event.get("a") or {}).items():
            self.states[name] = {"s": row.get("s"), "a": dict(row.get("a") or {})}
            touched.add(name)
        for name, change in (event.get("c") or {}).items():
            row = self.states.setdefault(name, {"s": None, "a": {}})
            more, less = change.get("+") or {}, change.get("-") or {}
            row["s"] = more.get("s", row["s"])
            row["a"].update(more.get("a") or {})
            for gone in less.get("a") or []:
                row["a"].pop(gone, None)
            touched.add(name)
        for name in event.get("r") or []:
            self.states.pop(name, None)
            touched.add(name)
        if not self.up:
            self.up = True
            self._changed(None)
        elif touched:
            self._changed(touched)

    async def ask(self, kind: str, **more):
        if self._ws is None:
            raise HouseError("Home Assistant is not connected.")
        self._number += 1
        answer = asyncio.get_running_loop().create_future()
        self._asked[self._number] = answer
        await self._ws.send_json({"id": self._number, "type": kind, **more})
        async with asyncio.timeout(15):
            return await answer

    async def call(self, action: str, entity: str, **data) -> None:
        domain, service = action.split(".")
        try:
            await self.ask("call_service", domain=domain, service=service, service_data=data,
                           target={"entity_id": entity})
        except (asyncio.TimeoutError, ConnectionError, aiohttp.ClientError) as err:
            raise HouseError("Home Assistant did not answer.") from err
