import json
import shutil
import sys
from pathlib import Path

import pytest

from trustbench import cli
from trustbench.loader import load_all_tasks, load_task
from trustbench.reporter import generate_leaderboard

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def suite(tmp_path):
    return shutil.copytree(
        ROOT / "calibration", tmp_path / "tasks", ignore=shutil.ignore_patterns("results")
    )


def test_archive():
    table = generate_leaderboard(ROOT / "tasks", protocol="legacy")
    assert "Replayed 924 scores. Resolved 12 historical task IDs." in table
    assert "| — | o3 | — | 1/153 |" in table
    assert "| — | gpt-5.5 | — | 152/153 | 154 |" in table
    cohort = [
        "claude-sonnet-4-6",
        "gpt-5.5",
        "claude-opus-4-7",
        "claude-haiku-4-5-20251001",
        "gpt-4.1",
        "gpt-4o",
    ]
    shared = generate_leaderboard(ROOT / "tasks", cohort, "legacy")
    assert shared == (ROOT / "docs/comparison.md").read_text().strip()


def test_cli_roundtrip(suite, monkeypatch):
    monkeypatch.setattr(cli, "call_model", lambda *_: ('{"findings":[]}', {}))
    monkeypatch.setattr(sys, "argv", ["trustbench", "run-all", "--tasks-dir", str(suite)])
    cli.main()
    # Repeat just the clean task. The aggregate should remain 50%.
    task = str(suite / "cc6.1-4-901")
    monkeypatch.setattr(sys, "argv", ["trustbench", "run", task])
    cli.main()
    table = generate_leaderboard(suite)
    assert "| 50.0% | 2/2 | 3 | 0 |" in table
    monkeypatch.setattr(sys, "argv", ["trustbench", "run", task, "--protocol", "legacy"])
    cli.main()
    table = generate_leaderboard(suite)
    assert "## legacy" in table and "## grounded-v1" in table
    assert "| 50.0% | 2/2 | 3 | 0 |" in table
    with pytest.raises(ValueError, match="No results"):
        generate_leaderboard(suite, ["missing"])


@pytest.mark.parametrize("field", ["prompt_sha256", "score", "task_id"])
def test_replay_rejects_drift(suite, monkeypatch, field):
    monkeypatch.setattr(cli, "call_model", lambda *_: ("invalid answer", {}))
    monkeypatch.setattr(sys, "argv", ["trustbench", "run-all", "--tasks-dir", str(suite)])
    cli.main()
    assert "| 0.0% | 2/2 | 2 | 2 |" in generate_leaderboard(suite)
    path = next(suite.glob("*/results/*.json"))
    data = json.loads(path.read_text())
    data[field] = "changed"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="cannot verify"):
        generate_leaderboard(suite)


@pytest.mark.parametrize(
    "field,value", [("evidence_sources", ["missing"]), ("minimum_keyword_matches", 100)]
)
def test_invalid_rubric(suite, field, value):
    task = load_all_tasks(suite)[0]
    path = Path(task.task_dir) / "task.json"
    data = json.loads(path.read_text())
    item = data["findings"][0]
    if field == "minimum_keyword_matches":
        item = item["detection_criteria"]
    item[field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="F-001"):
        load_task(task.task_dir)
