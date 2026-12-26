"""What a shell command line runs, read from its text: for the hooks that
stand in front of the Bash tool.

`parts` splits a line where the shell would split it. `commands` goes on to
the words of each command, so a rule can be about the program and its
arguments and never about the text of the line: quotes, comments and
redirections are taken off, a document handed to a program is not read as
commands, what a substitution, a subshell or `bash -c` runs is read in its
turn, and a variable the same line sets to plain text is filled in.

Nothing here runs anything or reads a file, and a line that does not parse is
read as well as it can be. The hook that asks has other decisions to make, so
the work is bounded: `commands` raises `TooMuch` at its bound, and `named` reads
a line of any length for the few commands that name what the caller asks about.
"""
from __future__ import annotations

import os
import re

# One command of a line: quoted text is never split.
PART_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|(&&|\|\||[;\n|&])"
                     r"|[^'\"\\;\n|&]+|.", re.S)
# A word of a command, and what its quotes and backslashes leave of it.
WORD_RE = re.compile(r"(?:'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|[^'\"\\ \t\r\n]+)+", re.S)
QUOTE_RE = re.compile(r"'([^']*)'|\"((?:\\.|[^\"\\])*)\"|\\(.)", re.S)
# Text nothing in `_unfold` stops at, outside double quotes and inside them.
RUN_RE = re.compile(r"[^\\'\"$`#()\n|<>&]+")
QUOTED_RE = re.compile(r"[^\\\"$`]+")

HEREDOC_RE = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|(\\?)([^\s;|&<>()'\"\\]+))")
REDIRECT_RE = re.compile(r"&>>?|[<>]&(?:\d+-?|-)|[<>]&|<<<|>>|>\||<>|[<>]")
ASSIGN_RE = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
VARIABLE_RE = re.compile(r"\$(\x03?)(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
# A sum is not a command, and its << starts no document. A sum ends before the
# next one starts, so the text is walked once.
SUM_RE = re.compile(r"\$?\(\((?:(?!//|\(\()[\w\s+*/%<>=!&|?:;,$(){}^~-])*?\)\)")
ANSI_RE = re.compile(r"\$'((?:\\.|[^'\\])*)'", re.S)
AMOUNT_RE = re.compile(r"\d+(?:\.\d+)?[smhd]?")

# Marks `_unfold` leaves for `commands`: a redirection, whose next word is a
# file, and a document, followed by its number. An unquoted variable gets
# \x03 after its `$`, because the shell splits only that one into words, and a
# command whose output goes to the next one ends in \x04.
_REDIRECT, _DOCUMENT, _LOOSE, _PIPED = "\x01", "\x02", "\x03", "\x04"
_MARKS = str.maketrans("", "", _REDIRECT + _DOCUMENT + _LOOSE + _PIPED)

SHELLS = frozenset({"bash", "sh", "ash", "dash", "zsh"})
_DECLARE = frozenset({"export", "declare", "local", "readonly", "typeset"})
# Words that stand in front of the command they run.
_BEFORE = frozenset({
    "if", "then", "elif", "else", "while", "until", "do", "!", "{", "time",
    "sudo", "env", "exec", "command", "builtin", "nohup", "nice", "ionice",
    "timeout", "stdbuf", "setsid", "xargs", "su-exec", "busybox",
    "coproc"})
_TAKES_NAME = frozenset({"su-exec"})
MAX_DEPTH = 6
MAX_CHARS = 50_000      # of a line, before anything is read
MAX_VALUE = 8_000       # of a variable; a longer one is not known
MAX_WORK = 300_000      # characters read or filled in, and what each costs:
PART_COSTS, WORD_COSTS = 30, 10
WORK_A_CHAR = 5         # what `named` may spend, beside MAX_WORK


class TooMuch(Exception):
    """The line takes more work to read than a hook may spend on it."""


def parts(command: str) -> list[str]:
    """The commands of one line, split where the shell would split them."""
    out, start = [], 0
    for match in PART_RE.finditer(command):
        if match.group(1):
            out.append(command[start:match.start()])
            start = match.end()
    return out + [command[start:]]


def _document_end(text: str, start: int, tag: str, dash: str) -> tuple[int, int]:
    """Where the document whose body starts at `start` ends: the end of its
    body, and of the line that closes it."""
    while start < len(text):
        end = text.find("\n", start)
        end = len(text) if end < 0 else end
        line = text[start:end].rstrip(" \t")
        if (line.lstrip("\t") if dash else line) == tag:
            return start, end
        start = end + 1
    return len(text), len(text)


def _split(part: str) -> list[str]:
    """`shlex.split`, in one walk however long a word is."""
    if WORD_RE.sub("", part).strip():
        return part.split()     # a quote nothing closes
    return [QUOTE_RE.sub(
        lambda m: m[1] if m[1] is not None else m[3] if m[3] is not None
        else re.sub(r'\\(["\\])', r"\1", m[2]), word) if "'" in word
        or '"' in word or "\\" in word else word
        for word in WORD_RE.findall(part)]


def _unfold(text: str, document: bool = False) -> tuple[list[str], list[tuple[str, bool]], list[str]]:
    """`(lines, documents, ticked)`, in one walk: the text without its
    comments, substitutions and documents, then what each `$(` runs, however
    deep it stands; each document with whether the shell reads it for
    substitutions; and what stands in backticks, still to be read. With
    `document`, the text is a document's own."""
    documents: list[tuple[str, bool]] = []
    ticked: list[str] = []
    waiting: list[tuple[str, str, bool]] = []
    # Around each open substitution: its text, whether a double quote is open
    # in it, and the brackets it has open.
    out: list[str] = []
    quoted, brackets = document, 0
    around: list[tuple[list[str], bool, int]] = []
    lines = [out]
    i = 0
    while i < len(text):
        if run := (QUOTED_RE if quoted else RUN_RE).match(text, i):
            out.append(run[0])
            i = run.end()
            continue
        char = text[i]
        if char == "\\":
            if text[i + 1:i + 2] != "\n":
                out.append(text[i:i + 2])
            i += 2
        elif char == ")" and around and not brackets and not quoted:
            out, quoted, brackets = around.pop()
            i += 1
        elif char == "'" and not quoted:
            end = text.find("'", i + 1)
            end = len(text) if end < 0 else end + 1
            out.append(text[i:end])
            i = end
        elif char == '"' and not (document and not around):
            quoted = not quoted
            out.append(char)
            i += 1
        elif text.startswith("$(", i) or (
                not quoted and text[i:i + 2] in ("<(", ">(")):
            out.append("$()" if quoted else "'$()'")
            around.append((out, quoted, brackets))
            out, quoted, brackets = [], False, 0
            lines.append(out)
            i += 2
        elif char == "`":
            end = i + 1
            while end < len(text) and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            ticked.append(text[i + 1:end])
            out.append("$()" if quoted else "'$()'")
            i = end + 1
        elif quoted:
            out.append(char)
            i += 1
        elif char == "$" and (said := ANSI_RE.match(text, i)):
            out.append("'" + said[1].replace("\\'", "'").replace(
                "'", "'\"'\"'") + "'")
            i = said.end()
        elif char == "|" and "|" not in (text[i - 1:i], text[i + 1:i + 2]):
            out.append(_PIPED + char)
            i += 1
        elif char == "$":
            out.append(char + _LOOSE)
            i += 1
        elif char == "#" and (not i or text[i - 1] in " \t\n;|&()"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif char in "()":
            brackets = brackets + 1 if char == "(" else max(brackets - 1, 0)
            out.append(";")
            i += 1
        elif char == "\n" and waiting:
            for dash, tag, plain in waiting:
                body, end = _document_end(text, i + 1, tag, dash)
                documents.append((text[i + 1:body], plain))
                i = end
            waiting = []
            out.append("\n")
        elif not text.startswith("<<<", i) and (doc := HEREDOC_RE.match(text, i)):
            tag = next(g for g in (doc[2], doc[3], doc[5]) if g)
            out.append(f" {_DOCUMENT}{len(documents) + len(waiting)} ")
            waiting.append((doc[1], tag, bool(doc[5]) and not doc[4]))
            i = doc.end()
        elif char in "<>&" and (sign := REDIRECT_RE.match(text, i)):
            # The number in front of it is part of it.
            number = i
            while number and text[number - 1].isdigit():
                number -= 1
            if number < i and text[number - 1:number] in ("", " ", "\t", "("):
                out[-1] = out[-1][:number - i]
            whole = sign[0][-1].isdigit() or sign[0][-1] == "-"
            out.append(" " if whole else f" {_REDIRECT} ")
            i = sign.end()
        else:
            out.append(char)
            i += 1
    return ["".join(line) for line in lines], documents, ticked


def _command(words: list[str], programs: frozenset) -> list[str]:
    """`words` from the program on: assignments, the shell's own words and
    whatever only runs another command are taken off the front."""
    before = ""
    for n, word in enumerate(words):
        name = os.path.basename(word)
        if name in _BEFORE:
            before = name
        elif ASSIGN_RE.fullmatch(word):
            pass
        elif not before or name in programs or name in SHELLS:
            return words[n:]
        elif before == "env" and word.startswith("-S"):
            return ["eval", word[2:], *words[n + 1:]]
        elif word.startswith("-"):
            before = "-"
        elif before == "-" or before in _TAKES_NAME:
            before = "ran"      # the value of a flag, or who to run as
        elif not AMOUNT_RE.fullmatch(word):
            return words[n:]
    return []


class _Reader:
    """One line being read: what its variables hold, and the work left. With
    `names`, only a command whose text it finds is read at all."""

    def __init__(self, programs: frozenset, names=None, more: int = 0) -> None:
        self.programs = programs
        self.values: dict[str, str] = {}
        self.loops: dict[str, list[str]] = {}
        self.names = names
        self.left = MAX_WORK + more
        self.out: list[list[str]] = []

    def spend(self, work: int) -> None:
        self.left -= work
        if self.left < 0:
            raise TooMuch

    def value(self, match: re.Match) -> str:
        found = self.values.get(match[2] or match[3], match[0])
        self.spend(len(found))
        return found

    def forget(self, names: list[str]) -> None:
        for name in names:
            self.values.pop(name, None)
            self.loops.pop(name, None)

    def words(self, part: str) -> list[str]:
        """One command's words, its redirections taken off."""
        self.spend(PART_COSTS + len(part))
        raw = _split(part)
        self.spend(WORD_COSTS * len(raw))
        out: list[str] = []
        skip = False
        for word in raw:
            if word == _REDIRECT or skip:
                skip = not skip
                continue
            whole = VARIABLE_RE.fullmatch(word)
            if whole and whole[1] and (whole[2] or whole[3]) in self.values:
                filled = self.value(whole).split()
                self.spend(WORD_COSTS * len(filled))
                out += filled
                continue
            word = VARIABLE_RE.sub(self.value, word)
            out.append(word if word.startswith(_DOCUMENT)
                       else word.translate(_MARKS))
        return out

    def wanted(self, part: str, documents: list, piped: list[str]) -> bool:
        """Whether a part, or a document it is given, is to be read."""
        return (not self.names or self.names(part) or bool(piped)
                or _DOCUMENT in part and any(self.names(documents[int(n)][0]) for n in re.findall(
                    _DOCUMENT + r"(\d+)", part) if int(n) < len(documents)))

    def read(self, text: str, depth: int = 0) -> None:
        if depth > MAX_DEPTH:
            raise TooMuch
        self.spend(len(text))
        lines, documents, ticked = _unfold(
            SUM_RE.sub("0", text.translate(_MARKS)))
        for line in lines:
            self.line(line, documents, depth)
        bodies = list(documents)
        for body, plain in bodies:
            if plain and (not self.names or self.names(body)):
                self.spend(len(body))
                inner, given, more = _unfold(body, document=True)
                ticked += more
                bodies += given
                for line in inner[1:]:
                    self.line(line, given, depth)
        for script in ticked:
            if not self.names or self.names(script):
                self.read(script, depth)

    def line(self, line: str, documents: list, depth: int) -> None:
        if not self.wanted(line, documents, []):
            return
        piped: list[str] = []
        for part in parts(line):
            if not part.strip() or not self.wanted(part, documents, piped):
                piped = []
                continue
            goes_on, part = part.endswith(_PIPED), part.rstrip(_PIPED)
            # A loop's variable is each of its words in turn.
            loop = next((m[2] or m[3] for m in VARIABLE_RE.finditer(part)
                         if (m[2] or m[3]) in self.loops), "") if self.loops else ""
            given: list[str] = []
            for word in self.loops.get(loop, [""]):
                if loop:
                    self.values[loop] = word
                given = self.run(self.words(part), documents, piped, depth)
            if loop in self.loops:
                self.values.pop(loop, None)
            piped = given if goes_on else []

    def run(self, words: list[str], documents: list, piped: list[str],
            depth: int) -> list[str]:
        """Take one command in. Returns the documents it hands on as they are."""
        if words and all(ASSIGN_RE.fullmatch(w) for w in words[
                1 if words[0] in _DECLARE else 0:]):
            for name, value in (ASSIGN_RE.fullmatch(w).groups()
                                for w in words if "=" in w):
                self.forget([name])
                if "$" not in value and len(value) <= MAX_VALUE:
                    self.values[name] = value
            return []
        words = _command(words, self.programs)
        if not words:
            return []
        name = os.path.basename(words[0])
        given = [documents[int(w[1:])][0] for w in words
                 if w.startswith(_DOCUMENT) and w[1:].isdecimal()
                 and int(w[1:]) < len(documents)]
        words = [name] + [w for w in words[1:] if not w.startswith(_DOCUMENT)]
        if name in ("for", "select"):
            self.forget(words[1:2])
            if words[2:3] == ["in"]:
                known = [w for w in words[3:] if "$" not in w]
                # What the list does not say is read once, as not known.
                self.loops[words[1]] = known + ["$" + words[1]] * (
                    len(known) < len(words[3:]) or not known)
        elif name == "done":
            self.forget(list(self.loops))
        elif name in ("read", "unset"):
            self.forget(words[1:])
        elif name == "eval":
            self.read(" ".join(words[1:]), depth + 1)
        elif name in SHELLS:
            said = [words[n + 1] for n, w in enumerate(words[:-1])
                    if re.fullmatch(r"-[A-Za-z]*c", w)][:1]
            for script in said or given or piped:
                self.read(script, depth + 1)
        elif name == "find":
            for n, word in enumerate(words):
                if word in ("-exec", "-execdir", "-ok", "-okdir"):
                    end = next((m for m in range(n, len(words))
                                if words[m] in (";", "+")), len(words))
                    self.spend(WORD_COSTS * (end - n))
                    self.run(words[n + 1:end], [], [], depth + 1)
        else:
            self.out.append(words)
        return given if name == "cat" else []


def commands(text: str, programs: frozenset) -> list[list[str]]:
    """The words of each command `text` runs, program first. `programs` are
    the names the caller asks about, looked for behind `sudo` and its like.
    Raises TooMuch; `named` is for a line that did."""
    if len(text) > MAX_CHARS:
        raise TooMuch
    reader = _Reader(programs)
    reader.read(text)
    return reader.out


def named(text: str, programs: frozenset, names) -> list[list[str]]:
    """`commands` for a line of any length: only what `names`, asked of each
    command's text, answers True for, each read on its own. The work grows with
    the length of the line and no faster; TooMuch is a line that names it over
    and over."""
    reader = _Reader(programs, names, WORK_A_CHAR * len(text))
    reader.read(text)
    return reader.out
