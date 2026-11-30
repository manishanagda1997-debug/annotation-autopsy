"""Timing dimension: durations and submission gaps (Simulation_Plan v1 sections 5, 6, 9, 10 and 14)."""

from __future__ import annotations

import math
from collections.abc import Sequence

from annotation_autopsy.simulation.context import WorkerContext
from annotation_autopsy.simulation.rng import (
    choice_index,
    integer_range,
    lower_truncated_normal,
    standard_normal,
    uniform_range,
    upper_truncated_normal,
)

# The timing columns of simulated records (design C11). One row carries one timing meaning (D15). The detectors
# read the records with these names, so they live in this timing module and not in generate.py, which the
# detectors may not import.
TIMING_COLUMNS: tuple[str, str, str] = ("timing_value", "timing_unit", "timing_meaning")
DURATION_MEANING = "simulated_duration_ms"
GAP_MEANING = "simulated_submission_gap_ms"
TIMING_KINDS: tuple[str, ...] = ("T1", "T2", "T3", "T4", "T5", "C1", "C3", "H1", "H2", "H7", "H8", "H9")
DIM = "timing"


def timing_kind(ctx: WorkerContext) -> str:
    """The timing generator of the worker's block: its own, a combination's timing signal, C1 for C8, or B0."""
    if ctx.block in TIMING_KINDS:
        return ctx.block
    if ctx.block == "C8":
        return "C1"
    for signal in ctx.signals:
        if signal.startswith("T"):
            return signal
    return "B0"


def _lognormal(median: float, sigma: float, u1: float, u2: float) -> float:
    return median * math.exp(sigma * standard_normal(u1, u2))


def _speed(ctx: WorkerContext, low_high: tuple[float, float]) -> float:
    return uniform_range(ctx.param(DIM, "speed").uniform(), low_high[0], low_high[1])


def _constant(ctx: WorkerContext, low_high: tuple[int, int]) -> int:
    value = integer_range(ctx.param(DIM, "constant").uniform(), low_high[0], low_high[1])
    assert value is not None
    return value


def _from_list(ctx: WorkerContext, name: str, values: Sequence[int]) -> int:
    return values[choice_index(ctx.param(DIM, name).uniform(), len(values))]


class DurationModel:
    """Durations of one worker; draws its once-per-worker parameters when built."""

    def __init__(self, ctx: WorkerContext) -> None:
        self.ctx = ctx
        self.kind = timing_kind(ctx)
        p = ctx.params
        self.speed = {
            "B0": lambda: _speed(ctx, p.timing_b0.speed), "T5": lambda: _speed(ctx, p.timing_b0.speed),
            "H7": lambda: _speed(ctx, p.timing_b0.speed), "C1": lambda: _speed(ctx, p.c1.speed),
            "C3": lambda: _speed(ctx, p.c3.speed),
        }.get(self.kind, lambda: 1.0)()
        self.constant = {
            "T1": lambda: _constant(ctx, p.t1.constant_ms), "T2": lambda: _constant(ctx, p.t2.constant_ms),
            "H2": lambda: _constant(ctx, p.h2.constant_ms), "H8": lambda: _from_list(ctx, "limit", p.h8.limits_ms),
            "H9": lambda: _from_list(ctx, "time_box", p.h9.boxes_ms),
        }.get(self.kind, lambda: 0)()

    def duration(self, task_id: str, level: int) -> int:
        """One rounded duration in ms. Each task has its own ``timing_noise`` stream (index = task ID)."""
        u = self.ctx.stream("timing_noise", task_id, DIM)
        m = self.ctx.common.reference_duration_ms[level - 1]
        p, kind = self.ctx.params, self.kind
        if kind in ("B0", "T5", "H7", "C3"):
            sigma = p.c3.sigma if kind == "C3" else p.timing_b0.sigma
            return round(m * self.speed * math.exp(sigma * standard_normal(u.uniform(), u.uniform())))
        if kind == "T1" or kind == "H8":
            return self.constant
        if kind in ("T2", "H2"):
            a = p.t2.variation if kind == "T2" else p.h2.variation
            return round(self.constant * (1.0 + uniform_range(u.uniform(), -a, a)))
        if kind == "T3":
            return max(p.t3.minimum_ms, round(uniform_range(u.uniform(), *p.t3.factor) * m))
        if kind == "T4":
            return round(_lognormal(p.t4.median_ms, p.t4.sigma, u.uniform(), u.uniform()))
        if kind == "H9":
            return round(_lognormal(self.constant, p.h9.sigma, u.uniform(), u.uniform()))
        if kind == "C1":
            floor = math.log(p.c1.floor_factor / self.speed)
            return round(m * self.speed * math.exp(lower_truncated_normal(u.uniform(), floor, p.c1.sigma)))
        if kind == "H1":
            r = p.h1.median_factor
            return round(r * m * math.exp(upper_truncated_normal(u.uniform(), math.log(p.h1.cap_factor / r), p.h1.sigma)))
        raise ValueError(f"no duration generator for {kind}")


class GapModel:
    """Submission gaps from the second task on: the baseline pause-and-break model, or batches (T5, H7)."""

    def __init__(self, ctx: WorkerContext, kind: str) -> None:
        self.ctx = ctx
        self.batched = kind in ("T5", "H7")
        p = ctx.params
        if kind == "T5":
            self.batch_size = p.t5.batch_sizes[choice_index(ctx.param(DIM, "batch_size").uniform(), len(p.t5.batch_sizes))]
            self.within, self.between = p.t5.within_gap_ms, p.t5.between_gap_ms
        elif kind == "H7":
            self.batch_size, self.within, self.between = p.h7.batch_size, p.h7.within_gap_ms, p.h7.between_gap_ms

    def gap(self, position: int, duration: int) -> int:
        if self.batched:
            draws = self.ctx.stream("batch_gap", position, DIM)
            within, between = draws.uniform(), draws.uniform()
            first_of_batch = (position - 1) % self.batch_size == 0
            return round(uniform_range(between, *self.between) if first_of_batch else uniform_range(within, *self.within))
        b0 = self.ctx.params.timing_b0
        draws = self.ctx.stream("pause", position, DIM)
        pause = min(b0.pause_cap_ms, _lognormal(b0.pause_median_ms, b0.pause_sigma, draws.uniform(), draws.uniform()))
        indicator, u1, u2 = draws.uniform(), draws.uniform(), draws.uniform()
        extra = min(b0.break_cap_ms, _lognormal(b0.break_median_ms, b0.break_sigma, u1, u2)) if indicator < b0.break_probability else 0.0
        return round(duration + pause + extra)
