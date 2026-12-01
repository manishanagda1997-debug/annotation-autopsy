"""Pool_Checker: are there enough candidates for every planned case? (Req 9; design "Pool checker").

A family is flagged "redesign or drop" when it has fewer than three candidates per planned case. A conversation
that is a candidate for several families counts once for each, and the number of such shared conversations is
reported. Feasibility asks whether every family can get its planned cases from distinct conversations; it is a
matching of planned case slots to conversations, by augmenting paths in a fixed order. Only counts and family ids
are reported.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

CANDIDATES_PER_CASE = 3


@dataclass(frozen=True)
class PoolRow:
    family_id: str
    candidates: int
    planned: int

    @property
    def flagged(self) -> bool:
        return self.candidates < CANDIDATES_PER_CASE * self.planned


@dataclass(frozen=True)
class PoolResult:
    rows: tuple[PoolRow, ...]
    shared: int
    assignable: bool

    @property
    def passed(self) -> bool:
        return self.assignable and not any(r.flagged for r in self.rows)


def assignable(lists: Mapping[str, Sequence[str]], planned: Mapping[str, int]) -> bool:
    """True when every family can take its planned number of distinct conversations, no conversation used twice."""
    slots = [(family, k) for family in sorted(planned) for k in range(planned[family])]
    owner: dict[str, int] = {}

    def augment(slot: int, seen: set[str]) -> bool:
        for conversation in lists.get(slots[slot][0], ()):
            if conversation in seen:
                continue
            seen.add(conversation)
            if conversation not in owner or augment(owner[conversation], seen):
                owner[conversation] = slot
                return True
        return False

    return all(augment(i, set()) for i in range(len(slots)))


def pool_check(candidate_file: Mapping[str, object], planned: Mapping[str, int]) -> PoolResult:
    lists = {str(e["family_id"]): [str(c["conversation_id"]) for c in e["candidates"]]  # type: ignore[index, union-attr]
             for e in candidate_file.get("families", [])}  # type: ignore[union-attr]
    rows = tuple(PoolRow(family, len(lists.get(family, [])), planned[family]) for family in planned)
    counts = Counter(c for family in planned for c in set(lists.get(family, [])))
    shared = sum(1 for n in counts.values() if n > 1)
    return PoolResult(rows, shared, assignable({f: lists.get(f, []) for f in planned}, planned))
