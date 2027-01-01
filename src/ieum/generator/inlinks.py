from __future__ import annotations

from collections import deque
from typing import Iterable


def reachable_nodes(
    adjacency: dict[str, set[str]],
    start: str,
) -> set[str]:
    visited = {start}
    queue: deque[str] = deque([start])
    while queue:
        node = queue.popleft()
        for neighbor in adjacency.get(node, ()):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)
    return visited


def _reachable(
    adjacency: dict[str, set[str]],
    start: str,
    target: str,
) -> bool:
    if start == target:
        return True
    return target in reachable_nodes(adjacency, start)


def compress_inlink_graph(
    nodes: Iterable[str],
    edges: Iterable[tuple[str, str]],
) -> dict[str, set[str]]:
    node_ids = set(nodes)
    adjacency: dict[str, set[str]] = {
        node_id: set() for node_id in node_ids
    }
    for target_id, source_id in edges:
        if (
            target_id == source_id
            or target_id not in node_ids
            or source_id not in node_ids
        ):
            continue
        adjacency[target_id].add(source_id)

    for target_id, source_id in sorted(
        (
            (target_id, source_id)
            for target_id, sources in adjacency.items()
            for source_id in sources
        )
    ):
        if source_id not in adjacency[target_id]:
            continue
        adjacency[target_id].remove(source_id)
        if not _reachable(adjacency, target_id, source_id):
            adjacency[target_id].add(source_id)

    return adjacency
