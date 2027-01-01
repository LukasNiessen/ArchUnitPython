"""Violation gathering for transitive file dependency rules."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from archunitpython.common.assertion.violation import Violation
from archunitpython.common.projection.types import ProjectedEdge


@dataclass
class ViolatingTransitiveFileDependency(Violation):
    """A chain of dependencies from a checked file to a file it must not reach.

    The first edge starts at the checked file and the last one ends at the forbidden
    file; a direct dependency is a chain of one edge.
    """

    chain: list[ProjectedEdge]


@dataclass
class TransitiveSearch:
    """The result of a transitive dependency search."""

    violations: list[Violation]
    """One violation for each checked file that reaches a forbidden file without
    passing another checked file: the shortest chain to the nearest one."""
    unknown_files: set[str]
    """Files on a path from a checked file whose dependencies are unknown."""


@dataclass(frozen=True)
class _Way:
    """The shortest way from a file to one forbidden file."""

    end: str
    """The forbidden file."""
    length: int
    """The number of edges on the way."""
    first: ProjectedEdge | None
    """The first edge of the way; None at the forbidden file itself."""


def search_transitive_dependencies(
    edges: Iterable[ProjectedEdge],
    subjects: Iterable[str],
    is_subject: Callable[[str], bool],
    is_object: Callable[[str], bool],
    unknown_files: frozenset[str] = frozenset(),
) -> TransitiveSearch:
    """Find, for each subject that reaches a file matching the object patterns, the
    shortest chain to the nearest such file.

    There is one violation per subject, however many forbidden files it reaches,
    so a barrel that re-exports many forbidden files gives one violation per
    checked file, not one per pair. A chain ends at the first forbidden file on its
    way, and it does not continue through another subject, whose own chain is
    reported instead: when ``a.py -> b.py -> db.py`` and both ``a.py`` and ``b.py``
    are checked, the violation is ``b.py -> db.py``. A subject that is forbidden
    itself is not reported for reaching itself, only for reaching another forbidden
    file. Of equally short chains, the one whose edges come first in the graph is
    reported, on every run. Files in ``unknown_files`` (files that did not parse) are
    reported when a subject reaches them, since their dependencies are unknown.

    One breadth-first search backwards from the forbidden files finds, for every
    file, its shortest ways to the two nearest of them, so the search takes time
    linear in the size of the graph and of the chains it reports, however many files
    are checked.

    Args:
        edges: Internal dependencies between files, without self-edges.
        subjects: The checked files, in the order to report them.
        is_subject: Whether a file is checked.
        is_object: Whether a file must not be reached.
        unknown_files: Files whose dependencies are unknown.
    """
    subjects = list(subjects)
    outgoing: dict[str, list[ProjectedEdge]] = {}
    incoming: dict[str, list[ProjectedEdge]] = {}
    for edge in edges:
        if edge.source_label == edge.target_label:
            continue
        outgoing.setdefault(edge.source_label, []).append(edge)
        incoming.setdefault(edge.target_label, []).append(edge)

    # Chains arrive only at targets of edges; matching each once keeps this linear.
    # In graph order, so that ties are broken the same way on every run.
    ordered_objects = [label for label in incoming if is_object(label)]
    objects = set(ordered_objects)
    checked = {label for label in outgoing if is_subject(label)}

    # For each file, its shortest ways to the two nearest forbidden files, through
    # files that are neither checked nor forbidden. Two, so that a subject that is
    # forbidden itself still finds the nearest forbidden file other than itself.
    ways: dict[str, list[_Way]] = {label: [_Way(label, 0, None)] for label in ordered_objects}
    pending = deque((label, ways[label][0]) for label in ordered_objects)
    while pending:
        target, way = pending.popleft()
        for edge in incoming.get(target, ()):
            source = edge.source_label
            if source in objects or source in checked:
                continue
            known = ways.setdefault(source, [])
            if len(known) == 2 or any(other.end == way.end for other in known):
                continue
            longer = _Way(way.end, way.length + 1, edge)
            known.append(longer)
            pending.append((source, longer))

    violations: list[Violation] = []
    reached_unknown: set[str] = set()
    for subject in subjects:
        if subject in unknown_files:
            reached_unknown.add(subject)
        best: tuple[ProjectedEdge, _Way] | None = None
        for edge in outgoing.get(subject, ()):
            candidate = next((w for w in ways.get(edge.target_label, ()) if w.end != subject), None)
            if candidate is not None and (best is None or candidate.length < best[1].length):
                best = (edge, candidate)
        if best is not None:
            violations.append(ViolatingTransitiveFileDependency(chain=_chain(*best, ways)))
    reached_unknown |= _reached_unknown_files(outgoing, subjects, objects, checked, unknown_files)
    return TransitiveSearch(violations=violations, unknown_files=reached_unknown)


def _chain(first: ProjectedEdge, way: _Way, ways: dict[str, list[_Way]]) -> list[ProjectedEdge]:
    """The chain that starts with ``first`` and then follows ``way`` to its end."""
    chain = [first]
    while way.first is not None:
        chain.append(way.first)
        way = next(w for w in ways[way.first.target_label] if w.end == way.end)
    return chain


def _reached_unknown_files(
    outgoing: dict[str, list[ProjectedEdge]],
    subjects: Iterable[str],
    objects: set[str],
    checked: set[str],
    unknown_files: frozenset[str],
) -> set[str]:
    """The files in ``unknown_files`` that a subject reaches without passing a
    forbidden file or another subject."""
    if not unknown_files:
        return set()
    starts = list(subjects)
    visited = set(starts)
    pending = deque(starts)
    reached: set[str] = set()
    while pending:
        for edge in outgoing.get(pending.popleft(), ()):
            target = edge.target_label
            if target in visited:
                continue
            visited.add(target)
            if target in unknown_files:
                reached.add(target)
            elif target not in objects and target not in checked:
                pending.append(target)
    return reached
