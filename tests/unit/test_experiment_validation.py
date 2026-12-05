import pytest

from scripts.experiments.measure import validate_memory_outcome


@pytest.mark.parametrize("code", [-4, 132, 1, 0])
def test_no_swap_rejects_crash_or_missing_oom(code):
    with pytest.raises(RuntimeError):
        validate_memory_outcome(0, code, 0, 0)


def test_sigill_is_rejected_even_with_an_oom_event():
    with pytest.raises(RuntimeError):
        validate_memory_outcome(0, 132, 1, 0)


@pytest.mark.parametrize("code", [-9, 137])
def test_no_swap_accepts_only_confirmed_oom(code):
    validate_memory_outcome(0, code, 1, 0)
    with pytest.raises(RuntimeError):
        validate_memory_outcome(0, code, 0, 0)


def test_swap_trial_requires_success_and_observed_swap():
    validate_memory_outcome(None, 0, 0, 4096)
    for code, oom, swap in [(132, 0, 4096), (0, 1, 4096), (0, 0, 0)]:
        with pytest.raises(RuntimeError):
            validate_memory_outcome(None, code, oom, swap)


def test_failed_trial_preserves_prior_measurement_and_excludes_failure(tmp_path):
    import csv
    import json
    from scripts.experiments.measure import run_recorded_trials

    def run(limit):
        if limit == 30:
            raise RuntimeError("load crashed")
        return {"elapsed_seconds": 2.0}

    with pytest.raises(RuntimeError, match="load crashed"):
        run_recorded_trials(tmp_path, "response", [(1, "a", None), (1, "b", 30)], run)
    rows = list(csv.DictReader((tmp_path / "response.csv").open(encoding="utf-8")))
    assert [r["status"] for r in rows] == ["ok", "failed"]
    assert rows[0]["elapsed_seconds"] == "2.0"
    assert "load crashed" in rows[1]["error"]
    summary = list(csv.DictReader((tmp_path / "response-summary.csv").open(encoding="utf-8")))
    assert len(summary) == 1 and summary[0]["condition"] == "a"
    assert summary[0]["n"] == "1" and summary[0]["stdev"] == ""
    assert json.loads((tmp_path / "response-status.json").read_text())["status"] == "failed"
    original = (tmp_path / "response.csv").read_bytes()
    with pytest.raises(FileExistsError):
        run_recorded_trials(tmp_path, "response", [], run)
    assert (tmp_path / "response.csv").read_bytes() == original


def test_completed_trial_summary_and_status(tmp_path):
    import csv
    import json
    from scripts.experiments.measure import run_recorded_trials
    run_recorded_trials(tmp_path, "response", [(1, "a", 1), (2, "a", 3)],
                        lambda n: {"elapsed_seconds": n})
    summary = list(csv.DictReader((tmp_path / "response-summary.csv").open(encoding="utf-8")))
    assert float(summary[0]["mean"]) == 2
    assert float(summary[0]["stdev"]) == pytest.approx(2**0.5)
    assert json.loads((tmp_path / "response-status.json").read_text()) == {
        "status": "completed", "attempted": 2, "successful": 2}
