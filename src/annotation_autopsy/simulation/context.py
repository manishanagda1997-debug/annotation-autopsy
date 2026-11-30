"""Per-worker generation context: the roster slot, its block, its group's parameters and its streams.

Every worker-level stream key holds the slot key (section 15.2). A retry redraws one dimension by
appending ``#r<k>`` to the names of that dimension's streams (section 16.1); the structure streams
(``roster_order``, ``task_choice``, ``task_order``) are never redrawn.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from annotation_autopsy.simulation.plan import Common, ParameterBlock
from annotation_autopsy.simulation.rng import Stream, stream_key_text

DIMENSIONS: tuple[str, ...] = ("timing", "label", "writing", "activity")
STRUCTURE_STREAMS: frozenset[str] = frozenset({"roster_order", "task_choice", "task_order"})


class GenerationError(RuntimeError):
    """A worker cannot be generated under the plan (for example the retry cap or the L2 salt cap)."""


@dataclass
class WorkerContext:
    seed: int
    group: str
    slot_key: str
    block: str
    common: Common
    params: ParameterBlock
    salts: dict[str, int] = field(default_factory=lambda: {d: 0 for d in DIMENSIONS})

    @property
    def signals(self) -> tuple[str, ...]:
        return self.common.signals[self.block]

    def stream_name(self, name: str, dimension: str | None) -> str:
        if dimension is None:
            if name not in STRUCTURE_STREAMS:
                raise ValueError(f"{name} is not a structure stream and needs a dimension")
            return name
        if dimension not in DIMENSIONS:
            raise ValueError(f"unknown dimension {dimension!r}")
        salt = self.salts[dimension]
        return f"{name}#r{salt}" if salt else name

    def stream(self, name: str, index: int | str, dimension: str | None) -> Stream:
        return Stream(self.seed, self.stream_name(name, dimension), self.slot_key, index)

    def key_text(self, name: str, index: int | str, dimension: str | None) -> str:
        return stream_key_text(self.seed, self.stream_name(name, dimension), self.slot_key, index)

    def param(self, dimension: str, name: str) -> Stream:
        """The once-per-worker stream ``param:<name>`` (or ``act_param:<name>`` for activity), index 0."""
        prefix = "act_param" if dimension == "activity" else "param"
        return self.stream(f"{prefix}:{name}", 0, dimension)
