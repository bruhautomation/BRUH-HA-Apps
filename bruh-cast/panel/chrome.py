"""The one browser every screen's page runs in, driven over a pipe.

The DevTools protocol goes over two pipes the browser inherits, never a
port: a port on loopback is one more thing a page could try to reach. The
browser runs as its own user, so a page that broke out of it could read
neither /data nor the tokens in /config.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import os
import shutil
import tempfile

_LOG = logging.getLogger("cast.chrome")

ANSWER_S = 15            # a tab that takes longer than this to answer is stuck
MESSAGE_MAX = 64 << 20   # a picture of a large page, in base64
FLAGS = (
    "--headless", "--remote-debugging-pipe", "--no-sandbox", "--disable-gpu",
    "--disable-dev-shm-usage", "--hide-scrollbars", "--mute-audio",
    "--no-first-run", "--no-default-browser-check", "--disable-extensions",
    # Chromium's own built-in ones, a process each.
    "--disable-component-extensions-with-background-pages",
    "--disable-background-networking", "--disable-component-update",
    "--disable-sync", "--disable-default-apps", "--disable-breakpad",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows", "--password-store=basic",
    "--disable-features=Translate,MediaRouter,OptimizationHints,SpareRendererForSitePerProcess",
    # Home Assistant with a certificate of its own is still this house's.
    "--ignore-certificate-errors",
)


class ChromeError(Exception):
    """The browser refused, or did not answer."""


def find() -> str:
    for name in (os.environ.get("CAST_CHROME", ""), "chromium", "chromium-browser", "google-chrome"):
        path = shutil.which(name) if name else None
        if path:
            return path
    raise ChromeError("There is no Chromium to run.")


class Chrome:
    def __init__(self, user: str = "") -> None:
        self.user = user
        self.process = None
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future] = {}
        self._tabs: dict[str, "Tab"] = {}        # by session id
        self._contexts: dict[str, str] = {}      # browser context: its one tab
        self._writer = None
        self._reading = None
        self._profile = ""
        self._starting = asyncio.Lock()

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.returncode is None

    async def ensure(self) -> None:
        """Started if it is not, and again after it died."""
        async with self._starting:
            if not self.running:
                await self._start()

    async def _start(self) -> None:
        await self.stop()
        self._profile = tempfile.mkdtemp(prefix="cast-chrome-")
        extra = {}
        if self.user and os.geteuid() == 0:
            shutil.chown(self._profile, self.user, self.user)
            extra = {"user": self.user, "group": self.user, "extra_groups": []}
        to_chrome, ours_out = os.pipe()
        ours_in, from_chrome = os.pipe()

        def fds() -> None:
            # DevTools reads from 3 and writes to 4. Moved high first: either
            # pipe may already be sitting on one of those numbers.
            a, b = os.dup(to_chrome), os.dup(from_chrome)
            while a in (3, 4) or b in (3, 4):
                a, b = os.dup(a), os.dup(b)
            os.dup2(a, 3)
            os.dup2(b, 4)

        # Nothing of this program's environment goes along: the Supervisor's
        # token is in it.
        env = {"HOME": self._profile, "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "LANG": "C.UTF-8", "TZ": os.environ.get("TZ", "")}
        try:
            self.process = await asyncio.create_subprocess_exec(
                find(), *FLAGS, f"--user-data-dir={self._profile}", "about:blank",
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL, env=env, cwd=self._profile,
                pass_fds=(3, 4), preexec_fn=fds, start_new_session=True, **extra)
        finally:
            os.close(to_chrome)
            os.close(from_chrome)
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader(limit=MESSAGE_MAX)
        await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader),
                                     os.fdopen(ours_in, "rb", 0))
        transport, protocol = await loop.connect_write_pipe(
            asyncio.streams.FlowControlMixin, os.fdopen(ours_out, "wb", 0))
        self._writer = asyncio.StreamWriter(transport, protocol, None, loop)
        self._reading = asyncio.create_task(self._read(reader))
        version = await self.send("Browser.getVersion")
        await self.send("Target.setDiscoverTargets", {"discover": True})
        _LOG.info("Browser ready: %s", version.get("product", "Chromium"))

    async def stop(self) -> None:
        if self._reading:
            self._reading.cancel()
            self._reading = None
        if self.running:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        if self._writer:
            self._writer.close()
            self._writer = None
        self._lost()
        if self._profile:
            shutil.rmtree(self._profile, ignore_errors=True)
            self._profile = ""

    def _lost(self) -> None:
        for future in self._waiting.values():
            if not future.done():
                future.set_exception(ChromeError("The browser stopped."))
        self._waiting.clear()
        tabs, self._tabs = list(self._tabs.values()), {}
        self._contexts.clear()
        for tab in tabs:
            tab.gone()

    async def _read(self, reader: asyncio.StreamReader) -> None:
        try:
            while True:
                message = json.loads((await reader.readuntil(b"\0"))[:-1])
                self._take(message)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError, ValueError) as err:
            _LOG.warning("The browser stopped answering (%s); it starts again when a screen needs it",
                         type(err).__name__)
            if self.running:
                self.process.kill()
            self._lost()

    def _take(self, message: dict) -> None:
        if "id" in message:
            future = self._waiting.pop(message["id"], None)
            if future and not future.done():
                if "error" in message:
                    future.set_exception(ChromeError(message["error"].get("message", "refused")))
                else:
                    future.set_result(message.get("result", {}))
            return
        method, params = message.get("method", ""), message.get("params", {})
        tab = self._tabs.get(message.get("sessionId", ""))
        if tab:
            tab.event(method, params)
        elif method == "Target.targetCreated":
            info = params.get("targetInfo", {})
            own = self._contexts.get(info.get("browserContextId", ""))
            # Any other page in a screen's context is a window its page opened.
            if own is not None and info.get("type") == "page" and info.get("targetId") != own and own:
                self.soon("Target.closeTarget", {"targetId": info["targetId"]})
        elif method in ("Target.targetCrashed", "Target.detachedFromTarget", "Target.targetDestroyed"):
            for sid, tab in list(self._tabs.items()):
                if params.get("targetId") == tab.target or params.get("sessionId") == sid:
                    self._tabs.pop(sid, None)
                    tab.gone()

    async def send(self, method: str, params: dict | None = None, session: str = "",
                   timeout: float = ANSWER_S) -> dict:
        if not self._writer:
            raise ChromeError("The browser is not running.")
        number = next(self._ids)
        future = asyncio.get_running_loop().create_future()
        self._waiting[number] = future
        message = {"id": number, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        try:
            self._writer.write(json.dumps(message).encode() + b"\0")
            return await asyncio.wait_for(future, timeout)
        except asyncio.TimeoutError as err:
            raise ChromeError(f"The page did not answer ({method}).") from err
        finally:
            self._waiting.pop(number, None)

    def soon(self, method: str, params: dict, session: str = "") -> None:
        """Sent without waiting; what it says back is not needed."""
        async def run() -> None:
            try:
                await self.send(method, params, session)
            except (ChromeError, OSError):
                pass
        asyncio.create_task(run())

    async def open(self) -> "Tab":
        """A new empty tab in a context of its own: each screen has its own
        cookies and storage, so a card that remembers a browser remembers
        that screen."""
        await self.ensure()
        context = (await self.send("Target.createBrowserContext",
                                   {"disposeOnDetach": True}))["browserContextId"]
        self._contexts[context] = ""
        try:
            target = (await self.send("Target.createTarget", {
                "url": "about:blank", "browserContextId": context, "newWindow": True}))["targetId"]
            self._contexts[context] = target
            session = (await self.send("Target.attachToTarget",
                                       {"targetId": target, "flatten": True}))["sessionId"]
        except ChromeError:
            self._contexts.pop(context, None)
            self.soon("Target.disposeBrowserContext", {"browserContextId": context})
            raise
        tab = Tab(self, context, target, session)
        self._tabs[session] = tab
        await tab.send("Browser.setDownloadBehavior",
                       {"behavior": "deny", "browserContextId": context}, whole=True)
        return tab

    async def close(self, tab: "Tab") -> None:
        self._tabs.pop(tab.session, None)
        self._contexts.pop(tab.context, None)
        tab.gone()
        try:
            await self.send("Target.disposeBrowserContext", {"browserContextId": tab.context})
        except ChromeError:
            pass


STEADY_S = 0.3       # a finger that has not set off by then is resting


class Tab:
    """One page. `on` holds who hears each event; `closed` is set when the
    page is gone, however it went."""

    def __init__(self, chrome: Chrome, context: str, target: str, session: str) -> None:
        self.chrome, self.context, self.target, self.session = chrome, context, target, session
        self.on: dict[str, object] = {}
        self.closed = asyncio.Event()
        self._camera = asyncio.Lock()
        self._steady = asyncio.Event()
        self._steady.set()

    def event(self, method: str, params: dict) -> None:
        if method == "Inspector.targetCrashed":
            self.gone()
        hear = self.on.get(method)
        if hear:
            hear(params)

    def gone(self) -> None:
        self.closed.set()

    async def send(self, method: str, params: dict | None = None, whole: bool = False,
                   timeout: float = ANSWER_S) -> dict:
        return await self.chrome.send(method, params, "" if whole else self.session, timeout)

    # While the browser takes a picture of a zoomed page, a finger on that page
    # is not where it was: the way it sets off is misread, and a slider or a
    # sideways swipe never starts. So the two wait for each other.

    async def shot(self, params: dict) -> dict:
        while True:
            await self._steady.wait()
            async with self._camera:
                if self._steady.is_set():
                    return await self.send("Page.captureScreenshot", params)

    async def press(self, params: dict, timeout: float) -> None:
        """A finger comes down. No picture until `steady`, or a moment later."""
        async with self._camera:
            self._steady.clear()
            asyncio.get_running_loop().call_later(STEADY_S, self.steady)
            await self.send("Input.dispatchTouchEvent", params, timeout=timeout)

    def steady(self) -> None:
        self._steady.set()

    async def evaluate(self, expression: str, timeout: float = ANSWER_S):
        out = await self.send("Runtime.evaluate", {"expression": expression, "returnByValue": True},
                              timeout=timeout)
        if "exceptionDetails" in out:
            raise ChromeError("A script on the page failed.")
        return out.get("result", {}).get("value")
