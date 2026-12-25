"""Shared model-call budget for one migration review."""

from dataclasses import asdict, dataclass, field
import threading
import time

# Parallel planners (topology `parallel`) share one budget across threads.
_LOCK = threading.RLock()


def usage_details(usage: dict) -> tuple[int | None, int | None]:
    """(cached prompt tokens, reasoning tokens) from an OpenAI-style usage object; None when
    the server did not report the field, which is not the same as zero."""
    def pick(group: str, key: str) -> int | None:
        details = usage.get(group)
        value = details.get(key) if isinstance(details, dict) else None
        return int(value) if isinstance(value, (int, float)) else None

    return (pick("prompt_tokens_details", "cached_tokens"),
            pick("completion_tokens_details", "reasoning_tokens"))


class BudgetExceeded(RuntimeError):
    """Raised before an over-budget model result can influence a review."""


@dataclass
class ReviewBudget:
    max_revisions: int = 1
    max_model_calls: int = 10
    max_total_tokens: int = 40_000
    max_wall_seconds: float = 600
    started: float = field(default_factory=time.monotonic, repr=False)
    model_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    # Parts of the totals above, summed over calls whose server reported them.
    cached_prompt_tokens: int = 0
    reasoning_tokens: int = 0
    cached_reported_calls: int = 0
    reasoning_reported_calls: int = 0
    # Calls that returned no usage (timeout, connection or HTTP error). The server may have
    # generated tokens for them, so with any of these the token totals are a lower bound.
    unmetered_calls: int = 0
    unmetered_seconds: float = 0.0
    model_seconds: float = 0.0
    valid_proposals: int = 0
    exhausted_reason: str | None = None

    @classmethod
    def from_dict(cls, raw: dict | None) -> "ReviewBudget":
        raw = raw or {}
        defaults = cls()
        values = {}
        for name in ("max_revisions", "max_model_calls", "max_total_tokens",
                     "max_wall_seconds"):
            value = raw.get(name)
            values[name] = getattr(defaults, name) if value is None else value
        budget = cls(**values)
        if any(not isinstance(getattr(budget, name), int) or getattr(budget, name) < 0
               for name in ("max_revisions", "max_model_calls", "max_total_tokens")):
            raise ValueError("revision, call and token budgets must be non-negative integers")
        if not isinstance(budget.max_wall_seconds, (int, float)) \
                or budget.max_wall_seconds <= 0:
            raise ValueError("max_wall_seconds must be positive")
        return budget

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def _exhaust(self, reason: str) -> None:
        self.exhausted_reason = reason
        raise BudgetExceeded(reason)

    def remaining_wall(self) -> float:
        return max(0.0, self.max_wall_seconds - self.elapsed)

    def check_wall(self) -> None:
        if self.elapsed >= self.max_wall_seconds:
            self._exhaust(f"wall-time budget exhausted ({self.max_wall_seconds}s)")

    def begin_call(self) -> None:
        with _LOCK:
            self.check_wall()
            if self.model_calls >= self.max_model_calls:
                self._exhaust(f"model-call budget exhausted ({self.max_model_calls})")
            self.model_calls += 1

    def finish_call(self, usage: dict | None, seconds: float, valid: bool = False) -> None:
        with _LOCK:
            self._finish_call(usage, seconds, valid)

    def _finish_call(self, usage: dict | None, seconds: float, valid: bool) -> None:
        self.model_seconds += seconds
        if not usage:
            self.unmetered_calls += 1
            self.unmetered_seconds += seconds
        usage = usage or {}
        cached, reasoning = usage_details(usage)
        if cached is not None:
            self.cached_prompt_tokens += cached
            self.cached_reported_calls += 1
        if reasoning is not None:
            self.reasoning_tokens += reasoning
            self.reasoning_reported_calls += 1
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        total = int(usage.get("total_tokens") or prompt + completion)
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.total_tokens += total
        if valid:
            self.valid_proposals += 1
        if self.total_tokens > self.max_total_tokens:
            self._exhaust(
                f"token budget exhausted ({self.total_tokens}/{self.max_total_tokens})"
            )
        self.check_wall()

    def snapshot(self) -> dict:
        data = asdict(self)
        data.pop("started", None)
        data["wall_seconds"] = round(self.elapsed, 3)
        data["model_seconds"] = round(self.model_seconds, 3)
        data["unmetered_seconds"] = round(self.unmetered_seconds, 3)
        data["valid_proposal_rate"] = (
            round(self.valid_proposals / self.model_calls, 3) if self.model_calls else None
        )
        data["remaining"] = {
            "model_calls": max(0, self.max_model_calls - self.model_calls),
            "tokens": max(0, self.max_total_tokens - self.total_tokens),
            "wall_seconds": max(0, round(self.max_wall_seconds - self.elapsed, 3)),
        }
        return data
