from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass
class MockInitialIncrementalExecutionResult:
    data: dict[str, Any]
    pending: list[Any] = dataclasses.field(default_factory=list)
    has_next: bool = False

    @property
    def formatted(self) -> dict[str, Any]:
        return {"data": self.data, "pending": self.pending, "hasNext": self.has_next}


@dataclasses.dataclass
class MockIncrementalDeferResult:
    data: dict[str, Any]
    id: str

    @property
    def formatted(self) -> dict[str, Any]:
        return {"data": self.data, "id": self.id}


@dataclasses.dataclass
class MockSubsequentIncrementalExecutionResult:
    incremental: list[MockIncrementalDeferResult]
    has_next: bool = False

    @property
    def formatted(self) -> dict[str, Any]:
        return {"hasNext": self.has_next, "incremental": [item.formatted for item in self.incremental]}
