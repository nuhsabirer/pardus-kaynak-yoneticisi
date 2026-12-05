from dataclasses import replace

import pytest

from kaynak_yoneticisi.metrics import CgroupStats, cpu_percent_between, read_cgroup_stats


def test_reads_cpu_memory_and_event_counters(tmp_path):
    (tmp_path / "cpu.stat").write_text("usage_usec 500000\nnr_throttled 4\n")
    (tmp_path / "memory.current").write_text("4096\n")
    (tmp_path / "memory.events").write_text("high 2\nmax 3\noom_kill 1\n")
    sample = read_cgroup_stats(str(tmp_path))
    assert sample == CgroupStats(sample.timestamp, 500000, 4, 4096, 2, 3, 1, sample.identity)


def test_unavailable_controllers(tmp_path):
    (tmp_path / "cpu.stat").write_text("usage_usec 0\n")
    sample = read_cgroup_stats(str(tmp_path))
    assert sample == CgroupStats(sample.timestamp, 0, None, None, None, None, None, sample.identity)


def test_reads_memory_even_when_event_file_is_unavailable(tmp_path):
    (tmp_path / "cpu.stat").write_text("usage_usec 0\n")
    (tmp_path / "memory.current").write_text("2048\n")
    sample = read_cgroup_stats(str(tmp_path))
    assert sample.memory_current == 2048
    assert sample.oom_kill is None


def test_cpu_usage_is_relative_to_one_core():
    before = CgroupStats(1, 500000, 0, None, None, None, None)
    assert cpu_percent_between(before, replace(before, timestamp=3, usage_usec=3500000)) == 150
    with pytest.raises(ValueError):
        cpu_percent_between(before, before)
    with pytest.raises(ValueError):
        cpu_percent_between(before, replace(before, timestamp=3, usage_usec=0))
    with pytest.raises(ValueError):
        cpu_percent_between(before, replace(before, timestamp=3, identity=(1, 2)))
