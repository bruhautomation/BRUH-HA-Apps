"""What Claude Code's sign-in commands print, read back.

`engine.SetupTokenFlow` drives `claude auth login` and `claude setup-token` on
a pty; this is how the sign-in link, the token and the reason for a refusal
are found in what they draw there.
"""
from __future__ import annotations

import re

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|[\r\x08]")


def strip_ansi(text: str, sep: str = "") -> str:
    """Remove the terminal's own control sequences.

    `sep` is what each sequence becomes, and the two callers want different
    answers. For anything a person reads, "" is right: the CLI draws a run
    of spaces as one cursor-forward, so joining is what puts the sentence
    back together. For finding a TOKEN it is fatally wrong — see
    `find_oauth_token`.
    """
    return ANSI_RE.sub(sep, text)
URL_RE = re.compile(r"https://[^\s\"'\x00-\x1f]+")
# characters legal inside the OAuth authorize URL (used to stitch hard-wrapped lines)
URL_CHARS_RE = re.compile(r"^[A-Za-z0-9&?=%._~:/#+\-]+$")
OAUTH_TOKEN_RE = re.compile(r"sk-ant-oat\d{2}-[A-Za-z0-9_\-]{20,}")
# Post-code failure markers, observed from the real CLI: on a failed exchange
# it prints e.g. "OAuth error: Request failed with status code 400Press Enter
# to retry." and BLOCKS waiting for Enter. (\s* because the pty renderer
# sometimes draws spaces as cursor movements that ANSI-stripping removes.)
RETRY_RE = re.compile(r"Press\s*Enter\s*to\s*retry", re.IGNORECASE)
OAUTH_ERR_RE = re.compile(r"OAuth error:[^\n]*?(?=Press\s*Enter|$)", re.IGNORECASE)
# `claude auth login` on a code it will not take, before it exits.
LOGIN_REFUSED_RE = re.compile(r"(?:Couldn't log in|Login failed):\s*([^\n]+)")


def find_oauth_token(buf: str) -> str:
    """The `sk-ant-oat…` token from pty output, cut where its line ends.

    `buf` must be the output with escape sequences turned into SEPARATORS
    (`strip_ansi(text, "\n")`), never the display copy. `setup-token` prints
    the token as its own Ink element and the sentence "Store this token
    securely." as the next one, and Ink separates them by POSITIONING the
    cursor rather than by writing a newline. Stripping that escape to
    nothing glues the two together, and every character of `Store` is legal
    in the token's own alphabet — so the greedy match ran straight on into
    the prose and saved `sk-ant-oat01-…Store`.

    Nothing about the token itself can catch that: `sk-ant-oat` appears
    nowhere in the CLI bundle (the prefix and the length come from the
    server), so a length bound would be a number we invented, and it would
    be wrong the day the server changes one. The boundary is real and it is
    the escape sequence we were deleting.
    """
    match = OAUTH_TOKEN_RE.search(buf)
    return match.group(0) if match else ""


def extract_oauth_url(buf: str, settled: bool = False) -> str:
    """Find the complete OAuth authorize URL in (possibly wrapped) pty output.

    Two defenses against terminal hard-wrapping:
    - if a URL match runs to the end of its line, stitch on following lines
      that consist purely of URL characters (wrap continuations);
    - reject any candidate that lost its query string — showing a bare
      origin sends the user to "Invalid OAuth Request: Missing redirect_uri".
      Any query will do: Claude Code 2.1.358 prints `authorize?<one opaque
      word>`, with no `=` in it, and asking for one left the panel on
      "Preparing sign-in…" for ever.

    A link at the very end of `buf` may be half of one (a read ends
    anywhere), so it counts only once something follows it, or when the
    caller says the output has gone quiet (`settled`).
    """
    candidates = []
    lines = [ln.strip() for ln in buf.split("\n")]
    for i, line in enumerate(lines):
        match = URL_RE.search(line)
        if not match:
            continue
        url = match.group(0)
        j = i + 1
        ends_line = line.endswith(url)
        if ends_line:
            while j < len(lines) and lines[j] and URL_CHARS_RE.match(lines[j]):
                url += lines[j]
                j += 1
        if ends_line and j >= len(lines) and not settled:
            continue
        url = url.rstrip(".,)\"'")
        if any(h in url for h in ("oauth", "claude.ai", "console.anthropic.com")):
            candidates.append(url)
    complete = [u for u in candidates if u.partition("?")[2]]
    return max(complete, key=len) if complete else ""
