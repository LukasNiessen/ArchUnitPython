"""Terminal color utilities for formatted output."""

from __future__ import annotations

import os
import sys


def _supports_color() -> bool:
    """Decide whether output gets ANSI colors. Colors are for terminals only.

    In this order: ``NO_COLOR`` set to a non-empty value turns colors off;
    ``FORCE_COLOR`` turns them on, unless it is ``0`` or ``false`` (then off);
    ``CI=true`` and ``TERM=dumb`` turn them off; otherwise colors are on when
    standard output is a terminal. Output that a program reads (a coding agent
    running the tests, a log file) therefore stays free of escape codes.
    """
    if os.environ.get("NO_COLOR"):
        return False
    force_color = os.environ.get("FORCE_COLOR")
    if force_color is not None:
        return force_color.strip().lower() not in {"0", "false"}
    if os.environ.get("CI", "").lower() == "true":
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def _wrap(code: str, text: str) -> str:
    if not _supports_color():
        return text
    return f"\033[{code}m{text}\033[0m"


class ColorUtils:
    """ANSI color utilities for terminal output."""

    @staticmethod
    def style(text: str, code: str, enabled: bool | None = None) -> str:
        """Style text with automatic detection or an explicit color choice.

        ``enabled=None`` detects (see ``_supports_color``); ``False`` keeps the text
        plain; ``True`` colors it unless ``NO_COLOR`` is set to a non-empty value.
        """
        if not text or enabled is False or os.environ.get("NO_COLOR"):
            return text
        if enabled is None and not _supports_color():
            return text
        return f"\033[{code}m{text}\033[0m"

    @staticmethod
    def red(text: str) -> str:
        return _wrap("31", text)

    @staticmethod
    def green(text: str) -> str:
        return _wrap("32", text)

    @staticmethod
    def yellow(text: str) -> str:
        return _wrap("33", text)

    @staticmethod
    def blue(text: str) -> str:
        return _wrap("34", text)

    @staticmethod
    def magenta(text: str) -> str:
        return _wrap("35", text)

    @staticmethod
    def cyan(text: str) -> str:
        return _wrap("36", text)

    @staticmethod
    def bold(text: str) -> str:
        return _wrap("1", text)

    @staticmethod
    def dim(text: str) -> str:
        return _wrap("2", text)
