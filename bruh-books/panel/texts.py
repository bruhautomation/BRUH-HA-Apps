"""Turn an EPUB or a Markdown file into chapters the reader can show.

Everything a book carries ends up inside this app's own page, so nothing
from a book is trusted: `clean_html` keeps a short list of tags and
attributes and drops the rest, script and style content included. An image
is kept only when the caller could resolve it to a file it copied itself.
"""
from __future__ import annotations

import html
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

KEEP = {
    "p", "br", "hr", "em", "strong", "i", "b", "u", "s", "sup", "sub", "small",
    "blockquote", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "pre", "code", "span", "div", "figure", "figcaption", "img", "table",
    "thead", "tbody", "tr", "td", "th", "a", "cite", "q", "dl", "dt", "dd",
}
VOID = {"br", "hr", "img"}
DROP_WITH_CONTENT = {"script", "style", "head", "title", "svg", "math", "iframe",
                     "object", "embed", "form", "noscript", "template", "nav"}
MAX_CHAPTER_BYTES = 4 * 1024 * 1024
MAX_MEMBER_BYTES = 64 * 1024 * 1024
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".gif", ".webp")


class _Cleaner(HTMLParser):
    def __init__(self, image_for):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.open: list[str] = []
        self.image_for = image_for
        self.words = 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in KEEP:
            return
        attrs = dict(attrs)
        if tag == "img":
            src = self.image_for(attrs.get("src") or "") if self.image_for else None
            if src:
                alt = html.escape(attrs.get("alt") or "", quote=True)
                self.out.append(f'<img src="{html.escape(src, quote=True)}" alt="{alt}">')
            return
        extra = ""
        if tag in ("div", "span", "p", "blockquote"):
            # Classes are kept for a few layouts worth styling; the value is
            # reduced to plain names so it cannot carry anything else.
            names = re.findall(r"[A-Za-z][A-Za-z0-9_-]{0,30}", attrs.get("class") or "")[:4]
            if names:
                extra = f' class="{" ".join("x-" + n for n in names)}"'
        self.out.append(f"<{tag}{extra}>")
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1)
        elif tag in KEEP and tag not in VOID and not self.skip and self.open:
            self.out.append(f"</{self.open.pop()}>")

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in KEEP or tag in VOID or tag not in self.open:
            return
        while self.open:
            last = self.open.pop()
            self.out.append(f"</{last}>")
            if last == tag:
                break

    def handle_data(self, data):
        if self.skip:
            return
        self.words += len(data.split())
        self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        return "".join(self.out)


def clean_html(source: str, image_for=None) -> tuple[str, int]:
    """(safe html, word count). `image_for(src)` answers a URL or None."""
    cleaner = _Cleaner(image_for)
    cleaner.feed(source[:MAX_CHAPTER_BYTES])
    cleaner.close()
    return cleaner.result(), cleaner.words


def _first_heading(source: str) -> str:
    match = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", source, re.S | re.I)
    if not match:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()[:120]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER_BYTES:
        raise ValueError("a file inside the book is too large")
    return archive.read(info)


def read_epub(path: str, save_image) -> dict:
    """An EPUB's title, author, cover and chapters.

    `save_image(name_hint, data)` stores an image and answers the URL to use
    for it (relative to the book), or None to leave the image out.
    """
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        container = ElementTree.fromstring(_read_member(archive, "META-INF/container.xml"))
        opf_path = next(el.attrib["full-path"] for el in container.iter()
                        if _local(el.tag) == "rootfile")
        opf = ElementTree.fromstring(_read_member(archive, opf_path))
        base = posixpath.dirname(opf_path)

        def full(href: str) -> str:
            return posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))

        meta = {"title": "", "author": ""}
        cover_id = ""
        for el in opf.iter():
            tag = _local(el.tag)
            if tag == "title" and not meta["title"]:
                meta["title"] = (el.text or "").strip()
            elif tag == "creator" and not meta["author"]:
                meta["author"] = (el.text or "").strip()
            elif tag == "meta" and el.attrib.get("name") == "cover":
                cover_id = el.attrib.get("content", "")
        manifest, cover_href, toc_titles = {}, "", {}
        for el in opf.iter():
            if _local(el.tag) != "item":
                continue
            manifest[el.attrib.get("id", "")] = el.attrib
            if "cover-image" in el.attrib.get("properties", "") or el.attrib.get("id") == cover_id:
                cover_href = el.attrib.get("href", "")
        # Chapter names from the navigation document or the NCX, by file.
        for item in manifest.values():
            href = full(item.get("href", ""))
            if href not in names:
                continue
            if "nav" in item.get("properties", ""):
                text = _read_member(archive, href).decode("utf-8", "replace")
                for target, label in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', text, re.S):
                    key = posixpath.normpath(posixpath.join(posixpath.dirname(href),
                                                            unquote(target.split("#")[0])))
                    toc_titles.setdefault(key, html.unescape(re.sub(r"<[^>]+>", "", label)).strip())
            elif item.get("media-type") == "application/x-dtbncx+xml":
                ncx = ElementTree.fromstring(_read_member(archive, href))
                for point in ncx.iter():
                    if _local(point.tag) != "navPoint":
                        continue
                    label = next((t.text for t in point.iter() if _local(t.tag) == "text"), "")
                    src = next((c.attrib.get("src", "") for c in point.iter()
                                if _local(c.tag) == "content"), "")
                    key = posixpath.normpath(posixpath.join(posixpath.dirname(href),
                                                            unquote(src.split("#")[0])))
                    toc_titles.setdefault(key, (label or "").strip())

        saved: dict[str, str | None] = {}

        def image_from(doc_path: str):
            def resolve(src: str):
                if not src or src.startswith(("data:", "http:", "https:", "//")):
                    return None
                target = posixpath.normpath(posixpath.join(posixpath.dirname(doc_path),
                                                           unquote(src.split("#")[0])))
                if target not in names or not target.lower().endswith(IMAGE_TYPES):
                    return None
                if target not in saved:
                    saved[target] = save_image(posixpath.basename(target),
                                               _read_member(archive, target))
                return saved[target]
            return resolve

        chapters = []
        for el in opf.iter():
            if _local(el.tag) != "itemref":
                continue
            item = manifest.get(el.attrib.get("idref", ""))
            # linear="no" is the cover page and the like: the shelf shows the
            # cover, and a reader paging forward should not meet it again.
            if not item or "nav" in item.get("properties", "") \
                    or el.attrib.get("linear") == "no":
                continue
            doc = full(item.get("href", ""))
            if doc not in names:
                continue
            source = _read_member(archive, doc).decode("utf-8", "replace")
            body, words = clean_html(source, image_from(doc))
            if not words and ("<img" not in body or not chapters):
                continue          # nothing to read, or a picture before the book begins
            title = toc_titles.get(doc) or _first_heading(source) or ""
            chapters.append({"title": title, "html": body, "words": words})
        cover = None
        if cover_href and full(cover_href) in names:
            cover = _read_member(archive, full(cover_href))
        return {"title": meta["title"], "author": meta["author"], "cover": cover,
                "chapters": chapters}


def front_matter(text: str) -> tuple[str, str]:
    """(the title it gives, the text after it) for a Markdown file."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")     # Windows' mark and line ends
    front = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not front:
        return "", text
    named = re.search(r'^title:\s*"?(.*?)"?\s*$', front.group(1), re.M)
    return named.group(1) if named else "", text[front.end():]


def markdown_chapter(text: str) -> dict:
    """One piece of Markdown as a chapter, called what its first heading says."""
    import markdown  # py3-markdown in the image; imported here so EPUB needs none

    rendered = markdown.markdown(text, extensions=["extra", "sane_lists", "smarty"])
    body, words = clean_html(rendered)
    return {"title": _first_heading(rendered), "html": body, "words": words}


def read_markdown(text: str) -> dict:
    """A Markdown manuscript: split into chapters at its top-level headings.

    One heading above all the others is the book's title, and the chapters
    are the headings under it. The title is also the first heading when only
    the next heading follows it. A manuscript that opens with "# Chapter One"
    and its text names no title, and is called what its file is called.
    """
    title, text = front_matter(text)
    # In a block of code, "# …" is a comment and not a heading.
    code = [m.span() for m in re.finditer(r"^(```|~~~).*?^\1", text, re.M | re.S)]
    headings = [(len(m.group(1)), m.start(), m.end()) for m in
                re.finditer(r"^(#{1,3})[ \t]+\S.*$", text, re.M)
                if not any(start < m.start() < end for start, end in code)]
    parts, opening = [text], False
    if headings:
        level, start, end = headings[0]
        top = min(depth for depth, _, _ in headings)
        same = [h for h in headings if h[0] == top]
        first = markdown_chapter(text[start:end])["title"]
        if level == top and len(same) == 1:
            if len(headings) > 1 and title.lower() in ("", first.lower()):
                top = min(depth for depth, _, _ in headings[1:])
                opening = True
            title = title or first
        elif level == top and not text[end:headings[1][1]].strip():
            title = title or first
        cuts = [0] + [at for depth, at, _ in headings if depth == top] + [len(text)]
        parts = [p for p in (text[a:b] for a, b in zip(cuts, cuts[1:])) if p.strip()]
    if opening and not re.search(r"\w", text[:start] + text[end:headings[1][1]]):
        parts = parts[1:]            # a title and nothing more: the cover says it
    chapters = [chapter for chapter in map(markdown_chapter, parts) if chapter["words"]]
    return {"title": title, "author": "", "cover": None, "chapters": chapters}
