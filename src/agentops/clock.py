"""Virtual clock: the latency model advances it, so traces and p95 are deterministic and fast."""


class Clock:
    def __init__(self, start_ns: int = 1_767_225_600_000_000_000):  # 2026-01-01T00:00:00Z
        self.ns = start_ns

    def advance(self, ms: float) -> None:
        self.ns += int(ms * 1_000_000)

    def now_ns(self) -> int:
        return self.ns

    def seconds(self) -> float:
        return self.ns / 1e9
