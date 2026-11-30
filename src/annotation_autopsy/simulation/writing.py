"""Writing dimension: reasons from slot frames and word banks (Simulation_Plan v1 sections 5, 8, 9 and 10).

No text comes from a real dataset and no AI call is made.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from annotation_autopsy.simulation.context import WorkerContext
from annotation_autopsy.simulation.patterns import SLOTS
from annotation_autopsy.simulation.rng import Stream, choice_index, sha256_order

WRITING_KINDS: tuple[str, ...] = ("W1", "W2", "C4", "C5", "H5", "H6")
DIM = "writing"


def writing_kind(ctx: WorkerContext) -> str:
    if ctx.block in WRITING_KINDS:
        return ctx.block
    if ctx.block == "H12":
        return "H6"
    for signal in ctx.signals:
        if signal.startswith("W"):
            return signal
    return "B0"


@dataclass(frozen=True)
class Reason:
    frame: str
    slots: tuple[tuple[str, str], ...]
    label_word: str

    def render(self, frames: dict[str, str]) -> str:
        return frames[self.frame].format(label_word=self.label_word, **dict(self.slots))


def shown_slots(frame_text: str) -> tuple[str, ...]:
    return tuple(slot for slot in SLOTS if "{" + slot + "}" in frame_text)


def label_word(ctx: WorkerContext, label: str) -> str:
    return ctx.common.label_words[ctx.common.labels.index(label)]


def _pick(ctx: WorkerContext, draws: Stream, word: str, nouns: Sequence[str], frame: str | None = None) -> Reason:
    """Five draws: frame, noun_a, noun_b (among the other nouns), adjective, one reserved."""
    common = ctx.common
    names = sorted(common.frames)
    u_frame, u_a, u_b, u_adj, _reserved = (draws.uniform() for _ in range(5))
    chosen = frame or names[choice_index(u_frame, len(names))]
    noun_a = nouns[choice_index(u_a, len(nouns))]
    others = [n for n in nouns if n != noun_a]
    values = {"noun_a": noun_a, "noun_b": others[choice_index(u_b, len(others))],
              "adj": common.adjectives[choice_index(u_adj, len(common.adjectives))]}
    shown = shown_slots(common.frames[chosen])
    return Reason(chosen, tuple((s, values[s]) for s in shown), word)


def _fixed_word(ctx: WorkerContext) -> str:
    words = ctx.common.label_words
    return words[choice_index(ctx.param(DIM, "label_word").uniform(), len(words))]


def _template_edit(ctx: WorkerContext, base: Reason, position: int, banks: dict[str, Sequence[str]]) -> Reason:
    """W2 and H5: change exactly one shown slot; positions 1 and 2 force the first and the second slot."""
    draws = ctx.stream("reason_edit", position, DIM)
    u_slot, u_word = draws.uniform(), draws.uniform()
    values = dict(base.slots)
    shown = [s for s, _ in base.slots]
    slot = shown[0] if position == 1 else shown[1] if position == 2 else shown[choice_index(u_slot, 2)]
    other = shown[1] if slot == shown[0] else shown[0]
    excluded = {values[slot]} | ({values[other]} if slot.startswith("noun") and other.startswith("noun") else set())
    allowed = [w for w in banks[slot] if w not in excluded]
    values[slot] = allowed[choice_index(u_word, len(allowed))]
    return Reason(base.frame, tuple((s, values[s]) for s in shown), base.label_word)


def _banks(ctx: WorkerContext, nouns: Sequence[str]) -> dict[str, Sequence[str]]:
    return {"noun_a": nouns, "noun_b": nouns, "adj": ctx.common.adjectives}


def _c4_pool(ctx: WorkerContext) -> list[Reason]:
    common = ctx.common
    size = ctx.params.c4.pool_size
    frames = sha256_order(ctx.key_text("param:pool_frames", 0, DIM), sorted(common.frames))[:size]
    draws = ctx.param(DIM, "phrase_pool")
    return [_pick(ctx, draws, "", common.nouns, frame) for frame in frames]


def generate_reasons(ctx: WorkerContext, labels: Sequence[str]) -> tuple[list[str], dict[str, object]]:
    """One reason per task, in presentation order (position 1 first), and the drawn parameters."""
    common, kind = ctx.common, writing_kind(ctx)
    frames = dict(common.frames)
    if kind in ("W1", "H6"):
        base = _pick(ctx, ctx.param(DIM, "base_reason"), "", common.nouns)
        reason = Reason(base.frame, base.slots, _fixed_word(ctx)).render(frames)
        return [reason] * len(labels), {"reason": reason}
    if kind in ("W2", "H5"):
        nouns: Sequence[str] = common.nouns
        frame = None
        if kind == "H5":
            frame = ctx.params.h5.frame
            nouns = sha256_order(ctx.key_text("param:noun_set", 0, DIM), common.nouns)[: ctx.params.h5.noun_set_size]
        base = _pick(ctx, ctx.param(DIM, "base_template"), _fixed_word(ctx), nouns, frame)
        reasons = [_template_edit(ctx, base, i + 1, _banks(ctx, nouns)).render(frames) for i in range(len(labels))]
        return reasons, {"frame": base.frame, "base": dict(base.slots), "label_word": base.label_word}
    out: list[str] = []
    pool = _c4_pool(ctx) if kind == "C4" else []
    nouns = common.nouns[: ctx.params.c5.noun_count] if kind == "C5" else common.nouns
    frame = ctx.params.c5.frame if kind == "C5" else None
    for position, label in enumerate(labels, start=1):
        word = label_word(ctx, label)
        if kind == "C4":
            reuse = ctx.stream("phrase_reuse", position, DIM)
            u_reuse, u_index = reuse.uniform(), reuse.uniform()
            if u_reuse < ctx.params.c4.reuse_probability:
                item = pool[choice_index(u_index, len(pool))]
                out.append(Reason(item.frame, item.slots, word).render(frames))
                continue
        out.append(_pick(ctx, ctx.stream("reason_pick", position, DIM), word, nouns, frame).render(frames))
    return out, {}
