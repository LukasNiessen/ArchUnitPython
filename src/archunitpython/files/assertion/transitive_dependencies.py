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
    """One shortest chain for each checked file and each forbidden file it reaches."""
    unknown_files: set[str]
    """Files on a path from a checked file whose dependencies are unknown."""


def gather_transitive_dependency_violations(
    edges: Iterable[ProjectedEdge],
    subjects: Iterable[str],
    is_subject: Callable[[str], bool],
    is_object: Callable[[str], bool],
    unknown_files: frozenset[str] = frozenset(),
) -> TransitiveSearch:
    """Find, for each subject, the files matching the object patterns that it reaches.

    A breadth-first search from each subject follows the dependencies and returns
    the shortest chain to each object it reaches. The search does not continue past
    an object, so a chain ends at the first forbidden file on its way, and it does
    not continue through another subject, whose own chain is reported instead: when
    ``a.py -> b.py -> db.py`` and both ``a.py`` and ``b.py`` are checked, the
    violation is ``b.py -> db.py``. Files in ``unknown_files`` (files that did not
    parse) are reported when a search reaches them, since their dependencies are
    unknown.

    Args:
        edges: Internal dependencies between files, without self-edges.
        subjects: The checked files, in the order to report them.
        is_subject: Whether a file is checked.
        is_object: Whether a file must not be reached.
        unknown_files: Files whose dependencies are unknown.
    """
    outgoing: dict[str, list[ProjectedEdge]] = {}
    incoming: dict[str, list[str]] = {}
    for edge in edges:
        if edge.source_label == edge.target_label:
            continue
        outgoing.setdefault(edge.source_label, []).append(edge)
        incoming.setdefault(edge.target_label, []).append(edge.source_label)

    # The searches arrive only at targets of edges. Matching each once, instead of on
    # every visit of every search, keeps large connected regions fast.
    objects = {label for label in incoming if is_object(label)}
    checked = {label for label in incoming if is_subject(label)}
    # Only files from which a forbidden or unknown file can be reached are worth
    # visiting; finding them once keeps each search small.
    targets = objects | set(unknown_files)
    leads_to_target = set(targets)
    pending = deque(targets)
    while pending:
        for source in incoming.get(pending.popleft(), ()):
            if source not in leads_to_target:
                leads_to_target.add(source)
                pending.append(source)

    violations: list[Violation] = []
    reached_unknown: set[str] = set()
    for subject in subjects:
        if subject in unknown_files:
            reached_unknown.add(subject)
        if subject not in leads_to_target:
            continue
        reached_by: dict[str, ProjectedEdge] = {}
        visited = {subject}
        queue = deque([subject])
        reached_objects: list[str] = []
        while queue:
            for edge in outgoing.get(queue.popleft(), ()):
                target = edge.target_label
                if target in visited or target not in leads_to_target:
                    continue
                visited.add(target)
                reached_by[target] = edge
                if target in objects:
                    reached_objects.append(target)
                elif target in unknown_files:
                    reached_unknown.add(target)
                elif target not in checked:
                    queue.append(target)
        for reached in reached_objects:
            chain: list[ProjectedEdge] = []
            node = reached
            while node != subject:
                chain.append(reached_by[node])
                node = reached_by[node].source_label
            chain.reverse()
            violations.append(ViolatingTransitiveFileDependency(chain=chain))
    return TransitiveSearch(violations=violations, unknown_files=reached_unknown)
