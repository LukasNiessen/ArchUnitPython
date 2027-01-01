"""Graph model for dependency analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ImportKind(Enum):
    """Types of Python import statements."""

    IMPORT = "import"  # import foo
    FROM_IMPORT = "from_import"  # from foo import bar
    RELATIVE_IMPORT = "relative"  # from . import bar / from ..foo import bar
    DYNAMIC_IMPORT = "dynamic"  # __import__('foo') / importlib.import_module()
    TYPE_IMPORT = "type"  # inside TYPE_CHECKING block
    CONDITIONAL_IMPORT = "conditional"  # inside try/except ImportError


@dataclass(frozen=True)
class ImportLocation:
    """Where a dependency is referenced in the source file."""

    line: int
    """1-based line number."""

    column: int
    """1-based column, counted in characters."""

    specifier: str
    """The reference as written in the source, on one line (e.g. ``from app.db import db``)."""


@dataclass(frozen=True)
class ParseError:
    """Why a Python file could not be analysed: it does not parse or cannot be read."""

    message: str
    """What went wrong, e.g. ``SyntaxError: invalid syntax``."""

    line: int | None = None
    """1-based line of the error, if known."""

    column: int | None = None
    """1-based column of the error, if known."""


@dataclass(frozen=True)
class Edge:
    """A dependency edge between two files.

    Represents an import relationship: source imports target.
    """

    source: str
    """Absolute path of the importing file."""

    target: str
    """Absolute path of the imported file (or module name if external)."""

    external: bool
    """True if the target is an external dependency (not part of the project)."""

    import_kinds: tuple[ImportKind, ...] = ()
    """The types of import statements creating this edge."""

    locations: tuple[ImportLocation, ...] = field(default=(), compare=False)
    """Every place in the source file that creates this edge, in source order."""

    parse_error: ParseError | None = field(default=None, compare=False)
    """Set on a file's self-edge when the file could not be analysed; it then has no
    other edges."""


Graph = list[Edge]
