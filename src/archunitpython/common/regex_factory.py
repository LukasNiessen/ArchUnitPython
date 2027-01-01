"""Factory for creating Filter objects from glob patterns or regex."""

from __future__ import annotations

import fnmatch
import functools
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
    body = _segments_to_regex(pattern[1:] if anchored else pattern, "/")
    start = "^/" if anchored else "(?:^|/)"
    return re.compile(f"{start}{body}\\Z", re.DOTALL)


@functools.lru_cache(maxsize=512)
def relative_path_glob_to_regex(pattern: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    """Compile a glob that matches a whole path relative to a folder, as in ``.archignore``.

    The syntax is that of rule globs: ``**`` as a whole segment matches zero or
    more folders, ``*`` and ``?`` stay within one. Use ``match()``, which anchors
    the glob at the start of the path.
    """
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return re.compile(f"{_segments_to_regex(pattern, '/')}\\Z", flags)


def _module_glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert a glob over dotted module names to a regex that matches whole names.

    The glob matches a module and its submodules: ``requests`` matches
    ``requests`` and ``requests.adapters`` but not ``grequests``. Wildcards stay
    within one dotted segment, and ``**`` as a whole segment matches zero or more.
    """
    return re.compile(f"^{_segments_to_regex(pattern, '.')}(?:\\..*)?\\Z", re.DOTALL)


def _segments_to_regex(pattern: str, separator: str) -> str:
    """Translate a glob whose segments are separated by ``separator`` (``/`` or ``.``)."""
    segments = pattern.split(separator)
    # Consecutive globstars mean the same as one.
    collapsed: list[str] = []
    for segment in segments:
        if not (segment == "**" and collapsed and collapsed[-1] == "**"):
            collapsed.append(segment)

    sep = re.escape(separator)
    last = len(collapsed) - 1
    pieces: list[str] = []
    for index, segment in enumerate(collapsed):
        if segment == "**":
            if last == 0:
                pieces.append(".*")
            elif index == 0:
                pieces.append(f"(?:.*{sep})?")
            elif index == last:
                pieces.append(f"(?:{sep}.*)?")
            else:
                pieces.append(f"{sep}(?:.*{sep})?")
            continue
        # A leading or inner globstar already ends with the separator.
        before = sep if index > 0 and collapsed[index - 1] != "**" else ""
        pieces.append(before + _segment_to_regex(segment, separator))
    return "".join(pieces)


def _segment_to_regex(segment: str, separator: str) -> str:
    """Translate one segment of a glob; no wildcard matches the separator.

    Character classes are translated as by :func:`fnmatch.translate`.
    """
    any_char = f"[^{separator}]"
    i, n = 0, len(segment)
    pieces: list[str] = []
    while i < n:
        char = segment[i]
        i += 1
        if char == "*":
            while i < n and segment[i] == "*":
                i += 1
            pieces.append(f"{any_char}*")
        elif char == "?":
            pieces.append(any_char)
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
            pieces.append(_character_class(segment, i, j, separator))
            i = j + 1
        else:
            pieces.append(re.escape(char))
    return "".join(pieces)


# fnmatch.translate() wraps its regex as "(?s:REGEX)\Z", with "\z" from Python 3.14 on.
_TRANSLATED = re.compile(r"\(\?s:(?P<regex>.*)\)\\[Zz]", re.DOTALL)


def _character_class(pattern: str, i: int, j: int, separator: str) -> str:
    """Translate the character class ``pattern[i:j]`` (between brackets) with
    :func:`fnmatch.translate`, so that it means what it means there. A negated class
    does not match the separator either, like every other wildcard of a segment."""
    translated = _TRANSLATED.fullmatch(fnmatch.translate(f"[{pattern[i:j]}]"))
    if translated is None:
        raise ValueError(f"unexpected result of fnmatch.translate() for {pattern!r}")
    regex = translated.group("regex")
    # A negated class, also one that fnmatch reduces to any character (`[!z-a]`).
    if regex.startswith("[^") or regex == ".":
        return f"(?!{re.escape(separator)}){regex}"
    return regex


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
    def module_matcher(module: Pattern) -> Filter:
        """Create a filter that matches dotted module names.

        A glob matches whole names and their submodules: ``requests`` matches
        ``requests`` and ``requests.adapters``, not ``grequests``. A compiled regex
        is searched in the module name as given.
        """
        regexp = module if isinstance(module, re.Pattern) else _module_glob_to_regex(module)
        return Filter(
            regexp=regexp,
            options=PatternMatchingOptions(target="module"),
            source=module,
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
