"""Tests for cycle detection algorithms."""

import random

import pytest

from archunitpython.common.extraction.graph import Edge
from archunitpython.common.projection.cycles.cycles import calculate_cycles
from archunitpython.common.projection.cycles.johnsons_apsp import JohnsonsAPSP
from archunitpython.common.projection.cycles.model import NumberEdge
from archunitpython.common.projection.cycles.shortest_cycles import calculate_shortest_cycles
from archunitpython.common.projection.cycles.tarjan_scc import TarjanSCC
from archunitpython.common.projection.project_cycles import (
    project_cycles,
    project_internal_cycles,
    project_shortest_cycles,
)
from archunitpython.common.projection.types import ProjectedEdge


def cycle(*nodes: int) -> list[NumberEdge]:
    """A cycle written as its nodes, e.g. cycle(1, 2, 3) for 1 -> 2 -> 3 -> 1."""
    return [NumberEdge(node, nodes[(i + 1) % len(nodes)]) for i, node in enumerate(nodes)]


def ring(length: int) -> list[NumberEdge]:
    return [NumberEdge(i, (i + 1) % length) for i in range(length)]


def random_graph(rng: random.Random, nodes: int, density: float) -> list[NumberEdge]:
    pairs = [(a, b) for a in range(nodes) for b in range(nodes) if rng.random() < density]
    rng.shuffle(pairs)
    return [NumberEdge(a, b) for a, b in pairs]


def all_simple_cycles(edges: list[NumberEdge]) -> list[list[NumberEdge]]:
    """Brute force: per start node (in order of first appearance), every simple path
    back to it, neighbours in edge order, avoiding earlier start nodes. That is the
    order in which Johnson's algorithm reports cycles."""
    adjacency: dict[int, list[int]] = {}
    for edge in edges:
        adjacency.setdefault(edge.from_node, [])
        adjacency.setdefault(edge.to_node, [])
        if edge.to_node not in adjacency[edge.from_node]:
            adjacency[edge.from_node].append(edge.to_node)
    done: set[int] = set()
    cycles: list[list[NumberEdge]] = []

    def extend(start: int, path: list[int]) -> None:
        for following in adjacency[path[-1]]:
            if following == start:
                cycles.append(cycle(*path))
            elif following not in done and following not in path:
                extend(start, [*path, following])

    for start in adjacency:
        extend(start, [start])
        done.add(start)
    return cycles


def canonical(cycles: list[list[NumberEdge]]) -> set[tuple[int, ...]]:
    """Cycles as node tuples that start at their smallest node."""
    result = set()
    for found in cycles:
        nodes = [edge.from_node for edge in found]
        first = nodes.index(min(nodes))
        result.add(tuple(nodes[first:] + nodes[:first]))
    return result


def _module_graphs() -> list[list[NumberEdge]]:
    rng = random.Random(1)
    graphs = []
    for _ in range(5):
        pairs = {(a, b) for a in range(30) for b in range(30) if a != b and rng.random() < 0.085}
        graphs.append([NumberEdge(a, b) for a, b in sorted(pairs)])
    return graphs


MODULE_GRAPHS = _module_graphs()

# The graph of the TypeScript Johnson test: five simple cycles.
JOHNSON_GRAPH = [
    NumberEdge(1, 2),
    NumberEdge(1, 5),
    NumberEdge(2, 3),
    NumberEdge(3, 1),
    NumberEdge(3, 2),
    NumberEdge(3, 4),
    NumberEdge(3, 6),
    NumberEdge(4, 5),
    NumberEdge(5, 2),
    NumberEdge(6, 4),
]


class TestTarjanSCC:
    def test_no_cycles(self):
        # A → B → C (no cycle)
        edges = [NumberEdge(0, 1), NumberEdge(1, 2)]
        tarjan = TarjanSCC()
        sccs = tarjan.find_strongly_connected_components(edges)
        assert len(sccs) == 0

    def test_simple_cycle(self):
        # A → B → A
        edges = [NumberEdge(0, 1), NumberEdge(1, 0)]
        tarjan = TarjanSCC()
        sccs = tarjan.find_strongly_connected_components(edges)
        assert len(sccs) == 1
        assert len(sccs[0]) == 2

    def test_triangle_cycle(self):
        # A → B → C → A
        edges = [NumberEdge(0, 1), NumberEdge(1, 2), NumberEdge(2, 0)]
        tarjan = TarjanSCC()
        sccs = tarjan.find_strongly_connected_components(edges)
        assert len(sccs) == 1
        assert len(sccs[0]) == 3

    def test_two_separate_cycles(self):
        # A → B → A and C → D → C (disconnected)
        edges = [
            NumberEdge(0, 1),
            NumberEdge(1, 0),
            NumberEdge(2, 3),
            NumberEdge(3, 2),
        ]
        tarjan = TarjanSCC()
        sccs = tarjan.find_strongly_connected_components(edges)
        assert len(sccs) == 2

    def test_complex_graph(self):
        # A → B → C → A, C → D (D is not in cycle)
        edges = [
            NumberEdge(0, 1),
            NumberEdge(1, 2),
            NumberEdge(2, 0),
            NumberEdge(2, 3),
        ]
        tarjan = TarjanSCC()
        sccs = tarjan.find_strongly_connected_components(edges)
        assert len(sccs) == 1  # Only the A-B-C cycle

    def test_components_come_in_completion_order_with_edges_in_input_order(self):
        edges = [
            NumberEdge(0, 1),
            NumberEdge(1, 2),
            NumberEdge(2, 3),
            NumberEdge(3, 2),
            NumberEdge(1, 0),
        ]

        sccs = TarjanSCC().find_strongly_connected_components(edges)

        assert sccs == [
            [NumberEdge(2, 3), NumberEdge(3, 2)],
            [NumberEdge(0, 1), NumberEdge(1, 0)],
        ]

    def test_long_ring_without_recursion(self):
        sccs = TarjanSCC().find_strongly_connected_components(ring(20000))

        assert len(sccs) == 1
        assert len(sccs[0]) == 20000


class TestJohnsonsAPSP:
    def test_simple_cycle(self):
        # A ↔ B
        edges = [NumberEdge(0, 1), NumberEdge(1, 0)]
        johnson = JohnsonsAPSP()
        cycles = johnson.find_simple_cycles(edges)
        assert len(cycles) == 1
        cycle_nodes = {e.from_node for e in cycles[0]}
        assert cycle_nodes == {0, 1}

    def test_triangle_finds_one_cycle(self):
        # A → B → C → A
        edges = [NumberEdge(0, 1), NumberEdge(1, 2), NumberEdge(2, 0)]
        johnson = JohnsonsAPSP()
        cycles = johnson.find_simple_cycles(edges)
        assert len(cycles) == 1
        assert len(cycles[0]) == 3

    def test_complete_graph_finds_all_cycles(self):
        # Complete graph on 3 nodes: A↔B, B↔C, A↔C
        edges = [
            NumberEdge(0, 1),
            NumberEdge(1, 0),
            NumberEdge(1, 2),
            NumberEdge(2, 1),
            NumberEdge(0, 2),
            NumberEdge(2, 0),
        ]
        johnson = JohnsonsAPSP()
        cycles = johnson.find_simple_cycles(edges)
        # Should find multiple cycles: AB, BC, AC, ABC, ACB
        assert len(cycles) >= 3

    def test_matches_brute_force_on_small_random_graphs(self):
        rng = random.Random(7)
        for _ in range(300):
            edges = random_graph(rng, rng.randint(1, 7), rng.choice([0.15, 0.3, 0.5]))

            assert JohnsonsAPSP().find_simple_cycles(edges) == all_simple_cycles(edges), edges

    def test_chain_of_mutual_imports(self):
        # The smallest graphs on which the recursive version unblocked forever.
        edges = [*cycle(0, 1), *cycle(1, 2), *cycle(2, 3)]

        assert JohnsonsAPSP().find_simple_cycles(edges) == [cycle(0, 1), cycle(1, 2), cycle(2, 3)]

    def test_complete_graph_on_five_nodes(self):
        # Sum over k = 2..5 of C(5, k) * (k - 1)! = 10 + 20 + 30 + 24
        edges = [NumberEdge(a, b) for a in range(5) for b in range(5) if a != b]

        assert len(JohnsonsAPSP().find_simple_cycles(edges)) == 84

    def test_long_ring_without_recursion(self):
        cycles = JohnsonsAPSP().find_simple_cycles(ring(20000))

        assert cycles == [ring(20000)]


class TestCalculateCycles:
    def test_acyclic(self):
        edges = [NumberEdge(0, 1), NumberEdge(1, 2)]
        cycles = calculate_cycles(edges)
        assert len(cycles) == 0

    def test_single_cycle(self):
        edges = [NumberEdge(0, 1), NumberEdge(1, 0)]
        cycles = calculate_cycles(edges)
        assert len(cycles) == 1

    def test_multiple_overlapping_cycles(self):
        # A → B → C → A, B → A
        edges = [
            NumberEdge(0, 1),
            NumberEdge(1, 2),
            NumberEdge(2, 0),
            NumberEdge(1, 0),
        ]
        cycles = calculate_cycles(edges)
        assert len(cycles) >= 2  # A→B→A and A→B→C→A

    def test_ring_of_1500_modules(self):
        assert calculate_cycles(ring(1500)) == [ring(1500)]

    @pytest.mark.parametrize("trial", range(5))
    def test_random_module_graphs(self, trial):
        # Sparse graphs like a module graph (30 nodes, about 2.5 imports per node),
        # with 608 to 18114 simple cycles; the recursive version failed on all five.
        edges = MODULE_GRAPHS[trial]
        expected = all_simple_cycles(edges)

        assert JohnsonsAPSP().find_simple_cycles(edges) == expected
        assert canonical(calculate_cycles(edges)) == canonical(expected)
        assert len(calculate_cycles(edges)) == len(expected)


class TestShortestCycles:
    @pytest.mark.parametrize(
        "edges",
        [
            [],
            [NumberEdge(0, 1), NumberEdge(1, 2)],
            [NumberEdge(0, 1), NumberEdge(2, 3)],
            [NumberEdge(0, 0)],
        ],
    )
    def test_finds_no_cycle(self, edges):
        assert calculate_shortest_cycles(edges) == []

    def test_finds_a_cycle_of_two(self):
        assert calculate_shortest_cycles(cycle(0, 1)) == [cycle(0, 1)]

    def test_lists_the_shortest_cycle_through_each_node_once_shortest_first(self):
        # Through 1: 1-2-3, 2: 2-3, 3: 2-3 again, 5: 1-5-2-3, 4: 2-3-4-5, 6: 2-3-6-4-5
        assert calculate_shortest_cycles(JOHNSON_GRAPH) == [
            cycle(2, 3),
            cycle(1, 2, 3),
            cycle(1, 5, 2, 3),
            cycle(2, 3, 4, 5),
            cycle(2, 3, 6, 4, 5),
        ]

    def test_passes_through_every_node_that_is_on_a_cycle(self):
        edges = [*JOHNSON_GRAPH, NumberEdge(7, 1)]

        nodes = {edge.from_node for found in calculate_shortest_cycles(edges) for edge in found}

        assert sorted(nodes) == [1, 2, 3, 4, 5, 6]

    def test_handles_separate_groups_of_cycles(self):
        edges = [*cycle(0, 1), *cycle(2, 3, 4)]

        assert calculate_shortest_cycles(edges) == [cycle(0, 1), cycle(2, 3, 4)]

    def test_stays_small_where_the_number_of_simple_cycles_explodes(self):
        # A package __init__ (node 0) imports 12 modules that import the package and
        # each other: far more than a million simple cycles. Each module's shortest
        # cycle is the import of its own package.
        modules = range(1, 13)
        edges = [
            *(edge for module in modules for edge in cycle(0, module)),
            *(NumberEdge(a, b) for a in modules for b in modules if a != b),
        ]

        assert calculate_shortest_cycles(edges) == [cycle(0, module) for module in modules]

    def test_handles_long_cycles(self):
        cycles = calculate_shortest_cycles(ring(20000))

        assert cycles == [ring(20000)]

    def test_searches_long_cycles_with_a_shortcut(self):
        # A ring of 400 nodes with one shortcut from 0 to 200: nodes 1..199 lie
        # only on the whole ring.
        edges = [*ring(400), NumberEdge(0, 200)]

        assert calculate_shortest_cycles(edges) == [
            cycle(0, *range(200, 400)),
            cycle(*range(400)),
        ]

    def test_shortest_cycle_through_every_node_on_random_graphs(self):
        rng = random.Random(11)
        for _ in range(300):
            edges = random_graph(rng, rng.randint(1, 7), rng.choice([0.15, 0.3, 0.5]))
            shortest: dict[int, int] = {}
            for found in all_simple_cycles(edges):
                if len(found) > 1:
                    for edge in found:
                        shortest[edge.from_node] = min(
                            shortest.get(edge.from_node, len(found)), len(found)
                        )

            listed = calculate_shortest_cycles(edges)

            through: dict[int, int] = {}
            for found in listed:
                assert all(edge in edges for edge in found)
                for edge in found:
                    through[edge.from_node] = min(
                        through.get(edge.from_node, len(found)), len(found)
                    )
            assert through == shortest, edges
            assert len(canonical(listed)) == len(listed)
            assert listed == sorted(listed, key=len)


class TestProjectCycles:
    def test_no_cycles(self):
        edges = [
            ProjectedEdge(source_label="a", target_label="b"),
        ]
        cycles = project_cycles(edges)
        assert len(cycles) == 0

    def test_simple_cycle(self):
        edges = [
            ProjectedEdge(source_label="a", target_label="b"),
            ProjectedEdge(source_label="b", target_label="a"),
        ]
        cycles = project_cycles(edges)
        assert len(cycles) == 1
        labels = {e.source_label for e in cycles[0]}
        assert labels == {"a", "b"}

    def test_preserves_cumulated_edges(self):
        raw_edge = Edge(source="x.py", target="y.py", external=False)
        edges = [
            ProjectedEdge(
                source_label="a",
                target_label="b",
                cumulated_edges=[raw_edge],
            ),
            ProjectedEdge(
                source_label="b",
                target_label="a",
                cumulated_edges=[raw_edge],
            ),
        ]
        cycles = project_cycles(edges)
        assert len(cycles) == 1
        for edge in cycles[0]:
            assert len(edge.cumulated_edges) == 1


class TestProjectShortestCycles:
    def test_returns_the_projected_edges_of_each_cycle(self):
        edges = [
            ProjectedEdge(source_label="c", target_label="a"),
            ProjectedEdge(source_label="a", target_label="b"),
            ProjectedEdge(source_label="b", target_label="c"),
            ProjectedEdge(source_label="b", target_label="a"),
        ]

        cycles = project_shortest_cycles(edges)

        # Shortest first; each cycle starts at the label that appears first.
        assert cycles == [
            [edges[1], edges[3]],
            [edges[0], edges[1], edges[2]],
        ]


class TestProjectInternalCycles:
    def test_no_cycles_in_acyclic_graph(self):
        graph = [
            Edge(source="a.py", target="a.py", external=False),
            Edge(source="b.py", target="b.py", external=False),
            Edge(source="a.py", target="b.py", external=False),
        ]
        cycles = project_internal_cycles(graph)
        assert len(cycles) == 0

    def test_detects_cycle(self):
        graph = [
            Edge(source="a.py", target="a.py", external=False),
            Edge(source="b.py", target="b.py", external=False),
            Edge(source="a.py", target="b.py", external=False),
            Edge(source="b.py", target="a.py", external=False),
        ]
        cycles = project_internal_cycles(graph)
        assert len(cycles) == 1

    def test_ignores_external_edges(self):
        graph = [
            Edge(source="a.py", target="a.py", external=False),
            Edge(source="a.py", target="os", external=True),
            Edge(source="os", target="a.py", external=True),
        ]
        cycles = project_internal_cycles(graph)
        assert len(cycles) == 0
