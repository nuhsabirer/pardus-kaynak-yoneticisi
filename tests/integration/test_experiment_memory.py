"""Ölçüm kabuğu OOM sonrasında kalmalı ve gerçek sayaçları okuyabilmelidir."""
from scripts.experiments.measure import memory_trial


def test_memory_trial_preserves_oom_evidence():
    result = memory_trial(0)
    assert result["oom_kill_delta"] > 0
    assert result["worker_returncode"] == 137
    assert result["swap_peak_bytes"] == 0
