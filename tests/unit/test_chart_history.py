import pytest
from kaynak_yoneticisi.chart_history import ChartHistory


def test_spacing_tracks_time_and_breaks_delayed_samples():
    h = ChartHistory()
    for t, v in [(10, 20), (11, 30), (16, 40)]:
        h.append(t, v)
    points = list(h.points())
    assert points[1][0] - points[0][0] == pytest.approx(1/60)
    assert points[2][0] - points[1][0] == pytest.approx(5/60)
    assert [p[2] for p in points] == [False, True, False]


def test_missing_sample_breaks_line_and_old_samples_expire():
    h = ChartHistory()
    for t, v in [(0, 1), (1, None), (2, 2), (61, 3)]:
        h.append(t, v)
    assert [p[1] for p in h.points()] == [2, 3]
    assert all(not p[2] for p in h.points())
    assert h.current == 3


def test_clock_reset_does_not_connect_to_old_history():
    h = ChartHistory()
    h.append(10, 1)
    h.append(9, 2)
    assert list(h.points()) == [(1, 2, False)]
