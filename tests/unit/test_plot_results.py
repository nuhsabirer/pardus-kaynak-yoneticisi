import csv
import json
import shutil
from pathlib import Path

import pytest
from scripts.experiments.plot_results import load_results, summary

DATA = Path(__file__).resolve().parents[2] / "docs/results/pardus-2026-12-06"

@pytest.fixture
def results(tmp_path):
    for name in ("response", "memory"):
        shutil.copyfile(DATA / f"{name}.csv", tmp_path / f"{name}.csv")
    return tmp_path

def test_recorded_valid_results(results):
    assert len(load_results(results, "memory")["takas-kapalı"]) == 5
    group = load_results(results, "response")["sınırsız"]
    mean, sd = summary([r["elapsed_seconds"] for r in group])
    assert mean == pytest.approx(1.40329664)
    assert sd == pytest.approx(0.406863625)

@pytest.mark.parametrize("state", ["running", "failed"])
def test_partial_runs_rejected(results, state):
    (results / "response-status.json").write_text(json.dumps({"status": state}))
    with pytest.raises(ValueError, match="tamamlanmamış"):
        load_results(results, "response")

@pytest.mark.parametrize("change", ["duplicate", "mismatched", "failed", "nan", "crash"])
def test_invalid_trials_rejected(results, change):
    name = "memory" if change == "crash" else "response"
    path = results / f"{name}.csv"
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if change == "duplicate": rows[-1]["trial"] = "1"
    elif change == "mismatched": rows[-1]["trial"] = "6"
    elif change == "failed":
        for r in rows: r["status"] = "ok"
        rows[0]["status"] = "failed"
    elif change == "nan": rows[0]["elapsed_seconds"] = "nan"
    else: rows[0]["worker_returncode"] = "132"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError): load_results(results, name)
