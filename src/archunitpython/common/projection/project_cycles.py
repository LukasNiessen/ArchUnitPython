"""High-level cycle detection on projected graphs."""

from __future__ import annotations

from collections.abc import Callable

from archunitpython.common.extraction.graph import Edge
from archunitpython.common.projection.cycles.cycles import calculate_cycles
from archunitpython.common.projection.cycles.model import NumberEdge
from archunitpython.common.projection.cycles.shortest_cycles import calculate_shortest_cycles
from archunitpython.common.projection.edge_projections import per_internal_edge
from archunitpython.common.projection.project_edges import project_edges
from archunitpython.common.projection.types import ProjectedEdge

ProjectedCycles = list[list[ProjectedEdge]]


def project_internal_cycles(graph: list[Edge]) -> ProjectedCycles:
    """Find cycles among internal edges of a raw graph."""
    edges = project_edges(graph, per_internal_edge())
    return project_cycles(edges)


def project_cycles(edges: list[ProjectedEdge]) -> ProjectedCycles:
    """Find every simple cycle. Their number can grow exponentially with the graph."""
    return _CycleProcessor().find_cycles(edges)


def project_shortest_cycles(edges: list[ProjectedEdge]) -> ProjectedCycles:
    """For every node on a cycle, the shortest cycle through it.

    See ``calculate_shortest_cycles``: at most one cycle per node, and together they
    pass through every node that is on a cycle.
    """
    return _CycleProcessor().find_cycles(edges, calculate_shortest_cycles)


class _CycleProcessor:
    """Converts between string labels and numeric IDs for cycle detection."""

    def __init__(self) -> None:
        self._label_to_id: dict[str, int] = {}
        self._id_to_label: dict[int, str] = {}
        self._source_edges: list[ProjectedEdge] = []

    def find_cycles(
        self,
        edges: list[ProjectedEdge],
        calculate: Callable[[list[NumberEdge]], list[list[NumberEdge]]] = calculate_cycles,
    ) -> ProjectedCycles:
        domain_edges = self._to_domain(edges)
        cycles = calculate(domain_edges)
        return self._from_domain(cycles)

    def _to_domain(self, edges: list[ProjectedEdge]) -> list[NumberEdge]:
        self._source_edges = edges
        self._label_to_id = {}
        self._id_to_label = {}
        index = 0

        for e in edges:
            if e.source_label not in self._label_to_id:
                self._label_to_id[e.source_label] = index
                self._id_to_label[index] = e.source_label
                index += 1
            if e.target_label not in self._label_to_id:
                self._label_to_id[e.target_label] = index
                self._id_to_label[index] = e.target_label
                index += 1

        return [
            NumberEdge(
                from_node=self._label_to_id[e.source_label],
                to_node=self._label_to_id[e.target_label],
            )
            for e in edges
        ]

    def _from_domain(self, cycles: list[list[NumberEdge]]) -> ProjectedCycles:
        result: ProjectedCycles = []
        # The first projected edge per label pair, looked up once instead of per cycle edge.
        by_labels: dict[tuple[str, str], ProjectedEdge] = {}
        for source_edge in self._source_edges:
            by_labels.setdefault((source_edge.source_label, source_edge.target_label), source_edge)

        for cycle in cycles:
            projected_cycle: list[ProjectedEdge] = []
            for e in cycle:
                found = by_labels.get(
                    (self._id_to_label[e.from_node], self._id_to_label[e.to_node])
                )
                if found:
                    projected_cycle.append(found)
            if projected_cycle:
                result.append(projected_cycle)

        return result
