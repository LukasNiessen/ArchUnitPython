"""Cumulative component dependency metrics (Lakos): CCD, ACD, RACD, NCCD.

CCD is the sum, over every component, of how many components it can reach,
itself included. ACD is that sum divided by the number of components. RACD is
ACD divided by the number of components. NCCD is ACD divided by the ACD of a
balanced binary tree with the same number of components.

A component with no outgoing edge still depends on itself, so its count is 1.
A cycle makes every member of the cycle reachable from every other member.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CumulativeDependencyMetrics:
    """Whole-graph cumulative dependency scores."""

    component_count: int
    ccd: float
    acd: float
    racd: float
    nccd: float


def calculate_cumulative_dependency_metrics(
    edges: dict[str, set[str]],
) -> CumulativeDependencyMetrics:
    """Calculate CCD, ACD, RACD and NCCD for a directed component graph.

    ``edges`` maps each component to the components it depends on. A component
    may be absent when nothing depends on it and it depends on nothing; pass
    every component as a key to count it. Edges to unknown components are
    ignored, and a component is not listed as depending on itself.

    An empty graph is all zeros: there is no tree to compare NCCD with.
    """
    # Only components that are keys are part of the selected set. Edges that
    # point outside it do not add components.
    nodes = set(edges)
    count = len(nodes)
    if count == 0:
        return CumulativeDependencyMetrics(0, 0.0, 0.0, 0.0, 0.0)

    adjacency = {
        node: {target for target in edges.get(node, ()) if target in nodes} for node in nodes
    }
    depends_on = {node: _reachable(node, adjacency) for node in nodes}
    ccd = float(sum(len(reached) for reached in depends_on.values()))
    acd = ccd / count
    racd = acd / count
    tree = _balanced_binary_tree_acd(count)
    nccd = acd / tree
    return CumulativeDependencyMetrics(count, ccd, acd, racd, nccd)


def _reachable(start: str, adjacency: dict[str, set[str]]) -> set[str]:
    """Return every component reachable from start, including start."""
    reached = {start}
    pending = [start]
    while pending:
        current = pending.pop()
        for target in adjacency[current]:
            if target not in reached:
                reached.add(target)
                pending.append(target)
    return reached


def _balanced_binary_tree_acd(count: int) -> float:
    """Return the ACD of a balanced binary dependency tree of ``count`` nodes.

    The root depends only on itself. Every other node depends on itself and on
    each ancestor. Node counts at the levels of a complete tree give the closed
    form ``(count + 1) * log2(count + 1) / count - 1``.
    """
    if count <= 0:
        return 0.0
    if count == 1:
        return 1.0
    size = count + 1
    return size * math.log2(size) / count - 1.0
