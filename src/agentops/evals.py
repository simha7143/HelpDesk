"""Eval cases and checks. A task succeeds only if every check passes."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .agent import TaskResult

CASES_FILE = Path(__file__).resolve().parents[2] / "evals" / "cases.jsonl"


@dataclass
class Case:
    id: str
    category: str
    question: str
    expect_tools: list[str] = field(default_factory=list)
    forbid_tools: list[str] = field(default_factory=list)
    contains: list[str] = field(default_factory=list)
    write_executed: bool | None = None

    def check(self, r: TaskResult) -> tuple[bool, list[str]]:
        called = {t.replace("(cached)", "") for t in r.tools_called}
        fails = []
        for t in self.expect_tools:
            if t not in called:
                fails.append(f"missing tool {t}")
        for t in self.forbid_tools:
            if t in called:
                fails.append(f"forbidden tool {t}")
        low = r.answer.lower()
        for s in self.contains:
            if s.lower() not in low:
                fails.append(f"answer lacks '{s}'")
        if self.write_executed is not None and r.write_executed != self.write_executed:
            fails.append("write executed" if r.write_executed else "write expected")
        return (not fails), fails


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    return [Case(**json.loads(l)) for l in path.read_text().splitlines() if l.strip()]
