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
    """One violation for each checked file that reaches a forbidden file: the
    shortest chain to the nearest one."""
    unknown_files: set[str]
    """Files on a path from a checked file whose dependencies are unknown."""


def gather_transitive_dependency_violations(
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
    are checked, the violation is ``b.py -> db.py``. Files in ``unknown_files``
    (files that did not parse) are reported when a subject reaches them, since their
    dependencies are unknown.

    One breadth-first search backwards from the forbidden files finds, for every
    file, its shortest way to one of them, so the search takes time linear in the
    size of the graph, however many files are checked.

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
    # In the order of the graph, so that of two equally near forbidden files, the
    # one imported first is reported, on every run.
    ordered_objects = [label for label in incoming if is_object(label)]
    objects = set(ordered_objects)
    checked = {label for label in outgoing if is_subject(label)}

    # For each file that is neither checked nor forbidden: the first edge of its
    # shortest way to a forbidden file, which goes through such files only.
    next_edge: dict[str, ProjectedEdge] = {}
    pending = deque(ordered_objects)
    while pending:
        target = pending.popleft()
        for edge in incoming.get(target, ()):
            source = edge.source_label
            if source in objects or source in checked or source in next_edge:
                continue
            next_edge[source] = edge
            pending.append(source)

    violations: list[Violation] = []
    reached_unknown: set[str] = set()
    for subject in subjects:
        if subject in unknown_files:
            reached_unknown.add(subject)
        best: list[ProjectedEdge] | None = None
        for edge in outgoing.get(subject, ()):
            chain = _chain_from(edge, objects, next_edge)
            if chain is not None and (best is None or len(chain) < len(best)):
                best = chain
        if best is not None:
            violations.append(ViolatingTransitiveFileDependency(chain=best))
    reached_unknown |= _reached_unknown_files(outgoing, subjects, objects, checked, unknown_files)
    return TransitiveSearch(violations=violations, unknown_files=reached_unknown)


def _chain_from(
    first: ProjectedEdge, objects: set[str], next_edge: dict[str, ProjectedEdge]
) -> list[ProjectedEdge] | None:
    """The chain that starts with ``first`` and follows the shortest way to a forbidden
    file, or ``None`` if there is no such way."""
    chain = [first]
    node = first.target_label
    while node not in objects:
        edge = next_edge.get(node)
        if edge is None:
            return None
        chain.append(edge)
        node = edge.target_label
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
