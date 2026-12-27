from dataclasses import dataclass, field


@dataclass
class FakeClock:
    """Sleeping only moves its time, so a test never really waits."""

    now: float = 1000.0
    sleeps: list[float] = field(default_factory=list)

    def current_time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
