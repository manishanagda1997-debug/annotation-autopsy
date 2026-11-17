"""Result type shared by every data check.

``expected`` and ``observed`` hold summary values only (counts, ranges, pass
values). Lists of row ids, rater IDs or values belong in ``details``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, TypeAlias

import pandas as pd

JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
Status = Literal["pass", "fail"]


@dataclass(frozen=True)
class CheckResult:
    name: str
    requirements: tuple[str, ...]
    status: Status
    expected: JsonValue
    observed: JsonValue
    details: JsonValue

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "name": self.name,
            "requirements": list(self.requirements),
            "status": self.status,
            "expected": self.expected,
            "observed": self.observed,
            "details": self.details,
        }

    @staticmethod
    def from_json(data: dict[str, JsonValue]) -> "CheckResult":
        status = data["status"]
        if status not in ("pass", "fail"):
            raise ValueError(f"unknown check status {status!r}")
        return CheckResult(
            name=str(data["name"]),
            requirements=tuple(str(r) for r in data["requirements"]),  # type: ignore[union-attr]
            status=status,
            expected=data["expected"],
            observed=data["observed"],
            details=data["details"],
        )


def status_of(passed: bool) -> Status:
    return "pass" if passed else "fail"


def missing_columns(df: pd.DataFrame, required: Sequence[str]) -> list[str]:
    return [c for c in required if c not in df.columns]


def fail_missing_columns(name: str, reqs: tuple[str, ...], missing: Sequence[str]) -> CheckResult:
    return CheckResult(
        name=name,
        requirements=reqs,
        status="fail",
        expected="required columns present",
        observed=f"{len(missing)} required columns missing",
        details={"missing_columns": list(missing)},
    )