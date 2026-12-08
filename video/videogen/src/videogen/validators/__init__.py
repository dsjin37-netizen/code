"""자동 QA. 각 검사는 Check를 돌려주고, FAIL이 하나라도 있으면 전체 FAIL이다."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

Status = Literal["PASS", "FAIL", "WARN", "SKIP"]


@dataclass
class Check:
    name: str
    status: Status
    detail: str
    measured: object = None
    expected: object = None


@dataclass
class QAReport:
    title: str
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, status: Status, detail: str, measured=None, expected=None) -> Check:
        c = Check(name, status, detail, measured, expected)
        self.checks.append(c)
        return c

    def extend(self, other: "QAReport") -> None:
        self.checks.extend(other.checks)

    @property
    def passed(self) -> bool:
        return not any(c.status == "FAIL" for c in self.checks)

    @property
    def status(self) -> str:
        return "PASS" if self.passed else "FAIL"

    def as_dict(self) -> dict:
        return {"title": self.title, "status": self.status, "checks": [asdict(c) for c in self.checks]}

    def lines(self) -> list[str]:
        out = [f"[{self.status}] {self.title}"]
        for c in self.checks:
            out.append(f"  {c.status:<4}  {c.name}: {c.detail}")
        return out
