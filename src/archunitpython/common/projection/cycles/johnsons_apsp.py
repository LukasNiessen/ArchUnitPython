"""Johnson's algorithm for finding all simple cycles in a directed graph."""

from __future__ import annotations

from dataclasses import dataclass

from archunitpython.common.projection.cycles.model import NumberEdge
from archunitpython.common.projection.cycles.tarjan_scc import TarjanSCC


@dataclass
class _Frame:
    """A node on the search path, with its next neighbour to visit."""

    node: int
    next: int = 0
    found_cycle: bool = False


class JohnsonsAPSP:
    """Johnson's algorithm for finding all simple (elementary) cycles.

    D. B. Johnson, "Finding all the elementary circuits of a directed graph", 1975.
    """

    def find_simple_cycles(self, edges: list[NumberEdge]) -> list[list[NumberEdge]]:
        """Find all simple cycles in the graph defined by edges.

        Cycles are found per start node, in the order in which nodes first appear
        in the edges; once its cycles are found, a start node is left out of the
        later searches. As in Johnson's paper, each search stays inside the
        strongly connected component of its start node among the remaining nodes,
        and nodes on no remaining cycle are skipped, so a long chain is not
        searched again for every node on it. The search and the unblocking keep
        their own stacks, so long cycles cannot exceed Python's recursion limit.
        """
        adjacency: dict[int, list[int]] = {}
        known: set[tuple[int, int]] = set()
        for edge in edges:
            targets = adjacency.setdefault(edge.from_node, [])
            adjacency.setdefault(edge.to_node, [])
            if (edge.from_node, edge.to_node) not in known:
                known.add((edge.from_node, edge.to_node))
                targets.append(edge.to_node)
        position = {node: rank for rank, node in enumerate(adjacency)}
        distinct_edges = [
            NumberEdge(from_node=source, to_node=target)
            for source, targets in adjacency.items()
            for target in targets
        ]

        cycles: list[list[NumberEdge]] = []
        first = 0
        while True:
            remaining = [
                edge
                for edge in distinct_edges
                if position[edge.from_node] >= first and position[edge.to_node] >= first
            ]
            components = [
                {edge.from_node for edge in component}
                for component in TarjanSCC().find_strongly_connected_components(remaining)
            ]
            if not components:
                return cycles
            members = min(components, key=lambda nodes: min(position[node] for node in nodes))
            start = min(members, key=position.__getitem__)
            _collect_cycles_through(start, adjacency, members, cycles)
            first = position[start] + 1


def _collect_cycles_through(
    start: int,
    adjacency: dict[int, list[int]],
    members: set[int],
    cycles: list[list[NumberEdge]],
) -> None:
    """Johnson's ``CIRCUIT(start)``: every simple cycle through ``start`` within ``members``."""
    blocked = {start}
    # blocked_by[w]: the nodes to unblock once w is unblocked (Johnson's B lists).
    blocked_by: dict[int, set[int]] = {}
    path = [start]
    frames = [_Frame(start)]

    while frames:
        frame = frames[-1]
        neighbours = adjacency[frame.node]
        if frame.next < len(neighbours):
            neighbour = neighbours[frame.next]
            frame.next += 1
            if neighbour not in members:
                continue
            if neighbour == start:
                cycles.append(_to_cycle(path))
                frame.found_cycle = True
            elif neighbour not in blocked:
                blocked.add(neighbour)
                path.append(neighbour)
                frames.append(_Frame(neighbour))
            continue

        # All neighbours of frame.node are explored.
        frames.pop()
        path.pop()
        if frame.found_cycle:
            _unblock(frame.node, blocked, blocked_by)
            if frames:
                frames[-1].found_cycle = True
        else:
            for neighbour in neighbours:
                if neighbour in members:
                    blocked_by.setdefault(neighbour, set()).add(frame.node)


def _unblock(node: int, blocked: set[int], blocked_by: dict[int, set[int]]) -> None:
    """Unblock a node and, in turn, every node that waits for it."""
    pending = [node]
    while pending:
        current = pending.pop()
        if current not in blocked:
            continue
        blocked.discard(current)
        pending.extend(blocked_by.pop(current, ()))


def _to_cycle(path: list[int]) -> list[NumberEdge]:
    """The edges of the cycle that runs along ``path`` and back to its first node."""
    return [
        NumberEdge(from_node=node, to_node=path[(index + 1) % len(path)])
        for index, node in enumerate(path)
    ]
