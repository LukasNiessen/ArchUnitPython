"""Tarjan's Strongly Connected Components algorithm."""

from __future__ import annotations

from archunitpython.common.projection.cycles.model import NumberEdge


class TarjanSCC:
    """Tarjan's algorithm for finding strongly connected components."""

    def find_strongly_connected_components(self, edges: list[NumberEdge]) -> list[list[NumberEdge]]:
        """Find all strongly connected components in the graph.

        Returns, per component, the edges between its nodes (in input order);
        components without such edges (a single node without a self-loop) are
        left out. Components come in the order Tarjan's algorithm completes them,
        visiting nodes in the order they first appear in the edges. The depth-first
        search keeps its own stack, so long dependency chains cannot exceed
        Python's recursion limit.
        """
        neighbours: dict[int, list[int]] = {}
        known: set[tuple[int, int]] = set()
        for edge in edges:
            targets = neighbours.setdefault(edge.from_node, [])
            neighbours.setdefault(edge.to_node, [])
            if (edge.from_node, edge.to_node) not in known:
                known.add((edge.from_node, edge.to_node))
                targets.append(edge.to_node)

        index: dict[int, int] = {}
        lowlink: dict[int, int] = {}
        component_of: dict[int, int] = {}
        stack: list[int] = []
        on_stack: set[int] = set()
        component_count = 0

        def open_node(node: int) -> None:
            order = len(index)
            index[node] = order
            lowlink[node] = order
            stack.append(node)
            on_stack.add(node)

        for root in neighbours:
            if root in index:
                continue
            open_node(root)
            # Each frame is [node, position of the next neighbour to visit].
            frames: list[list[int]] = [[root, 0]]
            while frames:
                frame = frames[-1]
                node, position = frame
                targets = neighbours[node]
                if position < len(targets):
                    frame[1] = position + 1
                    neighbour = targets[position]
                    if neighbour not in index:
                        open_node(neighbour)
                        frames.append([neighbour, 0])
                    elif neighbour in on_stack:
                        lowlink[node] = min(lowlink[node], index[neighbour])
                    continue

                frames.pop()
                if lowlink[node] == index[node]:
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component_of[member] = component_count
                        if member == node:
                            break
                    component_count += 1
                if frames:
                    parent = frames[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[node])

        components: list[list[NumberEdge]] = [[] for _ in range(component_count)]
        for edge in edges:
            component = component_of[edge.from_node]
            if component == component_of[edge.to_node]:
                components[component].append(edge)
        return [component for component in components if component]
