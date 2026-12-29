"""Slice with Bambu Studio's own command line.

The same binary the sidebar shows has a CLI (`--slice`, `--export-3mf`),
so a slice from Home Assistant or brAIn is a slice by the real slicer with
the real profiles, not an approximation of one. Two ways in, and the first
is the one that is always right:

* A Bambu PROJECT (.3mf saved from Bambu Studio) carries its printer,
  process and filament settings, so it slices exactly as it would in the
  GUI with nothing else named.
* A bare model (.stl, .step, .obj, or a .3mf from somewhere else) carries
  no settings, so the CLI has to be handed them: a machine, a process and
  filament profile, by the names Bambu Studio lists, looked up in the
  install's own `resources/profiles/BBL`. That works for the common case
  and is honest about the rest — a profile name that is not there is
  refused naming the near ones, never guessed.

The CLI wants a display even when it never draws (it initialises GTK), so
it runs against the same virtual screen as the GUI. A slice is minutes of
CPU, so it is a job: started, polled, never awaited by a request.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

import installer
import library
import store
from bambu import threemf
from design import profiles
from thumbs import BROKEN_ZIP

log = logging.getLogger("bruh_bambu.slicer")

TIMEOUT_S = 1800
# The command line gets a profile folder of its own. Sharing the window's
# meant two Bambu Studios reading and writing one BambuStudio.conf and one
# preset folder at once.
SLICE_HOME = Path(os.environ.get("BAMBU_SLICE_HOME", "/data/slicer-home"))
# What a slice of a part needs free before it runs beside the window; less,
# and the window is closed for the slice (studio.make_room) and reopened.
SLICE_MEMORY_MB = 1500
# Set by the panel: Studio.make_room, so a slice can ask for the memory.
MAKE_ROOM = None
# Set by the panel: a saved printer's id to the nozzle it reports.
NOZZLE_OF = None
MAX_JOBS = 30
JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()
# The CLI of each estimate running, by job id: a person's own slice or an
# update of Bambu Studio stops it (cancel_estimates), never waits beside it.
# Under _LOCK, as JOBS is: a slice is listed and the estimates stopped in one
# hold of it, and an estimate looks for a slice and is listed in one, so
# whichever comes second sees the other.
_ESTIMATES: dict[str, subprocess.Popen | str | None] = {}
INSTALLING = ("resolving", "downloading", "extracting")
WENT_FIRST = "A slice somebody started, or an update of Bambu Studio, went first."


# What the CLI's exit codes mean (src/libslic3r/Utils.hpp, the cli_errors
# table in src/BambuStudio.cpp), in words for somebody printing a part — every
# code in that table. The process exits with the negative code, which the
# shell reads as 256 + code.
EXIT_REASONS = {
    -1: "it could not set itself up to run (its folders or display)",
    -2: "it was handed settings it could not use together",
    -3: "an input file was not found",
    -4: "the files were handed over in the wrong order (a project file has to come first)",
    -5: "a printer, process or filament profile could not be read",
    -6: "the model file could not be read",
    -7: "the printer is not a filament printer it supports",
    -8: "it was asked to do something its command line cannot do",
    -9: "it could not copy the objects",
    -10: "it could not scale the part to fit the plate",
    -11: "it could not export an STL",
    -12: "it could not export an OBJ",
    -13: "it could not write the sliced file",
    -14: "it ran out of memory; a simpler model would help",
    -15: "the printer is not one it supports",
    -16: "the printer does not match the file",
    -17: "the process profile does not list this printer as compatible",
    -18: "the file carries a setting value it rejects",
    -19: "the file asks for a post-processing script, which it will not run here",
    -20: "the printer's bed is smaller than the profile's",
    -21: "it could not arrange the part on the plate",
    -22: "it could not turn the part to a good orientation",
    -23: "the printer's printable area or height was changed, which it does not allow",
    -24: "the file was made by a newer Bambu Studio than this one",
    -25: "the file uses a feature it does not support yet",
    -50: "nothing is fully on the plate",
    -51: "a slicing setting is wrong",
    -52: "part of the model is over the edge of the bed",
    -53: "it could not make a folder for its cache",
    -54: "it could not write its cache",
    -55: "its cache was not found",
    -56: "its cache could not be read",
    -57: "it could not load its cache",
    -58: "slicing took longer than it allows; a simpler model or thicker layers would help",
    -59: "the model has too many triangles; a simpler model would help",
    -60: "nothing was left to print after skipping objects",
    -61: "a filament does not suit the build plate",
    -62: "the filaments' temperatures are too far apart to print together",
    -63: "objects collide when printed one at a time",
    -64: "objects collide",
    -65: "a setting does not work with spiral vase mode",
    -66: "a filament could not be mapped to the printer",
    -67: "it will not print two TPU filaments together",
    -68: "a filament cannot be printed by the nozzle it was mapped to",
    -100: "slicing failed",
    -101: "the sliced paths collide (often the prime tower; moving it further in helps)",
    -102: "some of the print would be in an area this printer's nozzles cannot reach",
    -103: "a filament cannot print on the first layer of this plate",
    -104: "some of the print would be outside the printable area",
    -105: "some of the print would be where the printer checks for filament wrapping",
}

# What to change, for the codes whose cure is not in the words above. The
# CLI's own line (cli_error_lines) says which setting, where it names one.
EXIT_ADVICE = {
    -2: ("Nothing in the part needs changing; this is the add-on asking the slicer the "
         "wrong way. Open the part in Bambu Studio and slice it there, and report this "
         "with the slicer's words."),
    -5: "Update Bambu Studio under Settings, which brings its newest profiles.",
    -24: "Update Bambu Studio under Settings.",
}

# What the CLI's own message means, when it names the condition (the error
# lines in src/BambuStudio.cpp before each CLI_INVALID_PARAMS).
_INVALID_HINTS = (
    (("invalid plate", "plate id"), "it was asked for a plate the file does not have"),
    (("repetitions",), "copies were asked for in a way it does not take"),
    (("filament_id", "load_filaments", "uptodate_filaments", "filament config not loaded",
      "filament_colour"),
     "the filaments it was handed do not match the part's filaments"),
    (("nozzle manual", "filament_volume_map", "filament_nozzle_map"),
     "the filaments were not mapped to the printer's nozzles"),
    (("clone_objects", "loaded_filament_ids", "assemble"),
     "it was asked to copy or assemble objects in a way it does not take"),
    (("metadata_name",), "the file's extra metadata was handed over unpaired"),
    (("scale ratio",), "the part was scaled by a number it cannot use"),
)

# Lines the CLI writes that are not the reason: its own sign-off, and progress.
_NOT_A_REASON = ("found error, return", "found error, exit", "slicer_info_report")
_CERR_REASONS = ("no such file", "setup params error", "params in command line error",
                 "error:", "invalid printer_technology", "duplicate machine config",
                 "duplicate process config", "can not find setting file", "unsupported",
                 "unknown config type", "failed")


def cli_error_lines(lines: list[str]) -> list[str]:
    """The CLI's own words for why it stopped, in the order it said them.

    Its log lines look like "[time] [thread] [error]   message"; a few
    messages go to stderr bare ("No such file: …"). The last line it
    prints, "run found error, return -2, exit...", says only that it stopped,
    so it is never the reason.
    """
    out: list[str] = []
    for raw in lines:
        line = raw.strip()
        low = line.lower()
        if not line or any(n in low for n in _NOT_A_REASON):
            continue
        text = None
        for tag in ("[error]", "[fatal]"):
            if tag in low:
                text = line[low.index(tag) + len(tag):].strip()
                break
        if text is None and not line.startswith("[") and low.startswith(_CERR_REASONS):
            text = line
        if text is None:
            continue
        # BambuStudio logs "run: " / "operator(): " in front of some lines.
        for prefix in ("run:", "run :", "operator():", "operator() :"):
            if text.startswith(prefix):
                text = text[len(prefix):].strip()
        text = text.replace("%%", "%")
        if text and text not in out:
            out.append(text)
    return out


def invalid_hint(said: list[str]) -> str:
    """For exit -2: which of its parameter checks the CLI named, in words."""
    joined = " ".join(said).lower()
    for words, sentence in _INVALID_HINTS:
        if any(w in joined for w in words):
            return sentence
    return ""


def failure_message(returncode: int, lines: list[str]) -> str:
    """Everything the owner needs from a failed slice, uncut: what the code
    means, what Bambu Studio itself said, and what to change."""
    code = returncode - 256 if returncode > 127 else returncode
    reason = exit_reason(returncode)
    said = cli_error_lines(lines)
    if code == -2:
        hint = invalid_hint(said)
        if hint:
            reason = f"{reason}: {hint}"
    if not reason and said:
        reason = said[-1]
    text = f"Bambu Studio could not slice it (exit {returncode})"
    text += f": {reason}." if reason and not reason.endswith(".") else (f": {reason}" if reason else ".")
    named = rejected(lines)
    if named:
        text += f" It named: {'; '.join(named)}."
    shown = [s for s in said if s not in named and s != reason]
    if shown:
        text += " Bambu Studio said: " + " / ".join(shown)
        text += "" if text.endswith(".") else "."
    advice = EXIT_ADVICE.get(code)
    if advice:
        text += " " + advice
    return text


# The same failures as one short sentence for a file's row on Files. A code
# with no line here says UNSLICED; the whole message is a press away.
PLAIN = {
    -6: "The model file could not be read",
    -10: "Does not fit on the plate",
    -14: "Too complex for this machine's memory",
    -16: "Set up for a different printer",
    -17: "Its print settings are not for this printer",
    -18: "It holds a setting Bambu Studio rejects",
    -20: "Set up for a bigger plate than this printer's",
    -21: "Does not fit on the plate",
    -24: "Made with a newer Bambu Studio",
    -50: "Does not fit on the plate",
    -51: "One of its print settings is wrong",
    -52: "Part of it is over the edge of the plate",
    -58: "Took too long to slice",
    -59: "The model is too detailed to slice",
    -61: "The filament does not suit the build plate",
    -62: "Its filaments cannot be printed together",
    -63: "Its parts would collide when printed one at a time",
    -64: "Its parts collide",
    -67: "Its filaments cannot be printed together",
    -101: "Its print paths collide",
    -102: "Part of it is outside the area this printer can print",
    -103: "The filament cannot print on this plate",
    -104: "Part of it is outside the area this printer can print",
    -105: "Part of it is outside the area this printer can print",
}
# Codes that say nothing of the file: the CLI's own folders, copies and cache.
NOT_THE_FILE = frozenset({-1, -3, -9, -13, -53, -54, -55, -56, -57})
UNSLICED = "Bambu Studio could not slice it"


def about_machine(returncode: int) -> bool:
    """Whether a failed run says something of this machine, not of the file:
    killed (out of memory), or one of NOT_THE_FILE."""
    if returncode in (-signal.SIGKILL, 128 + signal.SIGKILL):
        return True
    return returncode > 127 and returncode - 256 in NOT_THE_FILE


def plain(error: str) -> str:
    """A failed slice's message (failure_message) as one short sentence, from
    the exit code in it, so one an older version kept reads the same."""
    found = re.search(r"\(exit (-?\d+)\)", str(error or ""))
    if found:
        code = int(found.group(1))
        if -code in SIGNAL_REASONS:  # as subprocess writes a signal, not a code of the CLI's
            return UNSLICED
        return PLAIN.get(code - 256 if code > 127 else code, UNSLICED)
    # The add-on's own words, when they are one short sentence already.
    first = str(error or "").strip().rstrip(".")
    return first if first and len(first) <= 80 and ":" not in first and ". " not in first else UNSLICED


SIGNAL_REASONS = {
    9: "it was killed, most likely because the machine ran out of memory",
    11: "it crashed",
    6: "it crashed",
}


def exit_reason(returncode: int) -> str:
    if returncode < 0:
        # subprocess reports a signal as a negative code; one it does not
        # name may be the CLI's own code handed in as written (-17).
        if -returncode in SIGNAL_REASONS:
            return SIGNAL_REASONS[-returncode]
        return EXIT_REASONS.get(returncode, f"it was stopped by signal {-returncode}")
    if returncode in (137, 139, 134):  # a shell's 128 + signal
        return SIGNAL_REASONS[returncode - 128]
    code = returncode - 256 if returncode > 127 else returncode
    return EXIT_REASONS.get(code, "")


def rejected(lines: list[str]) -> list[str]:
    """The settings the CLI named when it refused the config (exit -18).

    It prints "Param values in 3mf/config error:" and then one
    "key: why" line per setting, which is the only place the culprit is
    named; without it the failure is a number.
    """
    out = []
    for i, line in enumerate(lines):
        if "Param values in 3mf/config error" in line:
            for row in lines[i + 1:i + 12]:
                row = row.strip()
                if ":" in row and not row.lower().startswith(("[", "error", "warning")):
                    # The CLI prints its format string's escaped "%%" as is.
                    out.append(row.replace("%%", "%")[:200])
            break
    return out


def slice_env(base: dict | None) -> dict:
    """The window's environment with a home of the command line's own."""
    env = dict(base or os.environ)
    try:
        SLICE_HOME.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(SLICE_HOME)
    except OSError:
        pass  # the window's home still slices; it only shares the presets
    return env


def profile_names(kind: str) -> list[str]:
    root = installer.resources()
    if root is None:
        return []
    folder = root / "profiles" / "BBL" / kind
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.json"))


def profile_path(kind: str, name: str) -> Path:
    names = profile_names(kind)
    if not names:
        raise LookupError("Bambu Studio's profiles are not installed yet.")
    if name not in names:
        near = difflib.get_close_matches(name, names, n=4, cutoff=0.4)
        raise LookupError(f"No {kind} profile called {name!r}."
                          + (f" Did you mean: {'; '.join(near)}?" if near else ""))
    return installer.resources() / "profiles" / "BBL" / kind / f"{name}.json"


# How copies reach the CLI. `--repetitions N` repeats one plate's model, and
# src/BambuStudio.cpp keeps the plate asked for only for a 3MF Bambu Studio
# wrote itself — any other input is reset to plate 0 ("not support to slice
# plate"), and then `--repetitions` is refused ("can not set repetitions when
# slice all", exit 254). Its importer (bbs_3mf.cpp) knows its own 3MF by the
# model's Application metadata starting "BambuStudio-". So:
#   repetitions - Bambu Studio's own project: --slice <plate> --repetitions N
#   instances   - any other 3MF (a designed part is one): a copy whose build
#                 lists each item N times, which the importer reads as N
#                 instances of the object (_handle_start_item)
#   files       - a bare model: the file handed over N times
# and the last two are laid out with --arrange 1.
COPIES_WAYS = ("repetitions", "instances", "files")
_APPLICATION = re.compile(
    rb'<metadata\s[^>]*name\s*=\s*"Application"[^>]*>\s*BambuStudio-', re.I)


def _root_model(archive: zipfile.ZipFile) -> str:
    """The 3MF's root model part, as its relationships name it."""
    try:
        rels = archive.read("_rels/.rels").decode(errors="replace")
        found = re.search(r'Target="/?([^"]+\.model)"', rels)
        if found and found.group(1) in archive.namelist():
            return found.group(1)
    except KeyError:
        pass  # no relationships part: the 3MF default name below is the answer
    return "3D/3dmodel.model"


def copies_way(source: Path) -> str:
    """Which of COPIES_WAYS `source` takes its copies by."""
    if not source.name.lower().endswith(".3mf"):
        return "files"
    try:
        with zipfile.ZipFile(source) as archive:
            model = archive.read(_root_model(archive))
    except (OSError, *BROKEN_ZIP):
        # Unreadable: the CLI will say so itself; ask it Bambu's own way.
        return "repetitions"
    return "repetitions" if _APPLICATION.search(model) else "instances"


_BUILD = re.compile(rb"(<build\b[^>]*>)(.*?)(</build>)", re.S)
_ITEM = re.compile(rb"<item\b[^>]*?(?:/>|>.*?</item>)", re.S)


def with_copies(source: Path, target: Path, copies: int) -> None:
    """Copy the 3MF `source` to `target` with every build item listed
    `copies` times. Everything else in the file is copied byte for byte."""
    with zipfile.ZipFile(source) as archive:
        name = _root_model(archive)
        model = archive.read(name)
        build = _BUILD.search(model)
        items = _ITEM.findall(build.group(2)) if build else []
        if not items:
            raise ValueError(f"{source.name} has nothing in its build to make copies of.")
        repeated = b"".join(items) * int(copies)
        model = model[:build.start(2)] + repeated + model[build.end(2):]
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
            for item in archive.infolist():
                if item.filename == name:
                    out.writestr(name, model)
                else:
                    with archive.open(item) as src, out.open(item.filename, "w") as dst:
                        shutil.copyfileobj(src, dst)


def command(apprun: str, source: Path, out: Path, *, plate: int = 0,
            machine: Path | None = None, process: Path | None = None,
            filaments: list[Path] | None = None, arrange: bool = False,
            orient: bool = False, copies: int = 1, copies_as: str | None = None) -> list[str]:
    """The CLI's argv. With copies, `source` is already the file for the way
    they are taken (with_copies for "instances")."""
    plate = max(0, int(plate))
    copies = max(1, int(copies))
    way = (copies_as or copies_way(source)) if copies > 1 else None
    if way == "repetitions" and plate == 0:
        # The CLI repeats one plate's model, never "every plate".
        plate = 1
    elif way in ("instances", "files"):
        # The CLI would reset any other plate to 0 for these anyway.
        plate = 0
    argv = [apprun, "--slice", str(plate),
            "--export-3mf", out.name, "--outputdir", str(out.parent)]
    settings = [str(p) for p in (machine, process) if p]
    if settings:
        argv += ["--load-settings", ";".join(settings)]
    if filaments:
        argv += ["--load-filaments", ";".join(str(p) for p in filaments)]
    if arrange or way:
        argv += ["--arrange", "1"]
    if orient:
        argv += ["--orient", "1"]
    if way == "repetitions":
        argv += ["--repetitions", str(copies)]
    argv += [str(source)] * (copies if way == "files" else 1)
    return argv


def _output_for(source: Path) -> Path:
    stem = source.name
    for ext in (".gcode.3mf",) + library.SUFFIXES:
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
            break
    return library.ROOT / library.SLICED / f"{stem}.gcode.3mf"


def _place(built: Path, out: Path) -> Path:
    """Put a finished slice in the library, under a name nothing else has.

    The name is taken when the file is done, not when the slice starts: two
    slices of one file that ran side by side (the same model for two
    printers) were promised the same name, and each printer was sent whatever
    the last of them had written there.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    hidden = out.with_name(f".{uuid.uuid4().hex}.part")
    try:
        # The scratch folder and the share can be different disks.
        shutil.copyfile(built, hidden)
        with _LOCK:
            final = library.unique(out)
            os.replace(hidden, final)
    finally:
        hidden.unlink(missing_ok=True)
    return final


def machine_named(text: str) -> tuple[str, str]:
    """(Bambu Studio machine profile, the printer it is for) for what a
    request named: a profile by its own name, or one of the house's printers.

    A printer is matched by the name a person gave it, its serial or its id,
    and its profile comes from its MODEL — never from the words in its name,
    because "Loft A1 mini shelf" may be an A1, and the A1 mini's 180 mm bed
    under a 256 mm part is a slice that fails or lands in the wrong place.
    """
    text = str(text or "").strip()
    if text in profiles.names("machine"):
        return text, ""
    wanted = text.casefold()
    for row in store.load():
        if wanted in (str(row.get("name") or "").strip().casefold(),
                      str(row.get("id") or "").casefold(),
                      str(row.get("serial") or "").casefold()):
            if not row.get("model"):
                raise LookupError(f"Set {row.get('name') or 'this printer'}'s model under "
                                  "Settings, Printers, so its slicer profile can be chosen.")
            nozzle = NOZZLE_OF(row["id"]) if NOZZLE_OF is not None else None
            return profiles.machine_for(row["model"], nozzle), str(row.get("name") or "")
    printers = [str(r.get("name")) for r in store.load() if r.get("name")]
    try:
        profile_path("machine", text)
    except LookupError as exc:
        if printers:
            raise LookupError(f"{exc} Or name one of the printers: "
                              f"{'; '.join(printers)}.") from None
        raise
    return text, ""


def _write(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, indent=1))
    return path


def start(source_rel: str, *, plate: int = 0, machine: str = "", process: str = "",
          filaments: list[str] | None = None, arrange: bool = False,
          orient: bool = False, env: dict | None = None, copies: int = 1) -> dict:
    """Check the request, then slice on a thread. Returns the job.

    Every profile named is FLATTENED before the CLI sees it, the way a
    designed part's are (design/profiles.py): handed a system profile as it
    is, the command line does not follow its `inherits` chain, so the A1's
    bed size, which its family profile holds, never arrived and the CLI
    sliced for its own 200 mm default.
    """
    source = library.path_of(source_rel)
    if not source.is_file():
        raise FileNotFoundError(f"No file {source_rel!r} in the library.")
    is_project = source.name.lower().endswith(".3mf")
    if not is_project and not (machine and process):
        raise ValueError(
            "A bare model has no printer or process settings in it. Name a machine "
            "and a process profile (bambu status lists them), or save it as a "
            "project from Bambu Studio first.")
    m_name, printer = machine_named(machine) if machine else ("", "")
    for kind, name in [("process", process)] + [("filament", f) for f in filaments or []]:
        if name and name not in profiles.names(kind):
            profile_path(kind, name)  # refuses naming the near ones
    m_data = profiles.machine_profile(m_name, printer) if m_name else None
    p_data = profiles.reconciled(profiles.flatten("process", process), None)[0] if process else None
    if p_data and not is_project:
        p_data = profiles.plated(p_data)
    f_data = [profiles.flatten("filament", name) for name in filaments or []]
    work = Path(tempfile.mkdtemp(prefix="slice-"))
    try:
        settings = work / "settings"
        settings.mkdir()
        m = _write(settings / "machine.json", m_data) if m_data else None
        p = _write(settings / "process.json", p_data) if p_data else None
        f = [_write(settings / f"filament_{i}.json", d) for i, d in enumerate(f_data, start=1)]
        return start_paths(source, plate=plate, machine=m, process=p, filaments=f,
                           arrange=arrange, orient=orient, env=env, copies=copies, work=work)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def start_paths(source: Path, *, plate: int = 0, machine: Path | None = None,
                process: Path | None = None, filaments: list[Path] | None = None,
                arrange: bool = False, orient: bool = False, env: dict | None = None,
                copies: int = 1, work: Path | None = None, estimate: bool = False,
                room: bool = False) -> dict:
    """Slice with settings files already chosen (a designed part's own).

    `work` is the scratch folder the run uses and removes afterwards; one
    the caller made may already hold the settings files. An `estimate` is a
    slice for its time and weight alone (estimates.py): nothing is put in the
    library, the window is never closed for it, and the job is the caller's
    to watch, so it is not one of the jobs the page lists. `room` lets an
    estimate a person asked for close the window for memory, as their own
    slice would. Any other slice stops the estimates running, and one that was
    still being prepared comes back "cancelled": a person's job never shares
    the CLI's folder or the memory with one."""
    run = installer.apprun()
    if run is None:
        raise RuntimeError("Bambu Studio is not installed yet — it downloads on first start.")
    out = _output_for(source)
    # Before the slice reads it: a file saved again meanwhile is another one.
    made = library.made_from(source, copies)
    job = {"id": uuid.uuid4().hex[:12], "kind": "slice", "state": "running",
           "source": library.relative(source), "output": None, "error": "",
           "started": time.time(), "finished": None, "info": None, "log": []}
    work = work or Path(tempfile.mkdtemp(prefix="slice-"))
    handed, way = source, None
    if int(copies) > 1:
        way = copies_way(source)
        if way == "instances":
            # Same name, so Bambu Studio names the object as before.
            handed = work / "copies" / source.name
            try:
                with_copies(source, handed, copies)
            except (OSError, *BROKEN_ZIP) as exc:
                shutil.rmtree(work, ignore_errors=True)
                raise ValueError(f"Could not lay out {copies} copies of {source.name}: "
                                 f"{exc}") from None
    # Written in the scratch folder and moved into the library once it is
    # whole (_place): the folder is one Files and other slices read.
    built = work / "out" / out.name
    built.parent.mkdir(parents=True, exist_ok=True)
    argv = command(str(run), handed, built, plate=plate, machine=machine, process=process,
                   filaments=filaments, arrange=arrange, orient=orient, copies=copies,
                   copies_as=way)
    with _LOCK:
        if not estimate:
            JOBS[job["id"]] = job
            _stop_estimates()
        elif taken():
            job.update(state="cancelled", error=WENT_FIRST, finished=time.time())
        else:
            _ESTIMATES[job["id"]] = None
        for old in sorted(JOBS.values(), key=lambda j: j["started"])[:-MAX_JOBS]:
            JOBS.pop(old["id"], None)
    if job["state"] == "cancelled":
        shutil.rmtree(work, ignore_errors=True)
        return job
    threading.Thread(target=_run, args=(job, argv, built, None if estimate else out, env, work, made,
                                        room or not estimate), daemon=True).start()
    return job


def taken() -> bool:
    """A person's slice runs, or Bambu Studio is being installed: no estimate now."""
    return any(j.get("state") == "running" for j in list(JOBS.values())) \
        or installer.STATE.get("phase") in INSTALLING


def cancel_estimates() -> int:
    """Stop every estimate running (it is tried again later); how many."""
    with _LOCK:
        return _stop_estimates()


def _stop_estimates() -> int:
    """cancel_estimates, for a caller that holds _LOCK."""
    for job_id, proc in _ESTIMATES.items():
        if isinstance(proc, subprocess.Popen):
            _kill(proc)
        _ESTIMATES[job_id] = "cancelled"
    return len(_ESTIMATES)


def _kill(proc: subprocess.Popen) -> None:
    """The CLI and everything it started: what is started is a script, so the
    slicer itself may be a child of it. _cli made it the head of its group."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass  # it ended by itself


def estimating() -> bool:
    with _LOCK:
        return bool(_ESTIMATES)


def _cli(job: dict, argv: list[str], work: Path, env: dict | None) -> tuple[int, bytes]:
    """Run the CLI; an estimate's can be stopped by cancel_estimates."""
    with _LOCK:
        if _ESTIMATES.get(job["id"]) == "cancelled":
            return -signal.SIGKILL, b""
        proc = subprocess.Popen(argv, cwd=work, env=slice_env(env), start_new_session=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if job["id"] in _ESTIMATES:
            _ESTIMATES[job["id"]] = proc
    try:
        out, _ = proc.communicate(timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        _kill(proc)
        proc.communicate()
        raise
    finally:
        with _LOCK:
            # Ended: its number may be another process's from here on.
            if _ESTIMATES.get(job["id"]) is proc:
                _ESTIMATES[job["id"]] = None
    return proc.returncode, out or b""


def _run(job: dict, argv: list[str], built: Path, out: Path | None, env: dict | None,
         work: Path, made: dict, room: bool = True) -> None:
    # The CLI writes beside itself in places; a scratch working directory
    # keeps that out of the library (and holds a copies file, removed after).
    resume = None
    # Until the CLI has answered about the file, a failure is this machine's.
    job["ours"] = True
    try:
        if MAKE_ROOM is not None and room:
            try:
                resume = MAKE_ROOM(SLICE_MEMORY_MB)
            except Exception:  # noqa: BLE001 - asking for room must not stop a slice
                resume = None
            if resume is not None:
                job["log"].append("Bambu Studio's window was closed while this sliced, "
                                  "to free memory; it reopens afterwards.")
        returncode, output = _cli(job, argv, work, env)
        with _LOCK:
            if _ESTIMATES.get(job["id"]) == "cancelled":
                job.update(state="cancelled", error=WENT_FIRST)
                return
        job["ours"] = about_machine(returncode)
        lines = output.decode(errors="replace").strip().splitlines()
        # The reason is said before the CLI's long sign-off, so the error
        # lines are kept whole wherever in the log they were.
        said = cli_error_lines(lines)
        job["log"] = job["log"] + [line for line in lines[-40:]]
        if returncode != 0 or not built.exists():
            job["rejected"] = rejected(lines)
            job["said"] = said
            if returncode == 0:
                job.update(state="failed", error=(
                    "Bambu Studio finished without writing the sliced file"
                    + (". Bambu Studio said: " + " / ".join(said) if said else "") + "."))
            else:
                job.update(state="failed", error=failure_message(returncode, lines))
            return
        info = threemf.inspect(str(built))
        if not info["sliced"]:
            job.update(state="failed", error="Bambu Studio wrote a file with no G-code in it.")
            return
        if out is None:  # an estimate: the figures were all it was for
            job.update(state="done", info=info)
            return
        try:
            final = _place(built, out)
        except OSError as exc:
            job.update(state="failed", ours=True,
                       error=f"The sliced file could not be saved to the library: {exc}")
            return
        library.remember_slice(final, made)
        job.update(state="done", output=library.relative(final), info=info)
    except subprocess.TimeoutExpired:
        job.update(state="failed", error=f"Slicing took longer than {TIMEOUT_S // 60} minutes.")
    except OSError as exc:
        job.update(state="failed", error=f"Could not run Bambu Studio: {exc}")
    except Exception:  # noqa: BLE001 - a job that died has to say so, not run for ever
        log.exception("Slicing %s failed", job["source"])
        job.update(state="failed", error="Something went wrong inside the panel; the app's log has the details.")
    finally:
        if job["state"] == "failed":
            job["short"] = plain(job["error"])
        job["finished"] = time.time()
        # An estimate's outcome is kept with its part, and what this machine
        # could not do is not held against the file.
        if out is not None and not (job["state"] == "failed" and job["ours"]):
            library.remember_outcome(made, job["error"] if job["state"] == "failed" else "")
        with _LOCK:
            _ESTIMATES.pop(job["id"], None)
        shutil.rmtree(work, ignore_errors=True)
        if resume is not None:
            try:
                resume()
            except Exception:  # noqa: BLE001 - the panel's timer starts it again anyway
                pass


def get(job_id: str) -> dict | None:
    return JOBS.get(job_id)


def wait(job_id: str, timeout: float) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = JOBS.get(job_id)
        if job is None or job["state"] != "running":
            return job
        time.sleep(1)
    return JOBS.get(job_id)
