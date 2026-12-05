"""GTK bağımsız, gerçek zaman aralıklarını koruyan grafik geçmişi."""
from collections import deque
import math


class ChartHistory:
    def __init__(self, window_seconds=60.0, gap_seconds=2.5):
        self.window_seconds = window_seconds
        self.gap_seconds = gap_seconds
        self.samples = deque(maxlen=600)

    def clear(self):
        self.samples.clear()

    def append(self, timestamp, value):
        if not math.isfinite(timestamp):
            raise ValueError("Geçersiz örnek zamanı")
        if self.samples and timestamp <= self.samples[-1][0]:
            self.clear()
        self.samples.append((timestamp, value))
        while self.samples and timestamp - self.samples[0][0] > self.window_seconds:
            self.samples.popleft()

    @property
    def current(self):
        return self.samples[-1][1] if self.samples else None

    def points(self):
        if not self.samples:
            return
        end = self.samples[-1][0]
        previous = None
        for timestamp, value in self.samples:
            if value is None:
                previous = None
                continue
            connected = previous is not None and timestamp - previous <= self.gap_seconds
            yield 1 - (end - timestamp) / self.window_seconds, value, connected
            previous = timestamp
