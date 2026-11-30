"""Seeded random streams and the draw helpers of Simulation_Plan v1 (sections 14 and 15).

Every random value comes from its own stream. A stream is one ``random.Random`` seeded from the first
8 bytes (big-endian) of SHA-256 over the text ``sim-v1|<seed>|<stream>|<slot key or ->|<index>``.
Only ``random()`` is used; integer choices, normal draws and truncated draws are built on it here, so
the results never depend on a Python version's ``choice``, ``shuffle`` or ``gauss``. Selections and
orderings use SHA-256 ordering of ``<stream key text>|<item>`` and draw nothing.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Iterable, Sequence

STREAM_PREFIX = "sim-v1"
GROUP_WIDE = "-"
PHI_INV_ITERATIONS = 80
PHI_INV_BOUND = 10.0


def stream_key_text(seed: int, stream: str, slot_key: str, index: int | str) -> str:
    """The exact key text of one stream. ``slot_key`` is a roster slot such as ``T1-01``, or ``-``.

    ``index`` is a non-negative integer (a level, a position, a retry salt) or a task ID text.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("the seed must be an integer")
    if isinstance(index, bool) or (isinstance(index, int) and index < 0) or not isinstance(index, (int, str)):
        raise ValueError("the index must be a non-negative integer or a task ID")
    if isinstance(index, str) and (not index or "|" in index):
        raise ValueError("a text index is non-empty and holds no '|'")
    if not stream or "|" in stream or not slot_key or "|" in slot_key:
        raise ValueError("stream names and slot keys are non-empty and hold no '|'")
    return f"{STREAM_PREFIX}|{seed}|{stream}|{slot_key}|{index}"


def stream_seed(key_text: str) -> int:
    """The integer that seeds the stream: the first 8 bytes of SHA-256, read big-endian."""
    return int.from_bytes(hashlib.sha256(key_text.encode("utf-8")).digest()[:8], "big")


class Stream:
    """One seeded stream. ``uniform()`` is the only source; ``used`` counts the draws taken."""

    def __init__(self, seed: int, stream: str, slot_key: str, index: int | str) -> None:
        self.key_text = stream_key_text(seed, stream, slot_key, index)
        self._random = random.Random(stream_seed(self.key_text))
        self.used = 0

    def uniform(self) -> float:
        """A variate in [0, 1)."""
        self.used += 1
        return self._random.random()

    def skip_to(self, total: int) -> None:
        """Consume draws until exactly ``total`` have been taken (a fixed budget per record)."""
        if self.used > total:
            raise ValueError(f"the stream used {self.used} draws, more than its budget of {total}")
        while self.used < total:
            self.uniform()


def choice_index(u: float, n: int) -> int:
    """An integer choice among ``n`` values from one uniform: floor(u·n)."""
    if n < 1:
        raise ValueError("a choice needs at least one value")
    return min(int(math.floor(u * n)), n - 1)


def uniform_range(u: float, low: float, high: float) -> float:
    """A continuous value uniform on [low, high) from one uniform."""
    return low + u * (high - low)


def integer_range(u: float, low: float, high: float) -> int | None:
    """Integer range draw of section 24: ceil(low) + floor(u·(floor(high) − ceil(low) + 1)).

    Returns None when the integer range is empty (the caller applies its short-task fallback).
    """
    lo, hi = math.ceil(low), math.floor(high)
    if hi < lo:
        return None
    return lo + int(math.floor(u * (hi - lo + 1)))


def standard_normal(u1: float, u2: float) -> float:
    """Box–Muller: z = sqrt(−2·ln(1 − u1))·cos(2π·u2). ``1 − u1`` is in (0, 1], so the log is defined."""
    return math.sqrt(-2.0 * math.log(1.0 - u1)) * math.cos(2.0 * math.pi * u2)


def phi(x: float) -> float:
    """Standard normal distribution function through ``math.erfc``."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def phi_inverse(p: float) -> float:
    """Φ⁻¹ by bisection on Φ over [−10, 10] with a fixed 80 iterations."""
    low, high = -PHI_INV_BOUND, PHI_INV_BOUND
    for _ in range(PHI_INV_ITERATIONS):
        middle = (low + high) / 2.0
        if phi(middle) < p:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def lower_truncated_normal(u: float, a: float, sigma: float) -> float:
    """ε from Normal(0, σ²) truncated to ε ≥ a (C1): σ·Φ⁻¹(p0 + u·(1 − p0)) with p0 = Φ(a/σ)."""
    p0 = phi(a / sigma)
    return max(a, sigma * phi_inverse(p0 + u * (1.0 - p0)))


def upper_truncated_normal(u: float, b: float, sigma: float) -> float:
    """ε from Normal(0, σ²) truncated to ε ≤ b (H1): σ·Φ⁻¹(u·p1) with p1 = Φ(b/σ)."""
    p1 = phi(b / sigma)
    return min(b, sigma * phi_inverse(u * p1))


def sha256_order(key_text: str, items: Iterable[str]) -> list[str]:
    """Items sorted by SHA-256 of ``<key_text>|<item>`` (design decision D5). Draws nothing."""
    unique = list(dict.fromkeys(items))
    return sorted(unique, key=lambda item: hashlib.sha256(f"{key_text}|{item}".encode("utf-8")).hexdigest())


def sha256_pick(key_text: str, items: Sequence[str], k: int) -> list[str]:
    """The first ``k`` items of the SHA-256 ordering."""
    if k > len(items):
        raise ValueError("cannot pick more items than there are")
    return sha256_order(key_text, items)[:k]
