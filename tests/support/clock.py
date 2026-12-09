# Path: tests/support/clock.py | Purpose: Supply deterministic wall and monotonic time to offline runtime tests.

EPOCH = 1_800_000_000.0


class ManualClock:
    def __init__(self, wall=EPOCH, *, monotonic=100.0):
        self.epoch = wall - monotonic
        self.now = monotonic

    def time(self):
        return self.epoch + self.now

    def time_ns(self):
        return int(self.time() * 1_000_000_000)

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
