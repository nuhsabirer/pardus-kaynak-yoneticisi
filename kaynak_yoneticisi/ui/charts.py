"""Seçili birimin yakın geçmişini çizen GTK bileşeni."""

import time

from kaynak_yoneticisi.chart_history import ChartHistory

from gi.repository import Gtk


class UsageChart(Gtk.DrawingArea):
    def __init__(self, title: str, unit: str, minimum_scale: float) -> None:
        super().__init__()
        self.set_size_request(200, 105)
        self.title = title
        self.unit = unit
        self.minimum_scale = minimum_scale
        self.history = ChartHistory()
        self.connect("draw", self._draw)

    def append(self, value: float | None, *, timestamp: float | None = None) -> None:
        self.history.append(time.monotonic() if timestamp is None else timestamp, value)
        self.queue_draw()

    def clear(self) -> None:
        self.history.clear()
        self.queue_draw()

    def _draw(self, widget, cr) -> bool:
        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        color = self.get_style_context().get_color(self.get_state_flags())
        cr.set_source_rgb(color.red, color.green, color.blue)
        current = self.history.current
        label = f"{current:.1f} {self.unit}" if current is not None else "—"
        cr.move_to(8, 16)
        cr.show_text(f"{self.title}  {label}  (60 sn)")
        cr.move_to(8, height - 8)
        cr.line_to(width - 8, height - 8)
        cr.stroke()
        scale = max((v for _, v in self.history.samples if v is not None), default=0)
        scale = max(scale, self.minimum_scale)
        cr.set_source_rgb(0.20, 0.55, 0.83)
        cr.set_line_width(2)
        for position, value, connected in self.history.points():
            x = 8 + position * (width - 16)
            y = height - 8 - value / scale * (height - 32)
            if connected:
                cr.line_to(x, y)
            else:
                cr.move_to(x, y)
                cr.line_to(x + 0.1, y)
        cr.stroke()
        return False
