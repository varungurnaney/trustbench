import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from trustbench.grounded import score_grounded
from trustbench.loader import load_all_tasks, load_task
from trustbench.runner import build_message_content, prompt_digest

ROOT = Path(__file__).resolve().parents[1]
CLEAN, EXPIRED = load_all_tasks(ROOT / "calibration")
ANSWER = (ROOT / "examples/expired.json").read_text()
EMPTY = (ROOT / "examples/clean.json").read_text()
REPORT = json.loads(ANSWER)["findings"][0]


def evaluate(task, *items):
    return score_grounded(task, json.dumps({"findings": items}), "test")


def test_single_date_flips_verdict():
    clean = json.dumps(build_message_content(CLEAN, "grounded-v1"))
    expired = json.dumps(build_message_content(EXPIRED, "grounded-v1"))
    assert clean != expired
    assert expired.replace("2025-12-30", "2025-12-31") == clean
    for task, answer, expected in [
        (CLEAN, EMPTY, 1),
        (CLEAN, ANSWER, 0),
        (EXPIRED, EMPTY, 0),
        (EXPIRED, ANSWER, 1),
    ]:
        assert score_grounded(task, answer, "test").score == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "no findings",
        "null",
        "{}",
        '{"findings":[{}]}',
        '{"findings": "none"}',
        'extra text {"findings":[]}',
    ],
)
def test_malformed_answer_never_gets_credit(bad):
    score = score_grounded(CLEAN, bad, "test")
    assert score.invalid_response and score.score == 0


def test_exact_citations_and_duplicates():
    refs = REPORT["evidence"]
    for sources in ([], refs[1:], refs + ["extra"], ["unknown"]):
        assert evaluate(EXPIRED, dict(REPORT, evidence=sources)).score == 0
    reverse = dict(REPORT, evidence=refs[::-1])
    assert evaluate(EXPIRED, reverse).score == 1
    result = evaluate(EXPIRED, REPORT, reverse)
    assert result.precision == 0.5
    assert result.score == pytest.approx(2 / 3)


def test_wrong_grant_fails_despite_correct_documents():
    wrong = ANSWER.replace("G-419", "G-402").replace("rmora", "akim")
    assert score_grounded(EXPIRED, wrong, "test").score == 0


def test_local_matches_and_word_boundaries():
    gap = replace(EXPIRED.findings[0], required_keywords=["key", "missing"])
    task = replace(EXPIRED, findings=[gap])
    key = dict(REPORT, title="key", reason="check access")
    other = dict(REPORT, title="missing", reason="monkey")
    assert evaluate(task, key, other).score == 0
    assert evaluate(task, dict(key, reason="missing")).score == 1


def test_one_to_one_assignment_can_reassign_ambiguous_claim():
    a = replace(EXPIRED.findings[0], required_keywords=["user", "expired"])
    b = replace(a, id="F-002", required_keywords=["user", "disabled"])
    task = replace(EXPIRED, findings=[a, b])
    both = dict(REPORT, title="user", reason="expired disabled")
    one = dict(both, reason="expired")
    assert evaluate(task, both).gaps_detected == 1
    assert evaluate(task, both, both).gaps_detected == 1
    assert evaluate(task, both, one).matches == {"F-001": 2, "F-002": 1}


def test_trap_counts_once():
    trap = replace(CLEAN.findings[0], id="T", required_keywords=["other", "claim"])
    task = replace(EXPIRED, findings=[EXPIRED.findings[0], trap])
    result = evaluate(task, REPORT, dict(REPORT, title="other", reason="claim"))
    assert result.red_herrings_flagged == 1
    assert result.precision == 0.5


def test_hidden_descriptions_and_stable_document_order():
    task = load_task(ROOT / "tasks/cc6.1-4-001")
    for doc in task.evidence_files + task.noise_files:
        doc["description"] = "PRIVATE LABEL"
    blocks = build_message_content(task, "grounded-v1")
    assert "PRIVATE LABEL" not in json.dumps(blocks)
    code = """from trustbench.runner import prompt_digest, build_message_content
from trustbench.loader import load_task
print(prompt_digest(build_message_content(load_task('tasks/cc6.1-4-001'), 'grounded-v1')))"""
    for seed in ("1", "234"):
        output = subprocess.check_output(
            [sys.executable, "-c", code], cwd=ROOT, env=dict(os.environ, PYTHONHASHSEED=seed)
        )
        assert output.decode().strip() == prompt_digest(blocks)


def test_reference_keywords_and_sources_are_scorable():
    for task in load_all_tasks(ROOT / "tasks"):
        reports = [
            {
                "title": f.title,
                "reason": " ".join(f.required_keywords),
                "severity": f.severity,
                "evidence": f.evidence_sources,
            }
            for f in task.findings
            if f.type == "gap"
        ]
        assert evaluate(task, *reports).score == 1, task.id
