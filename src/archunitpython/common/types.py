"""Core type definitions for pattern matching and filtering."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Union

Pattern = Union[str, re.Pattern[str]]
"""A pattern can be a glob string or a compiled regex."""

ProjectPath = Union[str, os.PathLike[str], Sequence[Union[str, os.PathLike[str]]], None]
"""The project to analyse: its root folder, several source roots analysed as one
project, or ``None`` for the working directory."""

MatchTarget = Literal["filename", "path", "path-no-filename", "classname", "module"]
"""What a filter's pattern is matched against; ``module`` is a dotted module name."""
MatchType = Literal["exact", "partial"]


@dataclass(frozen=True)
class PatternMatchingOptions:
    """Options controlling how a pattern is matched against file paths."""

    target: MatchTarget = "path"
    matching: MatchType = "partial"


@dataclass(frozen=True)
class Filter:
    """A compiled regex filter with matching options."""

    regexp: re.Pattern[str]
    options: PatternMatchingOptions
    search_regexp: re.Pattern[str] | None = field(default=None, compare=False, repr=False)
    source: Pattern | None = field(default=None, compare=False, repr=False)
    """The pattern as the user wrote it. Used only to describe rules, never to match."""
