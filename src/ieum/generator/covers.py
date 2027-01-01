from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Iterable, Optional


@dataclass(frozen=True)
class CoverCandidate:
    candidate_id: str
    covers: frozenset[str]
    is_real: bool = True
    sort_key: tuple[str, ...] = ()

    @property
    def order_key(self) -> tuple[object, ...]:
        return (
            0 if self.is_real else 1,
            -len(self.covers),
            self.sort_key,
            self.candidate_id,
        )


def _solution_key(
    candidate_ids: Iterable[str],
    rankings: dict[str, tuple[object, ...]],
) -> tuple[tuple[object, ...], ...]:
    return tuple(
        sorted(rankings[candidate_id] for candidate_id in candidate_ids)
    )


def _is_better_solution(
    candidate_ids: list[str],
    best: Optional[list[str]],
    rankings: dict[str, tuple[object, ...]],
) -> bool:
    if best is None:
        return True
    if len(candidate_ids) != len(best):
        return len(candidate_ids) < len(best)
    return _solution_key(candidate_ids, rankings) < _solution_key(
        best, rankings
    )


def _greedy_cover(
    target_ids: frozenset[str],
    candidates: dict[str, CoverCandidate],
) -> Optional[list[str]]:
    uncovered = set(target_ids)
    selected: list[str] = []
    while uncovered:
        best_id: Optional[str] = None
        best_key: Optional[tuple[object, ...]] = None
        for candidate_id, candidate in candidates.items():
            newly_covered = candidate.covers & uncovered
            if not newly_covered:
                continue
            key = (
                -len(newly_covered),
                candidate.order_key,
            )
            if best_key is None or key < best_key:
                best_id = candidate_id
                best_key = key
        if best_id is None:
            return None
        selected.append(best_id)
        uncovered -= candidates[best_id].covers
    return selected


def minimum_cover(
    candidates: Iterable[CoverCandidate],
    target_ids: Iterable[str],
) -> Optional[list[str]]:
    targets = frozenset(target_ids)
    if not targets:
        return []

    active: dict[str, CoverCandidate] = {}
    rankings: dict[str, tuple[object, ...]] = {}
    for candidate in candidates:
        effective = candidate.covers & targets
        if not effective:
            continue
        normalized = CoverCandidate(
            candidate_id=candidate.candidate_id,
            covers=effective,
            is_real=candidate.is_real,
            sort_key=candidate.sort_key,
        )
        active[candidate.candidate_id] = normalized
        rankings[candidate.candidate_id] = normalized.order_key

    selected_for_forced: list[str] = []
    remaining = set(targets)

    while True:
        active = {
            candidate_id: candidate
            for candidate_id, candidate in active.items()
            if candidate.covers & remaining
        }
        if not remaining:
            return selected_for_forced
        if not active:
            return None

        # Deduplicate identical effective cover sets.
        deduplicated: dict[frozenset[str], CoverCandidate] = {}
        for candidate in active.values():
            effective = candidate.covers & remaining
            normalized = CoverCandidate(
                candidate_id=candidate.candidate_id,
                covers=frozenset(effective),
                is_real=candidate.is_real,
                sort_key=candidate.sort_key,
            )
            current = deduplicated.get(normalized.covers)
            if current is None or normalized.order_key < current.order_key:
                deduplicated[normalized.covers] = normalized
        active = {
            candidate.candidate_id: candidate
            for candidate in deduplicated.values()
        }

        # Remove strictly dominated candidates.
        ordered_candidates = sorted(
            active.values(),
            key=lambda candidate: candidate.order_key,
        )
        dominated: set[str] = set()
        for candidate in ordered_candidates:
            for other in ordered_candidates:
                if candidate.candidate_id == other.candidate_id:
                    continue
                if candidate.covers < other.covers:
                    dominated.add(candidate.candidate_id)
                    break
        for candidate_id in dominated:
            active.pop(candidate_id, None)

        # Select forced candidates.
        covering_by_target: dict[str, list[str]] = {
            target: [] for target in remaining
        }
        for candidate_id, candidate in active.items():
            for target in candidate.covers & remaining:
                covering_by_target[target].append(candidate_id)

        forced_id: Optional[str] = None
        for target in sorted(remaining):
            covering = covering_by_target[target]
            if not covering:
                return None
            if len(covering) == 1:
                forced_id = covering[0]
                break

        if forced_id is None:
            break

        forced = active[forced_id]
        selected_for_forced.append(forced_id)
        remaining -= forced.covers
        active.pop(forced_id, None)

    remaining_frozen = frozenset(remaining)
    active = {
        candidate_id: CoverCandidate(
            candidate_id=candidate.candidate_id,
            covers=frozenset(candidate.covers & remaining_frozen),
            is_real=candidate.is_real,
            sort_key=candidate.sort_key,
        )
        for candidate_id, candidate in active.items()
        if candidate.covers & remaining_frozen
    }
    if not active:
        return None

    greedy = _greedy_cover(remaining_frozen, active)
    if greedy is None:
        return None
    best = selected_for_forced + greedy

    ordered_ids = sorted(
        active,
        key=lambda candidate_id: active[candidate_id].order_key,
    )
    max_coverage = max(len(candidate.covers) for candidate in active.values())
    covering_by_target = {
        target: [
            candidate_id
            for candidate_id in ordered_ids
            if target in active[candidate_id].covers
        ]
        for target in remaining_frozen
    }

    def search(uncovered: frozenset[str], chosen: list[str]) -> None:
        nonlocal best
        if not uncovered:
            candidate_solution = selected_for_forced + chosen
            if _is_better_solution(candidate_solution, best, rankings):
                best = candidate_solution
            return

        if len(selected_for_forced) + len(chosen) > len(best):
            return

        lower_bound = ceil(len(uncovered) / max_coverage)
        if len(selected_for_forced) + len(chosen) + lower_bound > len(best):
            return

        target = min(
            uncovered,
            key=lambda item: (len(covering_by_target[item]), item),
        )
        for candidate_id in covering_by_target[target]:
            candidate = active[candidate_id]
            new_uncovered = uncovered - candidate.covers
            chosen.append(candidate_id)
            search(new_uncovered, chosen)
            chosen.pop()

    search(remaining_frozen, [])
    return sorted(
        best,
        key=lambda candidate_id: rankings[candidate_id],
    )
