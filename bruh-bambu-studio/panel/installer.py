"""Download Bambu Studio and unpack it into /data.

Bambu Lab publishes Linux builds as an AppImage on each GitHub release,
one built on Ubuntu 22.04 and one on 24.04. This container is Debian
bookworm, whose glibc is newer than 22.04's and older than 24.04's, so the
22.04 build is the one that runs — picked by name, not by "the first
AppImage in the list", which is a coin flip between a working slicer and
one that dies on a missing symbol.

The AppImage is EXTRACTED (`--appimage-extract`), never run as itself: an
AppImage normally mounts its own squashfs with FUSE, and a container that
could mount a filesystem is a container that has given up on its sandbox
(apparmor.txt denies `mount` outright).

Everything happens in a background thread with a state the panel polls,
because the download is 200+ MB and a request that waits for it is a
request ingress cuts off half-way.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import bambu_atomic

log = logging.getLogger("bruh_bambu.installer")

DATA = Path(os.environ.get("BAMBU_DATA", "/data"))
INSTALL_ROOT = DATA / "bambu-studio"
MARKER = INSTALL_ROOT / "installed.json"
API = "https://api.github.com/repos/bambulab/BambuStudio/releases"
ASSET = re.compile(r"ubuntu[-_]?22\.04.*\.AppImage$", re.IGNORECASE)
TAG = re.compile(r"^v?\d+(\.\d+){1,4}$")
TIMEOUT = 60
UA = "BRUH-Bambu-Studio (Home Assistant add-on)"

STATE: dict = {"phase": "idle", "progress": None, "version": None,
               "error": "", "started": None, "changed": None}
_LOCK = threading.Lock()


def installed() -> dict | None:
    """The unpacked install, if its launcher is really there."""
    data = bambu_atomic.read_json(MARKER, None)
    if not isinstance(data, dict):
        return None
    apprun = Path(str(data.get("apprun") or ""))
    return data if apprun.is_file() else None


def pick_asset(release: dict) -> dict | None:
    for asset in release.get("assets") or []:
        if isinstance(asset, dict) and ASSET.search(str(asset.get("name") or "")):
            return asset
    return None


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": UA})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode())


def resolve(version: str, url: str = "") -> tuple[str, str]:
    """(version label, download url) for what the options ask for."""
    if url:
        if not url.startswith("https://"):
            raise ValueError("The AppImage link must be an https:// URL.")
        label = re.search(r"v?\d+\.\d+\.\d+\.\d+", url)
        return (label.group(0) if label else "custom"), url
    version = (version or "latest").strip()
    if version == "latest":
        release = _get_json(f"{API}/latest")
    elif TAG.match(version):
        tag = version if version.startswith("v") else f"v{version}"
        release = _get_json(f"{API}/tags/{tag}")
    else:
        raise ValueError(f"{version!r} is not a release tag (for example v02.08.02.61).")
    asset = pick_asset(release)
    if asset is None:
        raise LookupError(
            f"Bambu Studio {release.get('tag_name')} has no Ubuntu 22.04 AppImage "
            f"to download. Pin an older version, or give a link in appimage_url.")
    return str(release.get("tag_name") or version), str(asset["browser_download_url"])


def _download(url: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response, open(dest, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            out.write(block)
            done += len(block)
            STATE["progress"] = round(done / total * 100) if total else None


def _extract(appimage: Path, target: Path) -> Path:
    """Unpack into `target`/squashfs-root, and return its AppRun."""
    appimage.chmod(0o755)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    result = subprocess.run([str(appimage), "--appimage-extract"], cwd=target,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            timeout=900, check=False,
                            env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "0"})
    apprun = target / "squashfs-root" / "AppRun"
    if result.returncode != 0 or not apprun.exists():
        tail = result.stderr.decode(errors="replace").strip().splitlines()[-1:]
        raise RuntimeError("Unpacking the AppImage failed"
                           + (f": {tail[0]}" if tail else "."))
    return apprun


def pinned() -> bool:
    """Whether the options name one Bambu Studio rather than the newest."""
    return bool(os.environ.get("BAMBU_APPIMAGE_URL")
                or os.environ.get("BAMBU_STUDIO_VERSION", "latest").strip() not in ("", "latest"))


def wanted(version: str, url: str = "") -> bool:
    """Whether the options ask for another Bambu Studio than the one here.

    "latest" is what was newest when it was downloaded: a new release is
    fetched when somebody asks for it, never by a restart."""
    current = installed()
    if current is None:
        return True
    if url:
        return current.get("url") != url
    version = (version or "latest").strip()
    return version != "latest" and str(current.get("version") or "").lstrip("v") != version.lstrip("v")


def tidy() -> None:
    """At start: remove what a download or an unpacking that was cut off left."""
    for path in [*INSTALL_ROOT.glob(".download-*.AppImage"), *INSTALL_ROOT.glob(".unpack-*")]:
        _drop(path)


def _drop(path: Path) -> None:
    try:
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Could not remove %s: %s", path, exc)


def install(version: str = "latest", url: str = "", *, force: bool = False) -> bool:
    """Blocking: resolve, download, unpack, record. Updates STATE throughout.
    True when another Bambu Studio is installed now than before."""
    STATE.update(phase="resolving", progress=None, error="", started=time.time(), changed=None)
    scratch = INSTALL_ROOT / f".download-{os.getpid()}.AppImage"
    half = INSTALL_ROOT / f".unpack-{os.getpid()}"
    try:
        label, link = resolve(version, url)
        current = installed()
        if current and current.get("version") == label and not force and (
                not url or current.get("url") == link):
            STATE.update(phase="ready", version=label, changed=False)
            return False
        STATE.update(phase="downloading", version=label)
        INSTALL_ROOT.mkdir(parents=True, exist_ok=True)
        _download(link, scratch)
        STATE.update(phase="extracting", progress=None)
        # Unpacked beside the one in use, and put in its place once whole.
        target = INSTALL_ROOT / re.sub(r"[^A-Za-z0-9._-]", "_", label)
        inside = _extract(scratch, half).relative_to(half)
        shutil.rmtree(target, ignore_errors=True)
        half.rename(target)
        previous = current.get("dir") if current else None
        bambu_atomic.write_json(MARKER, {"version": label, "url": link,
                                         "dir": str(target),
                                         "apprun": str(target / inside),
                                         "installed_at": int(time.time())})
        if previous and previous != str(target):
            shutil.rmtree(previous, ignore_errors=True)
        STATE.update(phase="ready", progress=100, changed=True)
        return True
    except (OSError, ValueError, LookupError, RuntimeError,
            subprocess.SubprocessError, urllib.error.URLError) as exc:
        STATE.update(phase="failed", error=str(exc))
        if installed():
            STATE["error"] += " The version already installed is still in use."
        return False
    finally:
        # 200 MB, and of no use to the next attempt.
        _drop(scratch)
        _drop(half)


def start_install(version: str, url: str, *, force: bool = False,
                  after=None) -> bool:
    """Run `install` on a thread; False if one is already running. `after`
    runs only when another Bambu Studio was installed."""
    with _LOCK:
        if STATE["phase"] in ("resolving", "downloading", "extracting"):
            return False
        STATE["phase"] = "resolving"

    def _run():
        if install(version, url, force=force) and after:
            after()

    threading.Thread(target=_run, name="bambu-install", daemon=True).start()
    return True


def apprun() -> Path | None:
    data = installed()
    return Path(data["apprun"]) if data else None


_NOT_FOUND = re.compile(r"^\s*(\S+)\s+=>\s+not found\s*$")
_MISSING_CACHE: dict = {}


def missing_libraries(run: Path | None = None) -> list[str] | None:
    """The system libraries Bambu Studio needs that this image lacks.

    The AppImage carries only Bambu Studio's own `.so` files; WebKitGTK,
    GTK and GStreamer come from the image, and a release that moves to a
    newer one (2.x went from webkit2gtk-4.0 to 4.1) fails on its first line
    with a loader error. `ldd` over the binary and its bundled libraries
    names every gap at once, so the panel can say which instead of
    restarting a slicer that cannot start. None is "could not look", which
    never blocks a launch: [] and None are different answers.
    """
    run = run or apprun()
    if run is None:
        return None
    bindir = run.parent / "bin"
    if not bindir.is_dir():
        return None
    try:
        key = (str(bindir), bindir.stat().st_mtime_ns)
    except OSError:
        return None
    if key in _MISSING_CACHE:
        return _MISSING_CACHE[key]
    targets = [p for p in sorted(bindir.iterdir())
               if p.is_file() and (p.name.startswith("bambu-studio") or ".so" in p.name)]
    missing: set[str] = set()
    env = {**os.environ, "LD_LIBRARY_PATH": str(bindir)}
    try:
        for target in targets:
            result = subprocess.run(["ldd", str(target)], env=env, capture_output=True,
                                    timeout=30, check=False)
            for line in result.stdout.decode(errors="replace").splitlines():
                match = _NOT_FOUND.match(line)
                if match:
                    missing.add(match.group(1))
    except (OSError, subprocess.SubprocessError):
        return None
    _MISSING_CACHE[key] = sorted(missing)
    return _MISSING_CACHE[key]


def resources() -> Path | None:
    run = apprun()
    if run is None:
        return None
    for candidate in (run.parent / "resources", run.parent / "usr" / "share" / "BambuStudio"):
        if candidate.is_dir():
            return candidate
    return None
