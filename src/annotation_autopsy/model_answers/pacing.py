"""Token-aware request pacing for providers with published per-minute limits (Requirement 10, criterion 14).

The pacer keeps the requests of the last 60 seconds with their token counts. Before a request it waits until one
more request, with its estimated tokens, stays within the requests-per-minute and tokens-per-minute limits of the
plan. A sent request is first counted at its estimate. Once the provider reports usage, the estimate is replaced by
the reported input and output tokens. A request with no reported usage keeps its estimate.

The pacer is pure apart from the injected clock and sleep. It reads no header and sends nothing.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from annotation_autopsy.model_answers.config import Pacing

WINDOW_S: float = 60.0
# A request leaves the window this close to 60 seconds after it was sent, so float rounding of the clock never
# keeps a request in the window after its wait has passed.
EPSILON_S: float = 1e-6


@dataclass
class _Sent:
    at: float
    tokens: int


@dataclass
class Pacer:
    """Per-minute pacing for one provider. ``wait_before`` is called before a request, ``reconcile`` after it."""

    limits: Pacing
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    _sent: deque[_Sent] = field(default_factory=deque)
    waited_s: float = 0.0

    def _drop_old(self, now: float) -> None:
        while self._sent and now - self._sent[0].at >= WINDOW_S - EPSILON_S:
            self._sent.popleft()

    def _wait_needed(self, now: float, tokens: int) -> float:
        self._drop_old(now)
        waits: list[float] = []
        if len(self._sent) + 1 > self.limits.requests_per_minute:
            waits.append(self._sent[len(self._sent) - self.limits.requests_per_minute].at + WINDOW_S - now)
        budget = self.limits.tokens_per_minute - min(tokens, self.limits.tokens_per_minute)
        used = 0
        for sent in reversed(self._sent):
            used += sent.tokens
            if used > budget:
                waits.append(sent.at + WINDOW_S - now)
                break
        return max([0.0, *waits])

    def wait_before(self, estimated_tokens: int) -> float:
        """Sleep until the next request fits, record it at its estimate and return the seconds waited.

        The wait is the longest one any limit needs, so every limit holds once it has passed. The request is recorded
        at the later of the clock and the end of the wait, so a sleep that returns early never lets a request in early.
        """
        now = self.clock()
        wait = self._wait_needed(now, estimated_tokens)
        if wait > EPSILON_S:
            self.sleep(wait)
            now = max(self.clock(), now + wait)
        else:
            wait = 0.0
        self._drop_old(now + EPSILON_S)
        self._sent.append(_Sent(now, max(estimated_tokens, 0)))
        self.waited_s += wait
        return wait

    def reconcile(self, input_tokens: int | None, output_tokens: int | None) -> None:
        """Replace the estimate of the last request with the usage the provider reported, when it reported both."""
        if not self._sent or input_tokens is None or output_tokens is None:
            return
        self._sent[-1].tokens = input_tokens + output_tokens
