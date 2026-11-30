"""Label dimension (Simulation_Plan v1 sections 4, 5, 7, 9 and 10)."""

from __future__ import annotations

from collections.abc import Sequence

from annotation_autopsy.simulation.context import GenerationError, WorkerContext
from annotation_autopsy.simulation.patterns import has_cycle
from annotation_autopsy.simulation.rng import choice_index, sha256_order

LABEL_KINDS: tuple[str, ...] = ("L1", "L2", "L3", "C6", "H3", "H4")
DIM = "label"


def label_kind(ctx: WorkerContext) -> str:
    if ctx.block in LABEL_KINDS:
        return ctx.block
    for signal in ctx.signals:
        if signal.startswith("L"):
            return signal
    return "B0"


def reference(ctx: WorkerContext, family: int) -> str:
    labels = ctx.common.labels
    return labels[(family - 1) % len(labels)]


def _noisy(ctx: WorkerContext, task_id: str, family: int, deviation: float) -> str:
    draws = ctx.stream("label_noise", task_id, DIM)
    indicator, replacement = draws.uniform(), draws.uniform()
    ref = reference(ctx, family)
    if indicator >= deviation:
        return ref
    others = [label for label in ctx.common.labels if label != ref]
    return others[choice_index(replacement, len(others))]


def _l2(ctx: WorkerContext, families: Sequence[int]) -> tuple[list[str], int]:
    """Balanced labels in a salted SHA-256 order, until agreement ≤ 0.40 and no short cycle."""
    labels, n = ctx.common.labels, len(families)
    if n % len(labels):
        raise GenerationError("L2 needs a task count that the four labels divide")
    items = [f"{label}#{j:02d}" for label in labels for j in range(n // len(labels))]
    definitions = ctx.common.definitions
    for salt in range(ctx.params.l2.max_salts):
        order = [item.split("#")[0] for item in sha256_order(ctx.key_text("label_shuffle", salt, DIM), items)]
        agree = sum(1 for label, family in zip(order, families) if label == reference(ctx, family)) / n
        if agree <= definitions.l2_max_agreement and not has_cycle(order, definitions.cycle_lengths):
            return order, salt
    raise GenerationError(f"{ctx.slot_key}: no L2 order within {ctx.params.l2.max_salts} salts")


def generate_labels(ctx: WorkerContext, tasks: Sequence[tuple[str, int, int]]) -> tuple[list[str], dict[str, object]]:
    """Labels for ``tasks`` given as (task ID, family, level) in presentation order, and the drawn parameters."""
    kind = label_kind(ctx)
    common = ctx.common
    if kind == "L1":
        label = common.labels[choice_index(ctx.param(DIM, "label").uniform(), len(common.labels))]
        return [label] * len(tasks), {"label": label}
    if kind == "L2":
        labels, salt = _l2(ctx, [family for _, family, _ in tasks])
        return labels, {"l2_salt": salt}
    if kind == "L3":
        lengths = ctx.params.l3.cycle_lengths
        k = lengths[choice_index(ctx.param(DIM, "cycle_length").uniform(), len(lengths))]
        cycle = sha256_order(ctx.key_text("param:cycle_labels", 0, DIM), common.labels)[:k]
        return [cycle[i % k] for i in range(len(tasks))], {"cycle": cycle}
    if kind in ("H3", "H4"):
        return [reference(ctx, family) for _, family, _ in tasks], {}
    if kind == "C6":
        deviation = 1.0 - ctx.params.c6.agreement
        return [_noisy(ctx, task_id, family, deviation) for task_id, family, _ in tasks], {}
    q = ctx.params.label_deviation
    return [_noisy(ctx, task_id, family, q[level - 1]) for task_id, family, level in tasks], {}
