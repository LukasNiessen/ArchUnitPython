"""Factory for creating Filter objects from glob patterns or regex."""

from __future__ import annotations

import re

from archunitpython.common.types import Filter, Pattern, PatternMatchingOptions


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert a glob pattern to a compiled regex, searched against normalized paths.

    Globs use globstar semantics, as in ArchUnitTS (minimatch):

    - ``**`` as a whole path segment matches zero or more segments, so
      ``**/domain/**`` matches the folder ``domain`` itself and every file in it at
      any depth, and ``src/**/*.py`` matches ``src/app.py`` as well as
      ``src/a/b/app.py``;
    - ``*`` matches any characters within one segment, and ``?`` one character;
    - ``[...]`` is a character class, ``[!...]`` a negated one.

    Paths are absolute, so a glob that does not start with ``/`` matches the end of
    a path from the start of a segment on: ``api/*.py`` matches ``/repo/src/api/x.py``
    but not ``/repo/src/myapi/x.py``.
    """
    anchored = pattern.startswith("/")
    segments = pattern[1:].split("/") if anchored else pattern.split("/")
    # Consecutive globstars mean the same as one.
    collapsed: list[str] = []
    for segment in segments:
        if not (segment == "**" and collapsed and collapsed[-1] == "**"):
            collapsed.append(segment)

    last = len(collapsed) - 1
    pieces: list[str] = []
    for index, segment in enumerate(collapsed):
        if segment == "**":
            if last == 0:
                pieces.append(".*")
            elif index == 0:
                pieces.append("(?:.*/)?")
            elif index == last:
                pieces.append("(?:/.*)?")
            else:
                pieces.append("/(?:.*/)?")
            continue
        # A leading or inner globstar already ends with the separator.
        separator = "/" if index > 0 and collapsed[index - 1] != "**" else ""
        pieces.append(separator + _segment_to_regex(segment))

    start = "^/" if anchored else "(?:^|/)"
    return re.compile(f"{start}{''.join(pieces)}\\Z", re.DOTALL)


def _segment_to_regex(segment: str) -> str:
    """Translate one path segment of a glob; no wildcard matches ``/``.

    Character classes are translated as by :func:`fnmatch.translate`.
    """
    i, n = 0, len(segment)
    pieces: list[str] = []
    while i < n:
        char = segment[i]
        i += 1
        if char == "*":
            while i < n and segment[i] == "*":
                i += 1
            pieces.append("[^/]*")
        elif char == "?":
            pieces.append("[^/]")
        elif char == "[":
            j = i
            if j < n and segment[j] == "!":
                j += 1
            if j < n and segment[j] == "]":
                j += 1
            while j < n and segment[j] != "]":
                j += 1
            if j >= n:
                pieces.append("\\[")
                continue
            pieces.append(_character_class(segment, i, j))
            i = j + 1
        else:
            pieces.append(re.escape(char))
    return "".join(pieces)


def _character_class(pattern: str, i: int, j: int) -> str:
    """Translate the character class ``pattern[i:j]`` (between brackets), like fnmatch."""
    stuff = pattern[i:j]
    if "-" not in stuff:
        stuff = stuff.replace("\\", r"\\")
    else:
        chunks = []
        k = i + 2 if pattern[i] == "!" else i + 1
        while True:
            k = pattern.find("-", k, j)
            if k < 0:
                break
            chunks.append(pattern[i:k])
            i = k + 1
            k = k + 3
        chunk = pattern[i:j]
        if chunk:
            chunks.append(chunk)
        else:
            chunks[-1] += "-"
        # Remove empty ranges, which are invalid in a regex.
        for k in range(len(chunks) - 1, 0, -1):
            if chunks[k - 1][-1] > chunks[k][0]:
                chunks[k - 1] = chunks[k - 1][:-1] + chunks[k][1:]
                del chunks[k]
        # Escape backslashes and hyphens for set difference (--); hyphens that
        # create ranges are not escaped.
        stuff = "-".join(s.replace("\\", r"\\").replace("-", r"\-") for s in chunks)
    # Escape set operations (&&, ~~ and ||).
    stuff = re.sub(r"([&~|])", r"\\\1", stuff)
    if not stuff:
        return "(?!)"  # An empty class never matches.
    if stuff == "!":
        return "[^/]"  # A negated empty class matches any one character.
    if stuff[0] == "!":
        stuff = "^" + stuff[1:] + "/"  # A negated class stays within the segment, too.
    elif stuff[0] in ("^", "["):
        stuff = "\\" + stuff
    return f"[{stuff}]"


def _escape_regex(s: str) -> str:
    """Escape special regex characters in a string."""
    return re.escape(s)


def _pattern_to_regex(pattern: Pattern) -> re.Pattern[str]:
    """Convert a Pattern (str glob or compiled regex) to a compiled regex."""
    if isinstance(pattern, re.Pattern):
        return pattern
    return _glob_to_regex(pattern)


class RegexFactory:
    """Factory for creating Filter objects from patterns.

    A glob is compiled by :func:`_glob_to_regex`; a compiled regex is used as given.
    Either is searched (``re.search``) against the part of the path the filter
    targets.
    """

    @staticmethod
    def filename_matcher(name: Pattern) -> Filter:
        """Create a filter that matches against the filename only (no directory)."""
        return Filter(
            regexp=_pattern_to_regex(name),
            options=PatternMatchingOptions(target="filename"),
            source=name,
        )

    @staticmethod
    def classname_matcher(name: Pattern) -> Filter:
        """Create a filter that matches against class names."""
        return Filter(
            regexp=_pattern_to_regex(name),
            options=PatternMatchingOptions(target="classname"),
            source=name,
        )

    @staticmethod
    def folder_matcher(folder: Pattern) -> Filter:
        """Create a filter that matches against the directory path (no filename)."""
        return Filter(
            regexp=_pattern_to_regex(folder),
            options=PatternMatchingOptions(target="path-no-filename"),
            source=folder,
        )

    @staticmethod
    def path_matcher(path: Pattern) -> Filter:
        """Create a filter that matches against the full file path."""
        return Filter(
            regexp=_pattern_to_regex(path),
            options=PatternMatchingOptions(target="path"),
            source=path,
        )

    @staticmethod
    def exact_file_matcher(file_path: str) -> Filter:
        """Create a filter that matches an exact file path."""
        normalized = file_path.replace("\\", "/")
        escaped = _escape_regex(normalized)
        regexp = re.compile(f"^{escaped}$")
        return Filter(
            regexp=regexp,
            options=PatternMatchingOptions(target="path"),
        )
