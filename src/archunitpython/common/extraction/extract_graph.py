"""Extract dependency graph from Python projects using AST analysis."""

from __future__ import annotations

import ast
import io
import os
import re
import tokenize
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import cast

from archunitpython.common.error.errors import UserError
from archunitpython.common.extraction.graph import Edge, Graph, ImportKind, ImportLocation
from archunitpython.common.extraction.source import UnparsableFileError, parse_source
from archunitpython.common.fluentapi.checkable import CheckOptions
from archunitpython.common.logging.inspection import debug, debug_enabled
from archunitpython.common.pattern_matching import matches_all_patterns
from archunitpython.common.regex_factory import relative_path_glob_to_regex
from archunitpython.common.types import Filter, ProjectPath

GraphCacheKey = tuple[tuple[str, ...], tuple[tuple[str, ...], ...], bool, bool]
"""(project roots, exclude patterns of each root, ignore type-only imports, extended)."""

_graph_cache: dict[GraphCacheKey, Graph] = {}

_DEFAULT_EXCLUDE = [
    "__pycache__",
    ".venv",
    "venv",
    ".env",
    "node_modules",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "*.egg-info",
]

_ARCHIGNORE_FILE = ".archignore"

_IGNORE_DIRECTIVE_REGEX = re.compile(
    r"#\s*archunit(?::|-)\s*ignore"
    r"(?:\([^)]*\))?"
    r"(?P<modules>(?:\s+[\w.]+)*)\s*$"
)

# Extended dependencies: calls that import the module named by their first argument,
# by qualified name.
_IMPORT_MODULE_FUNCTIONS = frozenset({"importlib.import_module", "import_module"})
_DUNDER_IMPORT_FUNCTIONS = frozenset({"__import__", "builtins.__import__", "importlib.__import__"})

# The node types that `_extract_located_imports` reads: import statements, calls
# (dynamic imports), `if TYPE_CHECKING:` and `try` blocks. `try`/`except*`
# parses to `ast.TryStar` (Python 3.11+).
_IMPORT_ANALYSIS_NODE_TYPES: tuple[type[ast.AST], ...] = tuple(
    getattr(ast, name)
    for name in ("Import", "ImportFrom", "Call", "If", "Try", "TryStar")
    if hasattr(ast, name)
)
_IMPORT_LEAF_NODE_TYPES = frozenset((ast.Import, ast.ImportFrom, ast.Name, ast.Constant))


@dataclass(frozen=True)
class _LocatedImport:
    module_name: str
    import_kind: ImportKind
    line_number: int
    column: int
    """1-based character column of the reference."""
    specifier: str
    """The reference as written in the source, collapsed to one line."""
    resolution_kind: ImportKind | None = None
    fallback_module_name: str | None = None
    aliases: tuple[str, ...] = ()
    is_reference: bool = False
    """An attribute chain through an imported name (``app.db.query``), not an import."""


@dataclass(frozen=True)
class _ImportBinding:
    """A name bound by an import statement, used to resolve attribute chains."""

    module_name: str
    import_kind: ImportKind
    resolution_kind: ImportKind


@dataclass(frozen=True)
class _IgnoreDirective:
    line_number: int
    modules: tuple[str, ...] = ()

    def matches(self, module_name: str) -> bool:
        if not self.modules:
            return True
        return any(
            module_name == module or module_name.startswith(f"{module}.") for module in self.modules
        )


@dataclass
class _ExtractionSession:
    roots: tuple[str, ...]
    """The project roots, absolute, in the order given."""
    py_files: list[str]
    normalized_py_file_set: set[str]
    ignore_type_checking_imports: bool
    extended_dependencies: bool
    edges_by_file: dict[str, list[Edge]] = field(default_factory=dict)
    selected_files: dict[tuple[Filter, ...], list[str]] = field(default_factory=dict)
    module_index: dict[str, str] | None = None
    """Dotted module name -> project file, built on first use (extended dependencies)."""
    ambiguous_modules: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Dotted module name -> two files in different roots that both provide it."""
    directory_entries: dict[str, frozenset[str]] = field(default_factory=dict)
    """Directory -> the names in it, listed on first use."""
    absolute_imports: dict[str, tuple[str, bool]] = field(default_factory=dict)
    """Absolute module name -> (resolved path or module name, is external)."""
    normalized_roots: tuple[str, ...] = ()
    parent_roots: tuple[str, ...] = ()
    """The roots' parent folders that are not roots themselves, searched after the roots."""

    def __post_init__(self) -> None:
        self.normalized_roots = tuple(_normalize(root) for root in self.roots)
        parents: list[str] = []
        for root in self.roots:
            parent = os.path.dirname(root)
            if parent and parent != root and parent not in self.roots and parent not in parents:
                parents.append(parent)
        self.parent_roots = tuple(parents)

    def entries(self, directory: str) -> frozenset[str]:
        """Return the names in a directory, exactly as the file system stores them."""
        entries = self.directory_entries.get(directory)
        if entries is None:
            try:
                entries = frozenset(os.listdir(directory))
            except OSError:
                entries = frozenset()
            self.directory_entries[directory] = entries
        return entries

    def contains(self, path: str) -> bool:
        """Return whether a normalized absolute path lies inside one of the roots."""
        return any(
            path == root or path.startswith(root.rstrip("/") + "/")
            for root in self.normalized_roots
        )


_extraction_sessions: dict[GraphCacheKey, _ExtractionSession] = {}


@dataclass(frozen=True)
class _Extraction:
    """What to extract: the project roots, their excludes and the options."""

    roots: tuple[str, ...]
    excludes: tuple[tuple[str, ...], ...]
    """The exclude patterns of each root: the defaults or the given ones, and its .archignore."""
    ignore_type_checking_imports: bool
    extended_dependencies: bool

    @property
    def cache_key(self) -> GraphCacheKey:
        return (
            self.roots,
            tuple(tuple(sorted(excludes)) for excludes in self.excludes),
            self.ignore_type_checking_imports,
            self.extended_dependencies,
        )


def clear_graph_cache(options: CheckOptions | None = None) -> None:
    """Clear the cached dependency graphs."""
    _graph_cache.clear()
    _extraction_sessions.clear()


def project_roots(project_path: ProjectPath = None) -> tuple[str, ...]:
    """Return the absolute project roots that a project path names, in order.

    Args:
        project_path: One project root, several source roots analysed as one
            project, or ``None`` for the working directory.

    Raises:
        UserError: If a list of project paths is empty, or the project path is
            neither a path nor a list of paths.
    """
    if project_path is None:
        paths: list[str | os.PathLike[str]] = [os.getcwd()]
    elif isinstance(project_path, (str, os.PathLike)):
        paths = [project_path]
    elif isinstance(project_path, Sequence) and not isinstance(project_path, (bytes, bytearray)):
        paths = list(project_path)
        if not paths:
            raise UserError(
                "The list of project paths is empty. Pass the directory that contains "
                "your top-level packages, or a list of such source roots."
            )
        for path in paths:
            if not isinstance(path, (str, os.PathLike)):
                raise UserError(
                    f"The list of project paths contains {path!r}, a "
                    f"{type(path).__name__}. Each source root must be a path."
                )
    else:
        # A generator would be used up by the first rule that reads it, and a set
        # has no order, which decides the order of files and violations.
        raise UserError(
            f"The project path must be a path or a list of paths, not "
            f"{type(project_path).__name__}. Pass the source roots as a list."
        )
    return tuple(dict.fromkeys(os.path.abspath(os.fspath(path)) for path in paths))


def require_single_root(project_path: object, function: str) -> None:
    """Raise a UserError unless ``project_path`` is one path or None.

    For entry points that analyse one project root (``metrics()``,
    ``project_graph()``).
    """
    if project_path is None or isinstance(project_path, (str, os.PathLike)):
        return
    raise UserError(
        f"{function} takes one project root, not {type(project_path).__name__}. Pass a "
        "single directory; for several source roots, write one rule per root."
    )


def _extraction(
    project_path: ProjectPath,
    exclude_patterns: list[str] | None,
    options: CheckOptions | None,
    *,
    honour_clear_cache: bool = True,
) -> _Extraction:
    roots = project_roots(project_path)
    extraction = _Extraction(
        roots=roots,
        excludes=tuple(tuple(_resolve_exclude_patterns(root, exclude_patterns)) for root in roots),
        ignore_type_checking_imports=bool(options and options.ignore_type_checking_imports),
        extended_dependencies=bool(options and options.extended_dependencies),
    )
    debug(
        "Extraction roots: %s; excludes: %s; ignore type-only imports: %s; "
        "extended dependencies: %s",
        ", ".join(roots),
        [list(excludes) for excludes in extraction.excludes],
        extraction.ignore_type_checking_imports,
        extraction.extended_dependencies,
    )
    if honour_clear_cache and options and options.clear_cache:
        debug("Clearing graph and extraction-session caches for %s", ", ".join(roots))
        _graph_cache.pop(extraction.cache_key, None)
        _extraction_sessions.pop(extraction.cache_key, None)
    return extraction


def extract_graph(
    project_path: ProjectPath = None,
    *,
    exclude_patterns: list[str] | None = None,
    options: CheckOptions | None = None,
) -> Graph:
    """Extract a dependency graph from a Python project.

    Scans all .py files in the project directory, parses their imports,
    and resolves them to build a list of Edge objects.

    Args:
        project_path: Root directory of the project to analyze, or a list of source
            roots to analyze as one project (an absolute import resolves to the
            root that contains the module). Defaults to current working directory.
        exclude_patterns: Directory/file names to exclude.
            Defaults to common non-source directories.
        options: Check options (supports clear_cache, ignore_type_checking_imports
            and extended_dependencies).

    Returns:
        List of Edge objects representing import relationships.
    """
    extraction = _extraction(project_path, exclude_patterns, options)
    cache_key = extraction.cache_key
    if cache_key in _graph_cache:
        debug("Graph cache hit: %d edges", len(_graph_cache[cache_key]))
        _inspect_graph(_graph_cache[cache_key])
        return _graph_cache[cache_key]
    debug("Graph cache miss")

    session = _get_extraction_session(extraction)
    result = _extract_graph_from_files(session, session.py_files)
    _inspect_graph(result)
    _graph_cache[cache_key] = result
    return result


def extract_graph_for_sources(
    project_path: ProjectPath,
    source_filters: list[Filter],
    *,
    options: CheckOptions | None = None,
) -> Graph:
    """Extract edges from files selected by a direct file-dependency rule.

    All project files are inventoried to classify imported targets correctly.
    Parsed edges are reused by later rules and full-graph checks in this process.
    """
    if not source_filters:
        return extract_graph(project_path, options=options)

    session = _get_extraction_session(_extraction(project_path, None, options))
    filter_key = tuple(source_filters)
    if filter_key not in session.selected_files:
        session.selected_files[filter_key] = [
            path for path in session.py_files if matches_all_patterns(path, source_filters)
        ]
    selected_files = session.selected_files[filter_key]
    if debug_enabled():
        debug(
            "Selected-source extraction: %d of %d files", len(selected_files), len(session.py_files)
        )
        if selected_files:
            cached_files = sum(path in session.edges_by_file for path in selected_files)
            if cached_files == len(selected_files):
                cache_status = "hit"
            elif cached_files:
                cache_status = "partial hit"
            else:
                cache_status = "miss"
            debug(
                "Selected-source edge cache %s: %d/%d files cached",
                cache_status,
                cached_files,
                len(selected_files),
            )
    result = _extract_graph_from_files(session, selected_files)
    _inspect_graph(result)
    return result


def analysed_files(project_path: ProjectPath, *, options: CheckOptions | None = None) -> list[str]:
    """Return the files that rules on a project analyse, normalized, without parsing them.

    These are the ``.py`` files under the project roots, without the default excludes
    and the ``.archignore`` entries of their root.
    """
    # Never clears the caches: rules call this after extracting the graph.
    extraction = _extraction(project_path, None, options, honour_clear_cache=False)
    session = _get_extraction_session(extraction)
    return [_normalize(path) for path in session.py_files]


def _get_extraction_session(extraction: _Extraction) -> _ExtractionSession:
    session = _extraction_sessions.get(extraction.cache_key)
    if session is None:
        found = [
            _find_python_files(root, list(excludes))
            for root, excludes in zip(extraction.roots, extraction.excludes)
        ]
        found_sets = [set(files) for files in found]
        covered = _covered_roots(extraction)
        py_files: dict[str, None] = {}
        for files in found:
            for path in files:
                # A file under two roots (one root inside another) is analysed once,
                # and only if no root that contains it excludes it.
                if all(
                    path in other or _kept_below_covered_root(path, root, excludes, covered)
                    for root, excludes, other in zip(
                        extraction.roots, extraction.excludes, found_sets
                    )
                    if _is_inside(path, root)
                ):
                    py_files[path] = None
        session = _ExtractionSession(
            roots=extraction.roots,
            py_files=list(py_files),
            normalized_py_file_set={_normalize(path) for path in py_files},
            ignore_type_checking_imports=extraction.ignore_type_checking_imports,
            extended_dependencies=extraction.extended_dependencies,
        )
        _extraction_sessions[extraction.cache_key] = session
    return session


def _is_inside(path: str, root: str) -> bool:
    """Return whether an absolute path lies below a root."""
    return path.startswith(root.rstrip(os.sep) + os.sep)


def _covered_roots(extraction: _Extraction) -> dict[str, list[str]]:
    """Map each root to the listed roots inside it whose folder, or a folder above
    it, the root's excludes match.

    Listing a root asks for its files, so an enclosing root's ``.archignore`` entry
    such as ``libs/``, written for rules on that root alone, does not drop them.
    """
    covered: dict[str, list[str]] = {}
    for outer, excludes in zip(extraction.roots, extraction.excludes):
        for inner in extraction.roots:
            folder = inner
            while _is_inside(folder, outer):
                if _should_exclude_path(folder, outer, list(excludes), is_dir=True):
                    covered.setdefault(outer, []).append(inner)
                    break
                folder = os.path.dirname(folder)
    return covered


def _kept_below_covered_root(
    path: str, outer: str, excludes: tuple[str, ...], covered: dict[str, list[str]]
) -> bool:
    """Return whether a file under a root that ``outer`` covers passes ``outer``'s
    excludes below that root, as if ``outer`` had not skipped the folders above it."""
    patterns = list(excludes)
    file_patterns = [pattern for pattern in patterns if pattern not in _DEFAULT_EXCLUDE]
    for inner in covered.get(outer, ()):
        if not _is_inside(path, inner):
            continue
        folder = os.path.dirname(path)
        excluded = False
        while folder != inner and _is_inside(folder, inner):
            if _should_exclude_path(folder, outer, patterns, is_dir=True):
                excluded = True
                break
            folder = os.path.dirname(folder)
        if not excluded and not (
            file_patterns and _should_exclude_path(path, outer, file_patterns, is_dir=False)
        ):
            return True
    return False


def _inspect_graph(graph: Graph) -> None:
    if not debug_enabled():
        return
    debug("Extracted graph: %d edges (including self-edges)", len(graph))
    for edge in graph:
        debug(
            "Dependency: %s -> %s; external=%s; kinds=%s",
            edge.source,
            edge.target,
            edge.external,
            edge.import_kinds,
        )


def _resolve_exclude_patterns(
    project_path: str,
    exclude_patterns: list[str] | None,
) -> list[str]:
    """Resolve exclude patterns (explicit or defaults) plus any .archignore patterns."""
    excludes = list(exclude_patterns) if exclude_patterns is not None else list(_DEFAULT_EXCLUDE)
    excludes.extend(_load_archignore_patterns(project_path))
    return excludes


def _load_archignore_patterns(project_path: str) -> list[str]:
    """Load .archignore patterns from a project root, if present."""
    archignore_path = os.path.join(project_path, _ARCHIGNORE_FILE)
    try:
        with open(archignore_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return []

    patterns: list[str] = []
    for line in lines:
        pattern = line.strip()
        if not pattern or pattern.startswith("#"):
            continue
        patterns.append(pattern)
    return patterns


def _extract_graph_from_files(session: _ExtractionSession, files: list[str]) -> Graph:
    """Assemble a graph from cached or newly parsed file edges."""
    edges: list[Edge] = []
    for file_path in files:
        edges.extend(_extract_file_edges(session, file_path))
    return _merge_edges(edges)


def _extract_file_edges(session: _ExtractionSession, file_path: str) -> list[Edge]:
    cached = session.edges_by_file.get(file_path)
    if cached is not None:
        return cached

    debug("Processing file: %s", file_path)
    source_label = _normalize(file_path)
    extended = session.extended_dependencies
    try:
        located_imports = (
            _extract_extended_imports(file_path)
            if extended
            else _extract_located_imports(file_path)
        )
    except UnparsableFileError as unparsable:
        # Rules that need this file's dependencies report it instead of
        # silently treating it as a file without any.
        debug("Unparsable file: %s: %s", file_path, unparsable.error.message)
        edges = [
            Edge(
                source=source_label,
                target=source_label,
                external=False,
                parse_error=unparsable.error,
            )
        ]
        session.edges_by_file[file_path] = edges
        return edges

    edges = [
        Edge(
            source=source_label,
            target=source_label,
            external=False,
        )
    ]
    statement_targets: set[str] = set()
    references: list[_LocatedImport] = []
    for located_import in located_imports:
        if (
            session.ignore_type_checking_imports
            and located_import.import_kind == ImportKind.TYPE_IMPORT
        ):
            debug(
                "Skipped type-only import: %s:%s -> %s",
                file_path,
                located_import.line_number,
                located_import.module_name,
            )
            continue
        if located_import.is_reference:
            references.append(located_import)
            continue
        for resolved, is_external in _resolve_import_targets(located_import, file_path, session):
            if resolved and resolved != source_label:
                if not is_external and resolved not in session.normalized_py_file_set:
                    debug("Skipped excluded dependency: %s -> %s", file_path, resolved)
                    continue
                statement_targets.add(resolved)
                edges.append(_located_edge(source_label, resolved, is_external, located_import))

    # Extended dependencies: an attribute chain such as `app.db.query()` after
    # `import app` uses a module that no import statement in this file names.
    # Record it at the chain itself.
    for reference in references:
        resolved_reference = _resolve_reference(session, file_path, reference.module_name)
        if (
            resolved_reference is None
            or resolved_reference == source_label
            or resolved_reference in statement_targets
        ):
            continue
        edges.append(_located_edge(source_label, resolved_reference, False, reference))

    session.edges_by_file[file_path] = edges
    return edges


def _located_edge(
    source: str,
    target: str,
    external: bool,
    located_import: _LocatedImport,
) -> Edge:
    return Edge(
        source=source,
        target=target,
        external=external,
        import_kinds=_edge_import_kinds(located_import),
        locations=(
            ImportLocation(
                line=located_import.line_number,
                column=located_import.column,
                specifier=located_import.specifier,
            ),
        ),
    )


def _resolve_reference(
    session: _ExtractionSession,
    source_file: str,
    module_name: str,
) -> str | None:
    """Resolve an attribute chain to the project module with the longest matching prefix."""
    dots = len(module_name) - len(module_name.lstrip("."))
    parts = module_name[dots:].split(".")
    index = _module_index(session)
    for end in range(len(parts), 0, -1):
        candidate = ".".join(parts[:end])
        if not dots:
            if candidate in session.ambiguous_modules:
                raise _ambiguous_import(
                    source_file, candidate, session.ambiguous_modules[candidate]
                )
            if candidate in index:
                return index[candidate]
            continue
        resolved, is_external = _resolve_relative_module(
            "." * dots + candidate, source_file, session
        )
        if not is_external and resolved in session.normalized_py_file_set:
            return resolved
    return None


def _module_index(session: _ExtractionSession) -> dict[str, str]:
    """Map dotted module names to project files, with the same roots as absolute imports."""
    if session.module_index is None:
        index: dict[str, str] = {}
        # The roots first, then their parents, as for absolute imports.
        for search_roots in (session.roots, session.parent_roots):
            found: dict[str, tuple[str, str]] = {}
            for root in search_roots:
                prefix = _normalize(root).rstrip("/") + "/"
                for path in session.py_files:
                    normalized = _normalize(path)
                    if not normalized.startswith(prefix):
                        continue
                    module_name = normalized[len(prefix) : -len(".py")].replace("/", ".")
                    if module_name == "__init__" or module_name.endswith(".__init__"):
                        module_name = module_name[: -len("__init__")].rstrip(".")
                    if not module_name or module_name in index:
                        continue
                    first_root, first_path = found.setdefault(module_name, (root, normalized))
                    if first_root != root and first_path != normalized:
                        session.ambiguous_modules.setdefault(module_name, (first_path, normalized))
            index.update((name, path) for name, (_, path) in found.items())
        session.module_index = index
    return session.module_index


def _normalize(path: str) -> str:
    """Normalize a file path to use forward slashes."""
    return path.replace("\\", "/")


def _find_python_files(root: str, exclude: list[str]) -> list[str]:
    """Recursively find all .py files, excluding specified patterns.

    Raises:
        UserError: If the root is not a directory; a typo in the project path would
            otherwise make every rule check nothing.
    """
    py_files: list[str] = []
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        problem = "is not a directory" if os.path.exists(root) else "does not exist"
        raise UserError(
            f"The project path {root!r} {problem}. Pass the directory that contains your "
            f"top-level packages, absolute or relative to the working directory "
            f"{os.getcwd()!r}."
        )
    # Defaults can only match directory names, never a .py filename. Keep
    # checking user patterns against files, including .archignore entries.
    file_excludes = [pattern for pattern in exclude if pattern not in _DEFAULT_EXCLUDE]
    for dirpath, dirnames, filenames in os.walk(root):
        # Filter out excluded directories in-place. Sorting keeps the order of
        # files, and so of violations, the same on every file system.
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not _should_exclude_path(os.path.join(dirpath, d), root, exclude, is_dir=True)
        )

        for filename in sorted(filenames):
            full_path = os.path.join(dirpath, filename)
            if filename.endswith(".py") and not (
                file_excludes and _should_exclude_path(full_path, root, file_excludes, is_dir=False)
            ):
                py_files.append(os.path.abspath(full_path))
                debug("Discovered file: %s", full_path)

    return py_files


# fnmatch, which matches the name patterns of .archignore, ignores case where the
# file system does (Windows); the path patterns do the same.
_IGNORE_CASE = os.path.normcase("A") == "a"


def _should_exclude_path(
    path: str,
    root: str,
    patterns: list[str],
    *,
    is_dir: bool,
) -> bool:
    """Check if a path matches any exclude pattern.

    As in ``.gitignore``, a pattern without a slash matches a file or folder name at
    any depth, and a pattern with one matches the path from the project root. Path
    patterns use the glob syntax of rules: ``**/fixtures/**`` matches the folder
    ``fixtures`` at any depth, the top level included, and ``*`` stays within one
    folder.
    """
    import fnmatch

    rel_path = _normalize(os.path.relpath(path, root))
    name = os.path.basename(path)

    for raw_pattern in patterns:
        pattern = raw_pattern.strip().replace("\\", "/")
        if not pattern or pattern.startswith("#"):
            continue

        pattern = pattern.removeprefix("./")
        anchored = pattern.startswith("/")
        if anchored:
            pattern = pattern[1:]

        dir_only = pattern.endswith("/")
        if dir_only:
            pattern = pattern.rstrip("/")
            if not is_dir:
                continue

        if not pattern:
            continue

        if "/" in pattern or anchored:
            if relative_path_glob_to_regex(pattern, ignore_case=_IGNORE_CASE).match(rel_path):
                return True
        elif fnmatch.fnmatch(name, pattern):
            return True

    return False


def _extract_imports(file_path: str) -> list[tuple[str, ImportKind]]:
    """Parse a Python file and extract all import statements.

    Returns list of (module_name, import_kind) tuples; none if the file does not parse.
    """
    try:
        located_imports = _extract_located_imports(file_path)
    except UnparsableFileError:
        return []
    return [(import_.module_name, import_.import_kind) for import_ in located_imports]


def _parse(file_path: str) -> tuple[str, ast.Module]:
    """Read and parse a Python file; raise UnparsableFileError if that fails."""
    return parse_source(file_path)


def _extract_located_imports(file_path: str) -> list[_LocatedImport]:
    """Parse a Python file and extract imports with their positions.

    Finds import statements and dynamic imports of a literal module name with
    ``importlib.import_module`` or ``__import__``. With
    ``CheckOptions(extended_dependencies=True)``, ``_extract_extended_imports``
    is used instead. Raises ``UnparsableFileError`` if the file does not parse.
    """
    source, tree = _parse(file_path)

    imports: list[_LocatedImport] = []
    lines = _SourceLines(source)
    ignore_directives = _find_ignore_directives(source)
    nodes = _import_analysis_nodes(tree)
    type_checking_ranges = _find_type_checking_ranges(nodes)
    conditional_import_ranges = _find_conditional_import_ranges(nodes)

    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            syntax_kind = _statement_syntax_kind(node)
            kind = _classify_import(
                node,
                syntax_kind,
                type_checking_ranges,
                conditional_import_ranges,
            )
            imports.extend(_statement_imports(node, lines.position(node), kind, syntax_kind))

        elif isinstance(node, ast.Call):
            module_names = _extract_dynamic_import_names(node)
            if not module_names:
                continue
            syntax_kind = ImportKind.DYNAMIC_IMPORT
            kind = _classify_import(
                node,
                syntax_kind,
                type_checking_ranges,
                conditional_import_ranges,
            )
            position = lines.position(node)
            for module_name in module_names:
                imports.append(_locate(position, module_name, kind, syntax_kind))

    return [
        import_
        for import_ in imports
        if not _is_ignored(import_.module_name, import_.line_number, ignore_directives)
    ]


def _extract_extended_imports(file_path: str) -> list[_LocatedImport]:
    """Parse a Python file and extract imports with their positions, for extended dependencies.

    Besides import statements, finds dynamic imports of a literal module name in
    more forms (see ``_dynamic_import``) and attribute chains through imported
    names (``is_reference``), for example ``app.db.query()`` after ``import app``.
    Used with ``CheckOptions(extended_dependencies=True)``. Raises
    ``UnparsableFileError`` if the file does not parse.
    """
    source, tree = _parse(file_path)

    imports: list[_LocatedImport] = []
    lines = _SourceLines(source)
    ignore_directives = _find_ignore_directives(source)
    nodes = list(ast.walk(tree))
    type_checking_ranges = _find_type_checking_ranges(nodes)
    conditional_import_ranges = _find_conditional_import_ranges(nodes)
    qualified_names = _qualified_import_names(nodes)
    is_package_init = os.path.basename(file_path) == "__init__.py"
    bindings: dict[str, _ImportBinding | None] = {}
    rebound_names: set[str] = set()
    attribute_values: set[int] = set()

    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            syntax_kind = _statement_syntax_kind(node)
            kind = _classify_import(
                node,
                syntax_kind,
                type_checking_ranges,
                conditional_import_ranges,
            )
            imports.extend(_statement_imports(node, lines.position(node), kind, syntax_kind))
            for bound_name, bound_module in _bound_names(node):
                if not _is_ignored(bound_module, node.lineno, ignore_directives):
                    _bind(bindings, bound_name, _ImportBinding(bound_module, kind, syntax_kind))

        elif isinstance(node, ast.Call):
            dynamic_import = _dynamic_import(node, qualified_names, is_package_init)
            if dynamic_import is not None:
                syntax_kind = ImportKind.DYNAMIC_IMPORT
                kind = _classify_import(
                    node,
                    syntax_kind,
                    type_checking_ranges,
                    conditional_import_ranges,
                )
                module_name, fromlist = dynamic_import
                imports.append(
                    _locate(lines.position(node), module_name, kind, syntax_kind, aliases=fromlist)
                )

        if isinstance(node, ast.Attribute):
            attribute_values.add(id(node.value))
        rebound_names.update(_names_bound_without_import(node))

    for node in nodes:
        # Only maximal chains: `app.db.query` is one reference, not three.
        if not isinstance(node, ast.Attribute) or id(node) in attribute_values:
            continue
        chain = _attribute_chain(node)
        if chain is None or chain[0] in rebound_names:
            continue
        chain_binding = bindings.get(chain[0])
        if chain_binding is None:
            continue
        kind = (
            ImportKind.TYPE_IMPORT
            if _in_type_checking(node, type_checking_ranges)
            else chain_binding.import_kind
        )
        module_name = _join_import_alias(chain_binding.module_name, ".".join(chain[1:]))
        imports.append(
            _locate(
                lines.position(node),
                module_name,
                kind,
                chain_binding.resolution_kind,
                is_reference=True,
            )
        )

    return [
        import_
        for import_ in imports
        if not _is_ignored(import_.module_name, import_.line_number, ignore_directives)
    ]


def _statement_syntax_kind(node: ast.Import | ast.ImportFrom) -> ImportKind:
    """Return the kind of an import statement by its syntax."""
    if isinstance(node, ast.Import):
        return ImportKind.IMPORT
    return ImportKind.RELATIVE_IMPORT if node.level and node.level > 0 else ImportKind.FROM_IMPORT


def _statement_imports(
    node: ast.Import | ast.ImportFrom,
    position: _Position,
    kind: ImportKind,
    syntax_kind: ImportKind,
) -> list[_LocatedImport]:
    """Return the modules an import statement names, each located at the statement."""
    if isinstance(node, ast.Import):
        return [_locate(position, alias.name, kind, syntax_kind) for alias in node.names]
    fallback_module_name = "." * node.level if node.level and node.module is None else None
    aliases = _module_aliases(node) if node.module else ()
    return [
        _locate(
            position,
            module_name,
            kind,
            syntax_kind,
            fallback_module_name=fallback_module_name,
            aliases=aliases,
        )
        for module_name in _import_from_module_names(node)
    ]


def _bound_names(node: ast.Import | ast.ImportFrom) -> list[tuple[str, str]]:
    """Return (name, module) for each name an import statement binds.

    ``import app.db`` binds ``app`` to module ``app``; ``import app.db as db`` binds
    ``db`` to ``app.db``; ``from app import db`` binds ``db`` to ``app.db``.
    """
    if isinstance(node, ast.Import):
        bound: list[tuple[str, str]] = []
        for alias in node.names:
            top_level = alias.name.split(".")[0]
            if alias.asname:
                bound.append((alias.asname, alias.name))
            else:
                bound.append((top_level, top_level))
        return bound
    base_module = "." * (node.level or 0) + (node.module or "")
    return [
        (alias.asname or alias.name, _join_import_alias(base_module, alias.name))
        for alias in node.names
        if alias.name != "*"
    ]


@dataclass(frozen=True)
class _Position:
    line: int
    column: int
    specifier: str


def _locate(
    position: _Position,
    module_name: str,
    kind: ImportKind,
    syntax_kind: ImportKind,
    *,
    fallback_module_name: str | None = None,
    aliases: tuple[str, ...] = (),
    is_reference: bool = False,
) -> _LocatedImport:
    return _LocatedImport(
        module_name=module_name,
        import_kind=kind,
        line_number=position.line,
        column=position.column,
        specifier=position.specifier,
        resolution_kind=syntax_kind,
        fallback_module_name=fallback_module_name,
        aliases=aliases,
        is_reference=is_reference,
    )


class _SourceLines:
    """The lines of a source file, to locate nodes and quote them as written.

    Each line is encoded and indexed at most once, so locating many nodes on one
    line, or one statement with many names, takes linear time.
    """

    def __init__(self, source: str) -> None:
        self._lines = re.split(r"\r\n|\r|\n", source)
        self._encoded: dict[int, bytes] = {}
        self._char_indexes: dict[int, list[int] | None] = {}

    def position(self, node: ast.expr | ast.stmt) -> _Position:
        return _Position(node.lineno, self._column(node.lineno, node.col_offset), self._text(node))

    def _line(self, lineno: int) -> str:
        return self._lines[lineno - 1] if 0 < lineno <= len(self._lines) else ""

    def _bytes(self, lineno: int) -> bytes:
        encoded = self._encoded.get(lineno)
        if encoded is None:
            encoded = self._encoded[lineno] = self._line(lineno).encode("utf-8")
        return encoded

    def _column(self, lineno: int, col_offset: int) -> int:
        """Return the 1-based character column of a node (``col_offset`` counts UTF-8 bytes)."""
        if lineno not in self._char_indexes:
            line = self._line(lineno)
            # Character index of every byte; None when they are the same (ASCII).
            self._char_indexes[lineno] = (
                None
                if line.isascii()
                else [
                    index
                    for index, char in enumerate(line)
                    for _ in range(len(char.encode("utf-8", errors="replace")))
                ]
                + [len(line)]
            )
        indexes = self._char_indexes[lineno]
        if indexes is None:
            return col_offset + 1
        return indexes[min(col_offset, len(indexes) - 1)] + 1

    def _text(self, node: ast.expr | ast.stmt) -> str:
        """Return the source text of a node on one line, without comments."""
        end_lineno = node.end_lineno if node.end_lineno is not None else node.lineno
        first = self._bytes(node.lineno)
        if end_lineno == node.lineno:
            return first[node.col_offset : node.end_col_offset].decode("utf-8", errors="replace")
        rows = [
            first[node.col_offset :].decode("utf-8", errors="replace"),
            *(self._line(lineno) for lineno in range(node.lineno + 1, end_lineno)),
            self._bytes(end_lineno)[: node.end_col_offset].decode("utf-8", errors="replace"),
        ]
        return _one_line(rows)


_LAYOUT_TOKENS = frozenset(
    {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
    }
)
_NO_SPACE_AFTER = frozenset({"(", "[", "{", "."})
_NO_SPACE_BEFORE = frozenset({")", "]", "}", ".", ","})


def _one_line(rows: list[str]) -> str:
    """Join the lines of a multi-line node into one line, without comments.

    What a line contains is kept as written, quotes and commas included. A line
    break, with the indentation, backslash and comment around it, becomes one
    space, or nothing after an opening bracket or a dot and before a closing
    bracket, a dot or a comma.
    """
    # The brackets make one logical line of it, so indentation is never a token.
    wrapped = ["(", *rows, ")"]
    try:
        tokens = [
            token
            for token in tokenize.generate_tokens(io.StringIO("\n".join(wrapped) + "\n").readline)
            if token.type not in _LAYOUT_TOKENS
        ][1:-1]
    except (SyntaxError, tokenize.TokenError):
        return " ".join(" ".join(rows).split())
    pieces: list[str] = []
    previous: tokenize.TokenInfo | None = None
    for token in tokens:
        if previous is not None:
            if token.start[0] == previous.end[0]:
                pieces.append(wrapped[token.start[0] - 1][previous.end[1] : token.start[1]])
            elif previous.string not in _NO_SPACE_AFTER and token.string not in _NO_SPACE_BEFORE:
                pieces.append(" ")
        (start_row, start_col), (end_row, end_col) = token.start, token.end
        if start_row == end_row:
            pieces.append(wrapped[start_row - 1][start_col:end_col])
        else:
            pieces.append(
                "\n".join(
                    [
                        wrapped[start_row - 1][start_col:],
                        *wrapped[start_row : end_row - 1],
                        wrapped[end_row - 1][:end_col],
                    ]
                )
            )
        previous = token
    return "".join(pieces)


def _bind(
    bindings: dict[str, _ImportBinding | None],
    name: str,
    binding: _ImportBinding,
) -> None:
    """Record an import binding; a name bound to different modules resolves to nothing."""
    if name not in bindings:
        bindings[name] = binding
        return
    existing = bindings[name]
    if existing is None or existing.module_name != binding.module_name:
        bindings[name] = None
    elif existing.import_kind == ImportKind.TYPE_IMPORT:
        # Prefer the binding that also exists at runtime.
        bindings[name] = binding


def _names_bound_without_import(node: ast.AST) -> tuple[str, ...]:
    """Return names that a node binds other than by importing (assignments, parameters, ...)."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return (node.id,)
    if isinstance(node, ast.arg):
        return (node.arg,)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return (node.name,)
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
        return (node.name,)
    if isinstance(node, ast.MatchMapping) and node.rest:
        return (node.rest,)
    return ()


def _attribute_chain(node: ast.Attribute) -> list[str] | None:
    """Return ``['app', 'db', 'query']`` for ``app.db.query``; None if not rooted in a name."""
    attributes: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        attributes.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    return [current.id, *reversed(attributes)]


def _import_analysis_nodes(tree: ast.AST) -> list[ast.AST]:
    """Collect import/context nodes in ast.walk order without visiting inert leaves.

    Unknown node types still use the standard child iterator, so new syntax is
    not silently skipped. Only parser-produced terminal types are pruned.
    """
    pending = deque([tree])
    nodes: list[ast.AST] = []
    while pending:
        node = pending.popleft()
        if isinstance(node, _IMPORT_ANALYSIS_NODE_TYPES):
            nodes.append(node)
        if node._fields and type(node) not in _IMPORT_LEAF_NODE_TYPES:
            pending.extend(ast.iter_child_nodes(node))
    return nodes


def _find_ignore_directives(source: str) -> dict[int, _IgnoreDirective]:
    """Find architecture-ignore directives.

    Supports inline directives on an import line and standalone directives that
    apply to the following line, for example:

    - from x import y  # archunit: ignore
    - # archunit: ignore
      from x import y
    """
    directives: dict[int, _IgnoreDirective] = {}
    for index, line in enumerate(source.splitlines(), start=1):
        match = _IGNORE_DIRECTIVE_REGEX.search(line)
        if match is None:
            continue

        modules = tuple(match.group("modules").split())
        target_line = index + 1 if line.strip().startswith("#") else index
        directives[target_line] = _IgnoreDirective(target_line, modules)
    return directives


def _is_ignored(
    module_name: str,
    line_number: int,
    directives: dict[int, _IgnoreDirective],
) -> bool:
    directive = directives.get(line_number)
    return directive is not None and directive.matches(module_name)


def _extract_dynamic_import_names(node: ast.Call) -> list[str]:
    """Extract literal module names from common dynamic import calls."""
    if not node.args:
        return []

    first_arg = node.args[0]
    if not isinstance(first_arg, ast.Constant) or not isinstance(first_arg.value, str):
        return []
    if first_arg.value.startswith("."):
        # Relative to the package argument, which the extended dependencies evaluate.
        return []

    if isinstance(node.func, ast.Name) and node.func.id in {
        "__import__",
        "import_module",
    }:
        return [first_arg.value]

    if (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "import_module"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "importlib"
    ):
        return [first_arg.value]

    return []


def _qualified_import_names(nodes: list[ast.AST]) -> dict[str, str]:
    """Map names bound by absolute imports to what they import (`il` -> `importlib`)."""
    names: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = alias.name
                else:
                    top_level = alias.name.split(".")[0]
                    names[top_level] = top_level
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def _qualified_name(node: ast.expr, names: dict[str, str]) -> str | None:
    """Return the dotted name of an expression such as `il.import_module`, through imports."""
    attributes: list[str] = []
    while isinstance(node, ast.Attribute):
        attributes.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([names.get(node.id, node.id), *reversed(attributes)])


def _dynamic_import(
    node: ast.Call,
    names: dict[str, str],
    is_package_init: bool,
) -> tuple[str, tuple[str, ...]] | None:
    """Return (module name, fromlist) for a dynamic import with a literal name.

    Recognises `importlib.import_module` (also aliased, with `name=` and a literal,
    `__package__` or `__name__` package for relative names), `__import__` (also via
    `builtins` or `importlib`, with `fromlist` and `level`), `runpy.run_module` and
    `pkgutil.resolve_name`. Used for extended dependencies.
    """
    function = _qualified_name(node.func, names)
    if function in _IMPORT_MODULE_FUNCTIONS:
        module_name = _literal_str(_call_argument(node, 0, "name"))
        if not module_name:
            return None
        if not module_name.startswith("."):
            return module_name, ()
        package_node = _call_argument(node, 1, "package")
        package = _literal_str(package_node)
        if package:
            absolute_name = _absolute_from_package(module_name, package)
            return (absolute_name, ()) if absolute_name else None
        if isinstance(package_node, ast.Name) and (
            package_node.id == "__package__" or (package_node.id == "__name__" and is_package_init)
        ):
            # Relative to this file's package, resolved like `from . import ...`.
            return module_name, ()
        return None

    if function in _DUNDER_IMPORT_FUNCTIONS:
        module_name = _literal_str(_call_argument(node, 0, "name"))
        level_node = _call_argument(node, 4, "level")
        level = 0
        if level_node is not None:
            if not isinstance(level_node, ast.Constant) or type(level_node.value) is not int:
                return None
            level = level_node.value
        if module_name is None or (not module_name and not level) or module_name.startswith("."):
            return None
        fromlist = _literal_str_tuple(_call_argument(node, 3, "fromlist"))
        return "." * level + module_name, fromlist

    if function == "runpy.run_module":
        module_name = _literal_str(_call_argument(node, 0, "mod_name"))
    elif function == "pkgutil.resolve_name":
        module_name = _literal_str(_call_argument(node, 0, "name"))
        module_name = module_name.partition(":")[0] if module_name else None
    else:
        return None
    if not module_name or module_name.startswith("."):
        return None
    return module_name, ()


def _call_argument(node: ast.Call, index: int, keyword: str) -> ast.expr | None:
    """Return a call argument given by position or keyword."""
    if len(node.args) > index:
        argument = node.args[index]
        return None if isinstance(argument, ast.Starred) else argument
    for item in node.keywords:
        if item.arg == keyword:
            return item.value
    return None


def _literal_str(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literal_str_tuple(node: ast.expr | None) -> tuple[str, ...]:
    if not isinstance(node, (ast.List, ast.Tuple)):
        return ()
    values = (_literal_str(element) for element in node.elts)
    return tuple(value for value in values if value and value != "*")


def _absolute_from_package(module_name: str, package: str) -> str | None:
    """Resolve a relative name against a package, like `importlib.util.resolve_name`."""
    level = len(module_name) - len(module_name.lstrip("."))
    bits = package.rsplit(".", level - 1)
    if len(bits) < level:
        return None
    name = module_name[level:]
    return f"{bits[0]}.{name}" if name else bits[0]


def _module_aliases(node: ast.ImportFrom) -> tuple[str, ...]:
    """Return aliases that may refer to imported submodules."""
    return tuple(alias.name for alias in node.names if alias.name != "*")


def _import_from_module_names(node: ast.ImportFrom) -> tuple[str, ...]:
    """Return resolvable module names for a from-import statement."""
    dots = "." * (node.level or 0)
    if node.module:
        return (f"{dots}{node.module}",)

    aliases = tuple(alias.name for alias in node.names if alias.name != "*")
    if dots and aliases:
        return tuple(f"{dots}{alias}" for alias in aliases)
    return (dots,) if dots else ()


def _edge_import_kinds(import_: _LocatedImport) -> tuple[ImportKind, ...]:
    """Return graph labels without losing syntax for conditional imports."""
    resolution_kind = import_.resolution_kind or import_.import_kind
    if (
        import_.import_kind == ImportKind.CONDITIONAL_IMPORT
        and resolution_kind != import_.import_kind
    ):
        return (resolution_kind, import_.import_kind)
    return (import_.import_kind,)


def _classify_import(
    node: ast.AST,
    default_kind: ImportKind,
    type_checking_ranges: list[tuple[int, int]],
    conditional_import_ranges: list[tuple[int, int]],
) -> ImportKind:
    """Classify an import node by special context before syntax kind."""
    if _in_type_checking(node, type_checking_ranges):
        return ImportKind.TYPE_IMPORT
    if _in_conditional_import(node, conditional_import_ranges):
        return ImportKind.CONDITIONAL_IMPORT
    return default_kind


def _find_type_checking_ranges(nodes: list[ast.AST]) -> list[tuple[int, int]]:
    """Find line ranges of TYPE_CHECKING blocks."""
    ranges: list[tuple[int, int]] = []

    for node in nodes:
        if isinstance(node, ast.If):
            # Check for `if TYPE_CHECKING:` pattern
            test = node.test
            is_type_checking = False

            if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
                is_type_checking = True
            elif isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
                is_type_checking = True

            if is_type_checking and node.body:
                start = node.body[0].lineno
                end = max(
                    getattr(n, "end_lineno", n.lineno) for n in node.body if hasattr(n, "lineno")
                )
                ranges.append((start, end))

    return sorted(ranges, key=lambda ele: ele[0])


# ``try``/``except*`` blocks parse to ``ast.TryStar`` (Python 3.11+), which has the
# same ``body`` and ``handlers`` fields as ``ast.Try``.
_TRY_NODE_TYPES: tuple[type[ast.AST], ...] = tuple(
    getattr(ast, name) for name in ("Try", "TryStar") if hasattr(ast, name)
)


def _find_conditional_import_ranges(nodes: list[ast.AST]) -> list[tuple[int, int]]:
    """Find try/except ImportError ranges that contain optional imports."""
    ranges: list[tuple[int, int]] = []

    for node in nodes:
        if not isinstance(node, _TRY_NODE_TYPES):
            continue
        try_node = cast("ast.Try", node)
        if not any(_handles_import_error(handler.type) for handler in try_node.handlers):
            continue

        ranges.extend(_statement_ranges(try_node.body))
        for handler in try_node.handlers:
            if _handles_import_error(handler.type):
                ranges.extend(_statement_ranges(handler.body))

    return sorted(ranges, key=lambda ele: ele[0])


def _handles_import_error(node: ast.expr | None) -> bool:
    """Return True if an except handler catches import-related errors."""
    if node is None:
        return False
    if isinstance(node, ast.Name):
        return node.id in {"ImportError", "ModuleNotFoundError"}
    if isinstance(node, ast.Attribute):
        return node.attr in {"ImportError", "ModuleNotFoundError"}
    if isinstance(node, ast.Tuple):
        return any(_handles_import_error(elt) for elt in node.elts)
    return False


def _statement_ranges(statements: list[ast.stmt]) -> list[tuple[int, int]]:
    """Return line ranges covered by statement blocks."""
    if not statements:
        return []
    start = statements[0].lineno
    end = max(getattr(statement, "end_lineno", statement.lineno) for statement in statements)
    return [(start, end)]


def _in_type_checking(node: ast.AST, ranges: list[tuple[int, int]]) -> bool:
    """Check if a node is inside a TYPE_CHECKING block."""
    if not hasattr(node, "lineno"):
        return False
    lineno = node.lineno
    return any(start <= lineno <= end for start, end in ranges)


def _in_conditional_import(node: ast.AST, ranges: list[tuple[int, int]]) -> bool:
    """Check if a node is inside a try/except ImportError block."""
    if not hasattr(node, "lineno"):
        return False
    lineno = node.lineno
    return any(start <= lineno <= end for start, end in ranges)


def _resolve_import_targets(
    import_: _LocatedImport,
    source_file: str,
    session: _ExtractionSession,
) -> list[tuple[str, bool]]:
    """Resolve an import to (target, is external) pairs, per name for ``from x import ...``.

    ``from package import module`` depends on that module only, as
    ``import package.module`` does; any other imported name is defined in the
    package's ``__init__.py``, which then counts once. Names must match files and
    folders exactly, as for Python's import system.
    """
    resolved, is_external = _resolve_module(import_.module_name, source_file, session)
    if is_external and import_.fallback_module_name is not None:
        fallback, fallback_is_external = _resolve_module(
            import_.fallback_module_name,
            source_file,
            session,
        )
        if fallback and not fallback_is_external:
            resolved, is_external = fallback, False
    # Names imported from a project module (not a package) cannot be submodules.
    if not import_.aliases or (not is_external and not resolved.endswith("/__init__.py")):
        return [(resolved, is_external)]

    alias_targets: list[tuple[str, bool]] = []
    found_internal_alias = False
    for alias in import_.aliases:
        alias_module = _join_import_alias(import_.module_name, alias)
        alias_resolved, alias_is_external = _resolve_module(alias_module, source_file, session)
        alias_targets.append((alias_resolved, alias_is_external))
        found_internal_alias = found_internal_alias or not alias_is_external

    if not is_external:
        # Per imported name: a submodule or subpackage (`from app.db import models`)
        # is a dependency on that module only, as with `import app.db.models`; any
        # other name is defined in the package's __init__.py, which counts once.
        targets = dict.fromkeys(
            resolved if target_is_external else target
            for target, target_is_external in alias_targets
        )
        return [(target, False) for target in targets]
    if found_internal_alias:
        # A namespace package (no __init__.py): its submodules.
        return alias_targets
    return [(resolved, is_external)]


def _join_import_alias(module_name: str, alias: str) -> str:
    """Join a from-import module name with a candidate submodule alias."""
    if not module_name:
        return alias
    if set(module_name) == {"."}:
        return f"{module_name}{alias}"
    return f"{module_name}.{alias}"


def _resolve_module(
    import_name: str,
    source_file: str,
    session: _ExtractionSession,
) -> tuple[str, bool]:
    """Resolve a module name to (project file, False) or (module name, True) if external.

    Names that start with dots are relative to the source file's package.
    """
    if import_name.startswith("."):
        return _resolve_relative_module(import_name, source_file, session)
    resolved = session.absolute_imports.get(import_name)
    if resolved is None:
        try:
            resolved = _resolve_absolute_module(import_name, session)
        except _AmbiguousModuleError as ambiguous:
            raise _ambiguous_import(source_file, ambiguous.module, ambiguous.files) from None
        session.absolute_imports[import_name] = resolved
    return resolved


class _AmbiguousModuleError(Exception):
    """A module that two project roots provide."""

    def __init__(self, module: str, files: tuple[str, str]) -> None:
        super().__init__(module)
        self.module = module
        self.files = files


def _ambiguous_import(source_file: str, module: str, files: tuple[str, str]) -> UserError:
    return UserError(
        f"{_normalize(source_file)!r} imports {module!r}, which two project roots "
        f"contain: {files[0]!r} and {files[1]!r}. The roots share one import namespace, "
        "as the entries of sys.path do, so the import cannot tell the two modules "
        "apart. Check each of these roots in rules of its own."
    )


def _resolve_relative_module(
    import_name: str,
    source_file: str,
    session: _ExtractionSession,
) -> tuple[str, bool]:
    """Resolve a relative module name (starts with dots)."""
    dots = len(import_name) - len(import_name.lstrip("."))
    module_part = import_name[dots:]

    # Navigate up from the source file's directory
    package_dir = os.path.dirname(os.path.abspath(source_file))
    for _ in range(dots - 1):  # -1 because first dot = current package
        package_dir = os.path.dirname(package_dir)

    parts = module_part.split(".") if module_part else []
    resolved = _module_file(session, package_dir, parts)
    if resolved is not None:
        return resolved, False
    return _normalize(os.path.join(package_dir, *parts) + ".py"), True


def _resolve_absolute_module(
    import_name: str,
    session: _ExtractionSession,
) -> tuple[str, bool]:
    """Resolve an absolute module name to a project file, or to itself if external.

    The longest module path that a root contains wins (``shop.api`` when
    ``shop.api.missing`` does not exist). The roots' parent folders come next, for a
    root that is itself a package, so that imports start with its name; a module
    found there outside every root is external.

    Raises:
        _AmbiguousModuleError: If two roots contain the module as analysed files. The
            roots share one import namespace, as the entries of ``sys.path`` do, so
            the import could mean either; a file that a root excludes does not count.
    """
    parts = import_name.split(".")
    for search_roots in (session.roots, session.parent_roots):
        for end in range(len(parts), 0, -1):
            found = [
                resolved
                for root in search_roots
                if (resolved := _module_file(session, root, parts[:end])) is not None
            ]
            if not found:
                continue
            analysed = list(
                dict.fromkeys(path for path in found if path in session.normalized_py_file_set)
            )
            if len(analysed) > 1:
                raise _AmbiguousModuleError(".".join(parts[:end]), (analysed[0], analysed[1]))
            if session.contains(found[0]):
                return found[0], False
            return import_name, True
    return import_name, True


def _module_file(session: _ExtractionSession, directory: str, parts: list[str]) -> str | None:
    """Return the file that imports module `parts` from `directory`, or None.

    That is `<parts>.py`, else `<parts>/__init__.py`. Every name must match
    exactly, as for Python's import system: on macOS and Windows,
    `os.path.isfile("app/models/User.py")` is also true for `app/models/user.py`,
    which `from app.models import User` does not import.
    """
    for name in parts[:-1]:
        if name not in session.entries(directory):
            return None
        directory = os.path.join(directory, name)
    if parts:
        module = os.path.join(directory, f"{parts[-1]}.py")
        if f"{parts[-1]}.py" in session.entries(directory) and os.path.isfile(module):
            return _normalize(os.path.abspath(module))
        if parts[-1] not in session.entries(directory):
            return None
        directory = os.path.join(directory, parts[-1])
    init = os.path.join(directory, "__init__.py")
    if "__init__.py" in session.entries(directory) and os.path.isfile(init):
        return _normalize(os.path.abspath(init))
    return None


def _merge_edges(edges: list[Edge]) -> list[Edge]:
    """Merge edges with same source and target, combining import kinds and locations."""
    groups: dict[tuple[str, str], list[Edge]] = {}
    for edge in edges:
        groups.setdefault((edge.source, edge.target), []).append(edge)

    merged: list[Edge] = []
    for group in groups.values():
        if len(group) == 1:
            merged.append(group[0])
            continue
        kinds = {kind for edge in group for kind in edge.import_kinds}
        locations = {location for edge in group for location in edge.locations}
        merged.append(
            Edge(
                source=group[-1].source,
                target=group[-1].target,
                external=group[-1].external,
                import_kinds=tuple(sorted(kinds, key=lambda k: k.value)),
                locations=tuple(sorted(locations, key=lambda loc: (loc.line, loc.column))),
                parse_error=next((e.parse_error for e in group if e.parse_error), None),
            )
        )
    return merged
