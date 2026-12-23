"""Make a book out of a file somebody dropped in.

    .mp4 .m4v .mov .webm .mkv   a read-aloud video: one page at a time
    .pdf                        a picture book: its pages, turned by hand
    .cbz, or a .zip of images   the same, from pictures
    .epub .md .markdown .txt    a novel: chapters of text
    .bruhbook, or a .zip with   a book made for this app (DOCS.md): pages
      a book.json inside        with their words and narration, or any of
                                the kinds above with its details filled in

Every book is built in `.work/` and renamed onto the shelf when it is whole,
so a half-made book is never listed. Nothing in an archive is extracted by
its own path: members are read by name and written under names made here.
"""
from __future__ import annotations

import asyncio
import html
import io
import json
import logging
import os
import re
import shutil
import zipfile
from xml.etree import ElementTree

from PIL import Image, ImageOps

import pagebreaks
import pictureframe
import texts
from library import Library, clean_text, guess_from_name

_LOG = logging.getLogger("books.ingest")

VIDEO_TYPES = (".mp4", ".m4v", ".mov", ".webm", ".mkv")
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
AUDIO_TYPES = (".mp3", ".m4a", ".aac", ".ogg", ".wav")
TEXT_TYPES = (".md", ".markdown", ".txt")
ARCHIVE_TYPES = (".cbz", ".zip", ".bruhbook")
ACCEPTED = VIDEO_TYPES + (".pdf", ".epub") + TEXT_TYPES + ARCHIVE_TYPES
MAX_PAGES = 800
PAGE_LONG_SIDE = 2200
COVER_LONG_SIDE = 900
MAX_IMAGE_BYTES = 80 * 1024 * 1024
MAX_AUDIO_BYTES = 200 * 1024 * 1024
MAX_PACKAGE_VIDEO_BYTES = 8 * 1024 * 1024 * 1024
# Streams a browser (Safari on an iPad above all) plays from an mp4 as they
# are; anything else is re-encoded once, here, instead of failing there. The
# codec's name is not enough: H.264 made from a folder of PNGs is 4:4:4, which
# decodes on a computer and shows a black picture on a tablet.
COPY_VIDEO = {"h264": {"yuv420p", "yuvj420p"},
              "hevc": {"yuv420p", "yuvj420p", "yuv420p10le"}}
COPY_AUDIO = {"aac", "mp3"}
Image.MAX_IMAGE_PIXELS = 120_000_000


class IngestError(Exception):
    """Something a person can be told: the message is shown as written."""


async def _run(*argv: str, timeout: float = 3600) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise IngestError("This took too long and was stopped.") from None
    return proc.returncode, out, err


def _natural(name: str):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def _save_picture(source, target: str, long_side: int) -> tuple[int, int]:
    """Any image in, a JPEG of at most `long_side` out. Answers its size."""
    with Image.open(source) as picture:
        picture.load()
        # A phone saves a photo as its sensor saw it, with a note of which way
        # is up; the note does not survive the saving below, so it is used here.
        try:
            picture = ImageOps.exif_transpose(picture)
        except Exception:  # noqa: BLE001 - a note that cannot be read is no note
            pass
        if picture.mode not in ("RGB", "L"):
            flat = Image.new("RGB", picture.size, "white")
            rgba = picture.convert("RGBA")
            flat.paste(rgba, mask=rgba.split()[-1])
            picture = flat
        if max(picture.size) > long_side:
            picture.thumbnail((long_side, long_side), Image.LANCZOS)
        picture.convert("RGB").save(target, "JPEG", quality=88, optimize=True, progressive=True)
        return picture.size


def _cover_from(source, work: str) -> dict:
    width, height = _save_picture(source, os.path.join(work, "cover.jpg"), COVER_LONG_SIDE)
    return {"cover": "cover.jpg", "cover_w": width, "cover_h": height}


COVER_FROM = ("whole", "left", "right")


def spread_seam(picture: Image.Image) -> bool:
    """Is this wide page two pages side by side?

    A booklet's first sheet is often the back cover and the front cover
    together. Two pages laid side by side meet in a straight line down the
    middle: the columns either side of the centre differ far more than
    neighbouring columns do anywhere else, and do so over most of the height.
    One wide painting has no such line.
    """
    import numpy as np

    width, height = picture.size
    if width < height * 1.15:
        return False
    grey = np.asarray(picture.convert("L").resize((400, 200)), dtype=np.int16)
    steps = np.abs(grey[:, 1:] - grey[:, :-1])            # each column against the one before
    centre = steps[:, 197:202].max(axis=1)                 # the strongest step at the middle, per row
    usual = float(np.median(steps.mean(axis=0))) + 1.0
    rows_with_a_line = float((centre > 24).mean())
    return rows_with_a_line > 0.55 and float(centre.mean()) > 8 * usual


def make_cover(first_page: str, folder: str, choice: str | None = None) -> dict:
    """The shelf's picture of a book, from its first page.

    `choice` is "whole", "left" or "right"; left to itself, a first page that
    is the back and front covers side by side gives its right half, the
    front, and any other page is used whole.
    """
    with Image.open(first_page) as picture:
        picture.load()
        if choice not in COVER_FROM:
            choice = "right" if spread_seam(picture) else "whole"
        width, height = picture.size
        if choice == "left":
            picture = picture.crop((0, 0, width // 2, height))
        elif choice == "right":
            picture = picture.crop((width - width // 2, 0, width, height))
        out = io.BytesIO()
        picture.convert("RGB").save(out, "PNG")
    out.seek(0)
    return dict(_cover_from(out, folder), cover_from=choice)


def _layout(pages: list[dict]) -> str:
    """Wide pages are shown one at a time; tall ones as a two-page spread."""
    ratios = sorted(p["w"] / p["h"] for p in pages if p.get("h"))
    return "single" if ratios and ratios[len(ratios) // 2] > 1.05 else "spread"


# -- video ---------------------------------------------------------------------

async def _probe(path: str) -> dict:
    code, out, _ = await _run(
        "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-print_format", "json",
        "-show_format", "-show_streams", "-show_chapters", path, timeout=120)
    if code != 0:
        raise IngestError("This video could not be read.")
    try:
        return json.loads(out)
    except ValueError:
        raise IngestError("This video could not be read.") from None


async def detect_pages(video_path: str, duration: float, sensitivity: str = "normal") -> list[dict]:
    frames = await pagebreaks.sample_frames(video_path, duration)
    loop = asyncio.get_running_loop()
    breaks = await loop.run_in_executor(None, pagebreaks.find_breaks, frames,
                                        pagebreaks.FPS, sensitivity)
    return pagebreaks.pages_from_breaks(breaks, duration)


async def find_picture(video_path: str) -> list[list[float]]:
    """Where the painting is inside a decorated frame, for the reader to fill
    the screen with; [] when there is no frame, or it could not be followed."""
    try:
        frames = await pictureframe.sample(video_path)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, pictureframe.find_picture, frames)
    except Exception:  # noqa: BLE001 - the video is shown whole, as it is
        _LOG.warning("Could not look for a frame in a video", exc_info=True)
        return []


async def _video_cover(video_path: str, duration: float, work: str) -> dict:
    """The most colourful of a few early frames: a book's cover, not a fade-in."""
    best, best_score = None, -1.0
    for moment in (1.5, 3.5, min(duration * 0.08, 20.0)):
        if moment >= duration:
            continue
        code, out, _ = await _run(
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-ss", f"{moment:.2f}", "-i", video_path, "-frames:v", "1",
            "-f", "image2pipe", "-vcodec", "png", "-", timeout=120)
        if code != 0 or not out:
            continue
        with Image.open(io.BytesIO(out)) as frame:
            small = frame.convert("RGB").resize((48, 27))
            pixels = list(small.getdata())
        mean = [sum(p[c] for p in pixels) / len(pixels) for c in range(3)]
        score = sum(sum((p[c] - mean[c]) ** 2 for p in pixels) for c in range(3))
        if score > best_score:
            best_score, best = score, out
    if not best:
        return {}
    return _cover_from(io.BytesIO(best), work)


async def build_video(source: str, work: str, meta: dict, say, given_pages=None) -> dict:
    info = await _probe(source)
    streams = info.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and (s.get("disposition") or {}).get("attached_pic") != 1), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise IngestError("This file has no picture in it, so it is not a video book.")
    target = os.path.join(work, "video.mp4")
    copy = (video.get("pix_fmt") in COPY_VIDEO.get(video.get("codec_name"), ())
            and (not audio or audio.get("codec_name") in COPY_AUDIO))
    common = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-y",
              "-i", source, "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
              "-map_chapters", "-1", "-movflags", "+faststart"]
    if copy:
        say("Getting the video ready")
        tag = ["-tag:v", "hvc1"] if video.get("codec_name") == "hevc" else []
        code, _, err = await _run(*common, "-c", "copy", *tag, target)
    else:
        say("Converting the video so every tablet can play it (this can take a while)")
        code, _, err = await _run(
            *common, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            # 4:2:0 needs an even width and height: an odd one loses a line.
            "-pix_fmt", "yuv420p", "-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:a", "aac", "-b:a", "160k", target, timeout=6 * 3600)
    if code != 0 or not os.path.exists(target):
        _LOG.warning("ffmpeg failed: %s", err.decode("utf-8", "replace")[-400:])
        raise IngestError("This video could not be prepared for playing.")
    try:
        duration = float((await _probe(target))["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        raise IngestError("This video's length could not be read.") from None

    how = "auto"
    pages = None
    if given_pages:
        pages, how = pagebreaks.clean_pages(given_pages, duration), "given"
    else:
        chapters = sorted(float(c.get("start_time", 0)) for c in info.get("chapters") or [])
        if len(chapters) >= 2:
            pages, how = pagebreaks.clean_pages(chapters, duration), "chapters"
    if pages is None:
        say("Finding where the pages turn")
        pages = await detect_pages(target, duration)
    say("Finding the picture inside its frame")
    picture = await find_picture(target)
    tags = {k.lower(): v for k, v in ((info.get("format") or {}).get("tags") or {}).items()}
    book = {"kind": "video", "shelf": "kids",
            "title": meta.get("title") or clean_text(tags.get("title")) or "Untitled",
            "author": meta.get("author") or clean_text(tags.get("artist")),
            "series": meta.get("series", ""), "number": meta.get("number"),
            "video": {"file": "video.mp4", "duration": round(duration, 2), "pages": pages,
                      "pages_from": how, "picture": picture, "picture_rules": pictureframe.RULES,
                      "width": video.get("width"), "height": video.get("height")}}
    say("Making the cover")
    book.update(await _video_cover(target, duration, work))
    return book


# -- pictures ------------------------------------------------------------------

# What a program writes in a PDF or an EPUB when nobody gave it a title or an
# author ("untitled" by "anonymous" is ReportLab, "Microsoft Word - x.docx" is
# printing to PDF). The file's own name says more.
_NO_NAME = re.compile(
    r"\(?(untitled|unspecified|unknown|anonymous)( document)?( \d+)?\)?"
    r"|microsoft \w+ - .*|.*\.(docx?|odt|rtf|pptx?|pub|pages|indd|pdf|html?|tex)", re.I)


def _named(value) -> str:
    """A title or an author from inside a file, unless it is a placeholder."""
    text = clean_text(value)
    return "" if _NO_NAME.fullmatch(text) else text


_WORD = re.compile(r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">'
                   r"(.*?)</word>", re.S)


async def _pdf_sides(source: str, first: int | None = None, last: int | None = None) -> list[list]:
    """Every word on each page of the PDF with its box, as fractions of the
    page: [x0, y0, x1, y1, word]. A PDF whose words are pictures has none."""
    span = (["-f", str(first)] if first else []) + (["-l", str(last)] if last else [])
    code, out, _ = await _run("pdftotext", "-bbox", "-q", *span, source, "-", timeout=600)
    if code != 0 or len(out) > 64 * 1024 * 1024:
        return []
    sides = []
    for block in re.findall(r"<page\b(.*?)</page>", out.decode("utf-8", "replace"), re.S):
        size = re.match(r'[^>]*width="([\d.]+)"[^>]*height="([\d.]+)"', block)
        words = []
        if size and float(size.group(1)) and float(size.group(2)):
            width, height = float(size.group(1)), float(size.group(2))
            for x0, y0, x1, y1, word in _WORD.findall(block):
                said = clean_text(html.unescape(word), 60)
                if said and any(ch.isalnum() for ch in said):
                    words.append([round(float(x0) / width, 4), round(float(y0) / height, 4),
                                  round(float(x1) / width, 4), round(float(y1) / height, 4), said])
        sides.append(words)
    return sides


def booklet_order(sides: int) -> list[tuple[int, int]]:
    """Which book pages are on each side of a saddle-stitched booklet.

    A booklet is printed on sheets folded in half and nested, so each side
    of a sheet carries two pages that are nowhere near each other in the
    book: the first side has the back cover on the left and the front cover
    on the right, the next has page 2 and the second-to-last page, and so
    on inward. Answers (left page, right page) for each side, pages counted
    from 1, for a booklet of `sides` sides and twice as many pages.
    """
    total = sides * 2
    order = []
    for side in range(sides):
        sheet = side // 2
        if side % 2 == 0:
            order.append((total - 2 * sheet, 2 * sheet + 1))
        else:
            order.append((2 * sheet + 2, total - 2 * sheet - 1))
    return order


def _folio(words: list, left: bool) -> int | None:
    """The page number printed at the foot of one half of a side, if any."""
    found = [w for w in words if w[4].isdigit() and w[1] > 0.8
             and (w[2] <= 0.5 if left else w[0] >= 0.5)]
    return int(max(found, key=lambda w: w[1])[4]) if found else None


async def is_booklet(source: str, sides: int, name: str, wide: bool) -> bool:
    """Is this PDF laid out for printing and folding, not for reading?

    Told by its own page numbers: on the second side of a booklet the left
    half is page 2 and the right half is the second-to-last page, which no
    book in reading order has. Without page numbers to read, a file that
    calls itself a PRINT copy is taken at its word.
    """
    if not wide or sides < 2:
        return False
    order = booklet_order(sides)
    read = await _pdf_sides(source, 2, min(3, sides))
    seen = 0
    for words, (left, right) in zip(read, order[1:3]):
        got_left, got_right = _folio(words, True), _folio(words, False)
        if got_left is None and got_right is None:
            continue
        if (got_left, got_right) != (left, right) and not (
                got_left == left and got_right is None) and not (
                got_left is None and got_right == right):
            return False
        seen += 1
    if seen:
        return True
    return bool(re.search(r"(?<![a-z])print(?![a-z])", name, re.I))


def _split_sides(pages_dir: str, names: list[str]) -> list[dict]:
    """Cut each side of a booklet down the fold and put the pages in the
    order they are read."""
    order = booklet_order(len(names))
    pages: dict[int, dict] = {}
    for name, (left, right) in zip(names, order):
        path = os.path.join(pages_dir, name)
        with Image.open(path) as side:
            side.load()
            width, height = side.size
            for number, box in ((left, (0, 0, width // 2, height)),
                                (right, (width - width // 2, 0, width, height))):
                final = f"{number:03d}.jpg"
                half = side.crop(box)
                half.convert("RGB").save(os.path.join(pages_dir, final), "JPEG", quality=90,
                                         optimize=True, progressive=True)
                pages[number] = {"image": f"pages/{final}", "w": half.width, "h": half.height}
        os.unlink(path)
    return [pages[number] for number in sorted(pages)]


def _split_words(sides: list[list]) -> list[list]:
    """The words of each side of a booklet, given to the page they are on."""
    order = booklet_order(len(sides))
    pages: dict[int, list] = {}
    for words, (left, right) in zip(sides, order):
        pages[left] = [[round(w[0] * 2, 4), w[1], round(min(1.0, w[2] * 2), 4), w[3], w[4]]
                       for w in words if (w[0] + w[2]) / 2 < 0.5]
        pages[right] = [[round(max(0.0, w[0] * 2 - 1), 4), w[1], round(w[2] * 2 - 1, 4), w[3], w[4]]
                        for w in words if (w[0] + w[2]) / 2 >= 0.5]
    return [pages[number] for number in sorted(pages)]


async def build_pdf(source: str, work: str, meta: dict, say, name: str = "") -> dict:
    code, out, _ = await _run("pdfinfo", source, timeout=60)
    if code != 0:
        raise IngestError("This PDF could not be opened.")
    facts = dict(line.split(":", 1) for line in out.decode("utf-8", "replace").splitlines()
                 if ":" in line)
    try:
        count = int(facts.get("Pages", "0").strip())
    except ValueError:
        count = 0
    if not count:
        raise IngestError("This PDF has no pages.")
    if count > MAX_PAGES:
        raise IngestError(f"This PDF has {count} pages; the most a picture book can have is {MAX_PAGES}.")
    size = re.search(r"([\d.]+)\s*x\s*([\d.]+)", facts.get("Page size", ""))
    wide = bool(size) and float(size.group(1)) > float(size.group(2)) * 1.15
    booklet = await is_booklet(source, count, name, wide)
    pages_dir = os.path.join(work, "pages")
    os.makedirs(pages_dir)
    say(f"Drawing {count * 2 if booklet else count} pages")
    # A booklet's side is two pages: drawn so that each page, once the side
    # is cut in half, is as tall as a page drawn alone.
    scale = ["-scale-to-y", str(PAGE_LONG_SIDE), "-scale-to-x", "-1"] if booklet \
        else ["-scale-to", str(PAGE_LONG_SIDE)]
    code, _, err = await _run(
        "pdftoppm", "-jpeg", "-jpegopt", "quality=90,progressive=y", *scale,
        source, os.path.join(pages_dir, "side"), timeout=3600)
    if code != 0:
        _LOG.warning("pdftoppm failed: %s", err.decode("utf-8", "replace")[-400:])
        raise IngestError("This PDF's pages could not be drawn.")
    drawn = sorted(os.listdir(pages_dir), key=_natural)
    if not drawn:
        raise IngestError("This PDF's pages could not be drawn.")
    loop = asyncio.get_running_loop()
    if booklet:
        say("Putting the booklet's pages back in reading order")
        pages = await loop.run_in_executor(None, _split_sides, pages_dir, drawn)
    else:
        pages = []
        for index, drawn_name in enumerate(drawn, 1):
            final = f"{index:03d}.jpg"
            os.replace(os.path.join(pages_dir, drawn_name), os.path.join(pages_dir, final))
            with Image.open(os.path.join(pages_dir, final)) as picture:
                width, height = picture.size
            pages.append({"image": f"pages/{final}", "w": width, "h": height})
    # Where each word sits, so a finger held on a word can have it read out.
    sides = await _pdf_sides(source)
    per_page = _split_words(sides) if booklet and len(sides) == count else sides
    os.makedirs(os.path.join(work, "words"), exist_ok=True)
    for index, words in enumerate(per_page[:len(pages)]):
        if words:
            words_name = f"words/{index + 1:03d}.json"
            with open(os.path.join(work, words_name), "w", encoding="utf-8") as fh:
                json.dump(words[:5000], fh, ensure_ascii=False, separators=(",", ":"))
            pages[index]["words"] = words_name
    title = _named(facts.get("Title", ""))
    book = {"kind": "pages", "shelf": "kids", "pages": pages, "layout": _layout(pages),
            "booklet": booklet,
            "title": title if len(title) > 2 else meta.get("title") or "Untitled",
            "author": meta.get("author") or _named(facts.get("Author", "")),
            "series": meta.get("series", ""), "number": meta.get("number")}
    book.update(make_cover(os.path.join(work, pages[0]["image"]), work))
    return book


def _comic_info(archive: zipfile.ZipFile) -> dict:
    name = next((n for n in archive.namelist() if n.lower().endswith("comicinfo.xml")), None)
    if not name or archive.getinfo(name).file_size > 1024 * 1024:
        return {}
    try:
        root = ElementTree.fromstring(archive.read(name))
    except ElementTree.ParseError:
        return {}
    found = {el.tag.lower(): (el.text or "").strip() for el in root}
    out = {"title": clean_text(found.get("title")), "series": clean_text(found.get("series")),
           "author": clean_text(found.get("writer"))}
    if found.get("number", "").replace(".", "", 1).isdigit():
        out["number"] = float(found["number"])
    rating = found.get("agerating", "").lower()
    if any(word in rating for word in ("mature", "adult", "17", "18", "teen", "ma15", "x18")):
        out["shelf"] = "grownups"
    return {k: v for k, v in out.items() if v not in ("", None)}


def _build_images_sync(source: str, work: str, meta: dict) -> dict:
    with zipfile.ZipFile(source) as archive:
        names = sorted((n for n in archive.namelist()
                        if n.lower().endswith(IMAGE_TYPES) and not os.path.basename(n).startswith(".")
                        and "__macosx" not in n.lower()), key=_natural)
        if not names:
            raise IngestError("There are no pictures in this file.")
        if len(names) > MAX_PAGES:
            raise IngestError(f"This has {len(names)} pictures; the most a book can have is {MAX_PAGES}.")
        pages_dir = os.path.join(work, "pages")
        os.makedirs(pages_dir)
        pages = []
        for index, name in enumerate(names, 1):
            if archive.getinfo(name).file_size > MAX_IMAGE_BYTES:
                raise IngestError("One of the pictures is too large.")
            final = f"{index:03d}.jpg"
            try:
                width, height = _save_picture(io.BytesIO(archive.read(name)),
                                              os.path.join(pages_dir, final), PAGE_LONG_SIDE)
            except Exception:  # noqa: BLE001 - any unreadable picture is the same answer
                raise IngestError(f"Picture {index} could not be read.") from None
            pages.append({"image": f"pages/{final}", "w": width, "h": height})
        info = _comic_info(archive)
    book = {"kind": "pages", "shelf": info.get("shelf", "kids"), "pages": pages,
            "layout": _layout(pages),
            "title": info.get("title") or meta.get("title") or "Untitled",
            "author": info.get("author") or meta.get("author", ""),
            "series": info.get("series") or meta.get("series", ""),
            "number": info.get("number", meta.get("number"))}
    book.update(make_cover(os.path.join(work, pages[0]["image"]), work))
    return book


# -- words ---------------------------------------------------------------------

def _store_chapters(parsed: dict, work: str) -> list[dict]:
    os.makedirs(os.path.join(work, "chapters"), exist_ok=True)
    chapters = []
    for index, chapter in enumerate(parsed["chapters"], 1):
        name = f"chapters/{index:03d}.html"
        with open(os.path.join(work, name), "w", encoding="utf-8") as fh:
            fh.write(chapter["html"])
        chapters.append({"title": clean_text(chapter["title"], 120) or f"Part {index}",
                         "file": name, "words": chapter["words"]})
    if not chapters:
        raise IngestError("There are no words in this book.")
    return chapters


def _build_text_sync(source: str, work: str, meta: dict, extension: str) -> dict:
    counter = [0]

    def save_image(hint: str, data: bytes):
        if len(data) > MAX_IMAGE_BYTES or counter[0] >= 400:
            return None
        counter[0] += 1
        os.makedirs(os.path.join(work, "images"), exist_ok=True)
        name = f"images/{counter[0]:03d}.jpg"
        try:
            _save_picture(io.BytesIO(data), os.path.join(work, name), 1600)
        except Exception:  # noqa: BLE001
            return None
        return name

    if extension == ".epub":
        try:
            parsed = texts.read_epub(source, save_image)
        except (KeyError, StopIteration, zipfile.BadZipFile, ElementTree.ParseError, ValueError):
            raise IngestError("This EPUB could not be opened.") from None
    else:
        with open(source, encoding="utf-8", errors="replace") as fh:
            parsed = texts.read_markdown(fh.read(32 * 1024 * 1024))
    book = {"kind": "novel", "shelf": "grownups",
            "title": _named(parsed["title"]) or meta.get("title") or "Untitled",
            "author": _named(parsed["author"]) or meta.get("author", ""),
            "series": meta.get("series", ""), "number": meta.get("number"),
            "chapters": _store_chapters(parsed, work)}
    if parsed.get("cover"):
        try:
            book.update(_cover_from(io.BytesIO(parsed["cover"]), work))
        except Exception:  # noqa: BLE001 - a book without a cover is still a book
            pass
    return book


# -- a book made for this app --------------------------------------------------

def _member(archive: zipfile.ZipFile, base: str, relative) -> zipfile.ZipInfo | None:
    """The archive member a book.json names, or None. Never a path on disk."""
    if not isinstance(relative, str) or not relative or relative.startswith(("/", "\\")):
        return None
    parts = [p for p in relative.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        return None
    try:
        return archive.getinfo("/".join(([base] if base else []) + parts))
    except KeyError:
        return None


def _copy_member(archive, info, target: str, limit: int) -> None:
    if info.file_size > limit:
        raise IngestError("A file inside this book is too large.")
    with archive.open(info) as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)


async def build_package(source: str, work: str, meta: dict, say) -> dict:
    loop = asyncio.get_running_loop()
    with zipfile.ZipFile(source) as archive:
        manifest = next((n for n in sorted(archive.namelist(), key=len)
                         if os.path.basename(n) == "book.json" and n.count("/") <= 1), None)
        if manifest is None:
            raise IngestError("There is no book.json in this file.")
        base = os.path.dirname(manifest)
        if archive.getinfo(manifest).file_size > 8 * 1024 * 1024:
            raise IngestError("This book's book.json is too large.")
        try:
            wanted = json.loads(archive.read(manifest))
        except ValueError:
            raise IngestError("This book's book.json is not valid JSON.") from None
        if not isinstance(wanted, dict):
            raise IngestError("This book's book.json is not a book.")
        named = {"title": clean_text(wanted.get("title")) or meta.get("title", ""),
                 "author": clean_text(wanted.get("author")),
                 "series": clean_text(wanted.get("series")) or meta.get("series", ""),
                 "number": wanted.get("number") if isinstance(wanted.get("number"), (int, float))
                 else meta.get("number")}
        kind = wanted.get("kind")
        if kind == "video":
            info = _member(archive, base, wanted.get("video"))
            if info is None or not info.filename.lower().endswith(VIDEO_TYPES):
                raise IngestError("This book names a video that is not in the file.")
            scratch = os.path.join(work, "source" + os.path.splitext(info.filename)[1].lower())
            say("Unpacking the video")
            await loop.run_in_executor(None, _copy_member, archive, info, scratch,
                                       MAX_PACKAGE_VIDEO_BYTES)
            try:
                book = await build_video(scratch, work, named, say, wanted.get("pages"))
            finally:
                if os.path.exists(scratch):
                    os.unlink(scratch)
            _video_extras(archive, base, wanted, work, book["video"])
        elif kind == "pages":
            say("Putting the pages in")
            book = await loop.run_in_executor(None, _package_pages, archive, base, wanted,
                                              work, named)
        elif kind == "novel":
            book = await loop.run_in_executor(None, _package_novel, archive, base, wanted,
                                              work, named)
        else:
            raise IngestError('This book\'s book.json needs "kind": "video", "pages" or "novel".')
        cover = _member(archive, base, wanted.get("cover"))
        if cover is not None and cover.filename.lower().endswith(IMAGE_TYPES) \
                and cover.file_size <= MAX_IMAGE_BYTES:
            try:
                book.update(_cover_from(io.BytesIO(archive.read(cover)), work))
            except Exception:  # noqa: BLE001
                pass
    if wanted.get("shelf") in ("kids", "grownups"):
        book["shelf"] = wanted["shelf"]
    return book


def _video_extras(archive, base: str, wanted: dict, work: str, video: dict) -> None:
    """What only a book made for this app can say about its video.

    `music`: the score as its own file. The reader plays it on a loop of its
    own, so it carries on while a page waits to be turned. `music_stops_at`:
    the second the video's own ending takes over from it. `music_under`: how
    much of the music is left under the reading voice (1 is all of it).
    A page's `hold`: [from, to] inside that page, a stretch the reader loops
    while it waits, so the picture keeps moving.
    """
    score = _member(archive, base, wanted.get("music"))
    if score is not None and score.filename.lower().endswith(AUDIO_TYPES):
        name = "music" + os.path.splitext(score.filename)[1].lower()
        _copy_member(archive, score, os.path.join(work, name), MAX_AUDIO_BYTES)
        video["music"] = name
        stops = wanted.get("music_stops_at")
        if isinstance(stops, (int, float)) and not isinstance(stops, bool) \
                and 0 < stops <= video["duration"]:
            video["music_stops_at"] = round(float(stops), 2)
        under = wanted.get("music_under")
        if isinstance(under, (int, float)) and not isinstance(under, bool) and 0.05 <= under <= 1:
            video["music_under"] = round(float(under), 2)
        waiting = wanted.get("music_waiting")
        if isinstance(waiting, (int, float)) and not isinstance(waiting, bool) and 0.05 <= waiting <= 1:
            video["music_waiting"] = round(float(waiting), 2)
    for given in wanted.get("pages") or []:
        hold = given.get("hold") if isinstance(given, dict) else None
        if not (isinstance(hold, list) and len(hold) == 2
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in hold)):
            continue
        for page in video["pages"]:
            try:
                same = abs(page["start"] - float(given["start"])) < 0.02
            except (KeyError, TypeError, ValueError):
                same = False
            # Inside its own page, and long enough to be a loop and not a stutter.
            if same and page["start"] < hold[0] and hold[1] <= page["end"] + 0.05 \
                    and hold[1] - hold[0] >= 0.5:
                page["hold"] = [round(float(hold[0]), 3), round(float(min(hold[1], page["end"])), 3)]


def _package_pages(archive, base: str, wanted: dict, work: str, named: dict) -> dict:
    listed = wanted.get("pages")
    if not isinstance(listed, list) or not listed:
        raise IngestError("This book's book.json lists no pages.")
    if len(listed) > MAX_PAGES:
        raise IngestError(f"The most pages a book can have is {MAX_PAGES}.")
    os.makedirs(os.path.join(work, "pages"))
    os.makedirs(os.path.join(work, "audio"))
    pages = []
    for index, entry in enumerate(listed, 1):
        entry = {"image": entry} if isinstance(entry, str) else entry
        if not isinstance(entry, dict):
            raise IngestError(f"Page {index} is not written as a page.")
        info = _member(archive, base, entry.get("image"))
        if info is None or not info.filename.lower().endswith(IMAGE_TYPES) \
                or info.file_size > MAX_IMAGE_BYTES:
            raise IngestError(f"Page {index} names a picture that is not in the file.")
        final = f"pages/{index:03d}.jpg"
        try:
            width, height = _save_picture(io.BytesIO(archive.read(info)),
                                          os.path.join(work, final), PAGE_LONG_SIDE)
        except Exception:  # noqa: BLE001
            raise IngestError(f"Page {index}'s picture could not be read.") from None
        page = {"image": final, "w": width, "h": height}
        words = entry.get("text")
        if isinstance(words, str) and words.strip():
            page["text"] = "\n".join(clean_text(line, 400) for line in words.splitlines())[:4000]
        sound = _member(archive, base, entry.get("audio"))
        if sound is not None and sound.filename.lower().endswith(AUDIO_TYPES):
            name = f"audio/{index:03d}{os.path.splitext(sound.filename)[1].lower()}"
            _copy_member(archive, sound, os.path.join(work, name), MAX_AUDIO_BYTES)
            page["audio"] = name
        pages.append(page)
    layout = wanted.get("layout") if wanted.get("layout") in ("single", "spread") else _layout(pages)
    book = dict(named, kind="pages", shelf="kids", pages=pages, layout=layout)
    book["title"] = book["title"] or "Untitled"
    book.update(make_cover(os.path.join(work, pages[0]["image"]), work))
    return book


def _package_novel(archive, base: str, wanted: dict, work: str, named: dict) -> dict:
    listed = wanted.get("chapters")
    if not isinstance(listed, list) or not listed:
        raise IngestError("This book's book.json lists no chapters.")
    chapters = []
    for index, entry in enumerate(listed[:2000], 1):
        entry = {"file": entry} if isinstance(entry, str) else entry
        info = _member(archive, base, entry.get("file")) if isinstance(entry, dict) else None
        if info is None or info.file_size > texts.MAX_CHAPTER_BYTES:
            raise IngestError(f"Chapter {index} names a file that is not in the book.")
        source = archive.read(info).decode("utf-8", "replace")
        if info.filename.lower().endswith(TEXT_TYPES):
            title, source = texts.front_matter(source)
            chapter = texts.markdown_chapter(source)
            body, words = chapter["html"], chapter["words"]
            title = title or chapter["title"]
        else:
            body, words = texts.clean_html(source)
            title = ""
        chapters.append({"title": clean_text(entry.get("title"), 120) or title,
                         "html": body, "words": words})
    book = dict(named, kind="novel", shelf="grownups",
                chapters=_store_chapters({"chapters": chapters}, work))
    book["title"] = book["title"] or "Untitled"
    return book


# -- the one way in --------------------------------------------------------------

def _is_package(path: str) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return any(os.path.basename(n) == "book.json" and n.count("/") <= 1
                       for n in archive.namelist())
    except zipfile.BadZipFile:
        raise IngestError("This file could not be opened.") from None


async def ingest(library: Library, source: str, name: str, say) -> dict:
    """Build a book from `source` (called `name` by its owner) and shelve it."""
    extension = os.path.splitext(name)[1].lower()
    if extension not in ACCEPTED:
        raise IngestError("BRUH Books can read videos, PDFs, EPUBs, comic archives and "
                          "Markdown, and this is none of those.")
    meta = guess_from_name(name)
    work = library.work_dir()
    loop = asyncio.get_running_loop()
    try:
        if extension in VIDEO_TYPES:
            book = await build_video(source, work, meta, say)
        elif extension == ".pdf":
            book = await build_pdf(source, work, meta, say, name)
        elif extension in ARCHIVE_TYPES:
            if await loop.run_in_executor(None, _is_package, source):
                book = await build_package(source, work, meta, say)
            else:
                say("Putting the pages in")
                book = await loop.run_in_executor(None, _build_images_sync, source, work, meta)
        else:
            say("Reading the chapters")
            book = await loop.run_in_executor(None, _build_text_sync, source, work, meta,
                                              extension)
        if book["kind"] != "video":
            # The file a book was made from stays with it: a PDF's pages are
            # pictures now, and the PDF itself is not ours to throw away.
            say("Finishing")
            await loop.run_in_executor(None, shutil.copyfile, source,
                                       os.path.join(work, "original" + extension))
        return library.add(work, book)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
