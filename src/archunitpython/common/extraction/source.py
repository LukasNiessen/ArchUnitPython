"""Read and parse Python source files as the interpreter does."""

from __future__ import annotations

import ast
import io
import threading
import tokenize
import warnings

from archunitpython.common.extraction.graph import ParseError

# warnings.catch_warnings() saves and restores the filters of the whole process, so
# two threads that parse at the same time could leave the "ignore" filter installed.
_PARSE_LOCK = threading.Lock()


class UnparsableFileError(Exception):
    """A Python file could not be read or does not parse."""

    def __init__(self, error: ParseError) -> None:
        super().__init__(error.message)
        self.error = error


def read_source(file_path: str) -> str:
    """Return the text of a Python file, decoded as the interpreter decodes it.

    A UTF-8 byte order mark and a coding declaration (PEP 263) are honoured, and
    bytes that do not decode are replaced. Raises ``OSError`` if the file cannot be
    read.
    """
    with open(file_path, "rb") as f:
        data = f.read()
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return data.decode(encoding, errors="replace")
    except (SyntaxError, LookupError):
        # An invalid or unknown coding declaration. Python would not import the file,
        # but `ast.parse` ignores the declaration in a string, so the file is still
        # analysed, as UTF-8.
        return data.decode("utf-8", errors="replace")


def parse_source(file_path: str) -> tuple[str, ast.Module]:
    """Read and parse a Python file.

    Raises:
        UnparsableFileError: If the file cannot be read, or if it does not parse
            with the running Python version.
    """
    try:
        source = read_source(file_path)
    except OSError as error:
        reason = error.strerror or str(error)
        raise UnparsableFileError(ParseError(f"cannot read the file: {reason}")) from error
    try:
        # The parser warns about code that parses, such as the invalid escape in
        # `re.compile("\\d+")`. Under a warnings filter that turns warnings into
        # errors (pytest's `filterwarnings = ["error"]`), such a warning would be
        # raised as a SyntaxError and the file reported as unparsable.
        with _PARSE_LOCK, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source, filename=file_path)
        return source, tree
    except SyntaxError as error:
        message = f"{type(error).__name__}: {error.msg}"
        raise UnparsableFileError(ParseError(message, error.lineno, error.offset)) from error
    except (ValueError, RecursionError, MemoryError) as error:
        # Null bytes before Python 3.12, or nesting too deep for the parser.
        message = f"{type(error).__name__}: {error}"
        raise UnparsableFileError(ParseError(message)) from error
