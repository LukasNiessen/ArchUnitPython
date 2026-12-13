"""The shortest cycle through each node of a directed graph."""

from __future__ import annotations

from collections import deque

from archunitpython.common.projection.cycles.model import NumberEdge
from archunitpython.common.projection.cycles.tarjan_scc import TarjanSCC


def calculate_shortest_cycles(edges: list[NumberEdge]) -> list[list[NumberEdge]]:
    """For every node that lies on a cycle, the shortest cycle through it.

    Each cycle is found with a breadth-first search inside the node's strongly
    connected component; self-loops are ignored. A cycle that several nodes share
    is listed once. Shorter cycles come first; each cycle starts at its node that
    appears first in the edges.

    The number of simple cycles can grow exponentially (a package ``__init__.py``
    that imports modules which import the package back easily produces hundreds),
    so listing all of them can take very long and buries the few imports that
    cause them. These cycles stay few (at most one per node) and still pass
    through every node that is on a cycle.
    """
    rank: dict[int, int] = {}
    for edge in edges:
        rank.setdefault(edge.from_node, len(rank))
        rank.setdefault(edge.to_node, len(rank))

    cycles: list[list[int]] = []
    listed: set[tuple[int, ...]] = set()
    for component in TarjanSCC().find_strongly_connected_components(edges):
        adjacency: dict[int, list[int]] = {}
        known: set[tuple[int, int]] = set()
        for edge in component:
            if edge.from_node == edge.to_node or (edge.from_node, edge.to_node) in known:
                continue
            known.add((edge.from_node, edge.to_node))
            adjacency.setdefault(edge.from_node, []).append(edge.to_node)

        if adjacency and sum(map(len, adjacency.values())) == len(adjacency):
            # One edge per node: the component is a single cycle, which is the
            # shortest cycle through each of its nodes. Searching from every node
            # would walk the whole cycle once per node.
            found = [_follow_cycle(min(adjacency, key=rank.__getitem__), adjacency)]
        else:
            found = [
                cycle
                for node in sorted(adjacency, key=rank.__getitem__)
                if (cycle := _shortest_cycle_through(node, adjacency)) is not None
            ]

        for cycle in found:
            first = min(range(len(cycle)), key=lambda index: rank[cycle[index]])
            rotated = cycle[first:] + cycle[:first]
            if tuple(rotated) not in listed:
                listed.add(tuple(rotated))
                cycles.append(rotated)

    cycles.sort(key=lambda cycle: (len(cycle), [rank[node] for node in cycle]))
    return [
        [
            NumberEdge(from_node=node, to_node=cycle[(index + 1) % len(cycle)])
            for index, node in enumerate(cycle)
        ]
        for cycle in cycles
    ]


def _shortest_cycle_through(start: int, adjacency: dict[int, list[int]]) -> list[int] | None:
    """The nodes of the shortest cycle through ``start``, beginning with ``start``."""
    previous: dict[int, int] = {}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for following in adjacency.get(node, ()):
            if following == start:
                path = [node]
                while path[-1] != start:
                    path.append(previous[path[-1]])
                path.reverse()
                return path
            if following not in previous:
                previous[following] = node
                queue.append(following)
    return None


def _follow_cycle(start: int, adjacency: dict[int, list[int]]) -> list[int]:
    """The nodes of the only cycle through ``start``, where every node has one successor."""
    cycle = [start]
    following = adjacency[start][0]
    while following != start:
        cycle.append(following)
        following = adjacency[following][0]
    return cycle
