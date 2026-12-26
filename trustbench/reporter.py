"""Result persistence, offline verification and task-weighted comparisons."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from .evaluation import PROTOCOLS
from .loader import load_all_tasks
from .runner import build_message_content, prompt_digest
from .scorer import TaskScore

# Only accept these v0.2 names in their known directories after score replay.
LEGACY_IDS = {"cc6.1-hard-001": "cc6.1-3-001", "cc6.1-001": "cc6.1-1-002"}


def save_result(
    task_dir: str,
    score: TaskScore,
    raw_response: str,
    usage: dict | None = None,
    *,
    protocol="legacy",
    content=None,
):
    results_dir = Path(task_dir) / "results"
    results_dir.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    safe_model = score.model.replace("/", "_")
    result_file = results_dir / f"{safe_model}_{now:%Y%m%d_%H%M%S_%f}.json"
    data = {
        "task_id": score.task_id,
        "model": score.model,
        "timestamp": now.isoformat(),
        "protocol": protocol,
        "score": asdict(score),
        "usage": usage or {},
        "raw_response": raw_response,
    }
    if content is not None:
        data["prompt_sha256"] = prompt_digest(content)
    elif protocol != "legacy":
        raise ValueError("Missing prompt for versioned evaluation")
    with result_file.open("x") as f:
        json.dump(data, f, indent=2)
    return str(result_file)


def load_all_results(tasks_dir: str) -> list[dict]:
    results = []
    for path in sorted(Path(tasks_dir).glob("*/results/*.json")):
        try:
            data = json.loads(path.read_text())
            data["_file"] = str(path)
            results.append(data)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{path}: invalid result: {exc}") from exc
    return results


def _verify(result, task, protocol, digests):
    raw_id = result["task_id"]
    if raw_id != task.id and not (protocol == "legacy" and LEGACY_IDS.get(raw_id) == task.id):
        raise ValueError(f"unexpected task ID {raw_id}")
    if protocol != "legacy" or "prompt_sha256" in result:
        key = (task.id, protocol)
        if key not in digests:
            digests[key] = prompt_digest(build_message_content(task, protocol))
        if digests[key] != result.get("prompt_sha256"):
            raise ValueError("prompt fingerprint mismatch")
    if not isinstance(result["raw_response"], str) or not isinstance(result["model"], str):
        raise TypeError("invalid model or response")
    score = PROTOCOLS[protocol](task, result["raw_response"], result["model"])
    if asdict(score) != result["score"]:
        raise ValueError("stored score differs from offline replay")
    return score


def _breakdown(title, groups, ranked, scores):
    columns = sorted(groups)
    lines = [
        f"\n### {title}\n",
        "| Model | " + " | ".join(f"{k} ({len(groups[k])})" for k in columns) + " |",
        "|---|" + "---:|" * len(columns),
    ]
    for model in ranked:
        cells = [f"{mean(scores[model][t] for t in groups[k]):.1%}" for k in columns]
        lines.append(f"| {model} | " + " | ".join(cells) + " |")
    return lines


def _table(protocol, tasks, runs, shared):
    scores = {
        m: {tid: mean(s.score for s in batch) for tid, batch in by_task.items()}
        for m, by_task in runs.items()
    }
    # Only rank complete runs unless an explicit comparison cohort was selected.
    comparable = list(scores) if shared else [m for m in scores if len(scores[m]) == len(tasks)]
    sample = set(tasks)
    for m in comparable:
        sample.intersection_update(scores[m])
    if not sample:
        raise ValueError(f"No shared tasks for {protocol}")
    averages = {m: mean(scores[m][t] for t in sample) for m in comparable}
    ranked = sorted(comparable, key=lambda m: (-averages[m], m))
    lines = [f"\n## {protocol}\n"]
    if ranked:
        lines.append(
            f"Ranked on {len(sample)}/{len(tasks)} shared tasks. "
            "Repeated runs are averaged within each task before averaging tasks.\n"
        )
    else:
        lines.append("No complete runs. Select models with --models to compare shared tasks.\n")
    if shared and len(tasks) - len(sample) <= 10 and len(sample) < len(tasks):
        lines.append("Excluded from all means — " + ", ".join(sorted(set(tasks) - sample)) + ".\n")
    lines.extend(
        [
            "| Rank | Model | Mean score | Coverage | Runs | Invalid responses |",
            "|---:|---|---:|---:|---:|---:|",
        ]
    )
    for m in ranked + sorted(set(scores) - set(ranked)):
        batch = [s for group in runs[m].values() for s in group]
        invalid = sum(getattr(s, "invalid_response", False) for s in batch)
        rank = 1 + sum(a > averages[m] for a in averages.values()) if m in averages else "—"
        avg = f"{averages[m]:.1%}" if m in averages else "—"
        lines.append(
            f"| {rank} | {m} | {avg} | {len(scores[m])}/{len(tasks)} | "
            f"{len(batch)} | {invalid if protocol != 'legacy' else '—'} |"
        )
    if ranked:
        difficulty, control = defaultdict(list), defaultdict(list)
        for tid in sorted(sample):
            difficulty[f"D{tasks[tid].difficulty}"].append(tid)
            control[tasks[tid].control].append(tid)
        lines.extend(_breakdown("Difficulty", difficulty, ranked, scores))
        lines.extend(_breakdown("Control", control, ranked, scores))
    return lines


def generate_leaderboard(tasks_dir: str, models=None, protocol=None) -> str:
    tasks = {Path(t.task_dir).name: t for t in load_all_tasks(tasks_dir)}
    if any(name != task.id for name, task in tasks.items()):
        raise ValueError("Task IDs must match directory names")
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    digests = {}
    count = aliases = unverified_prompts = 0
    for result in load_all_results(tasks_dir):
        path = Path(result["_file"])
        version = result.get("protocol", "legacy")
        if not isinstance(version, str) or version not in PROTOCOLS:
            raise ValueError(f"{path}: unknown protocol {version}")
        if protocol and version != protocol:
            continue
        if models and result.get("model") not in models:
            continue
        try:
            task = tasks[path.parent.parent.name]
            score = _verify(result, task, version, digests)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}: cannot verify result: {exc}") from exc
        groups[version][score.model][task.id].append(score)
        count += 1
        aliases += result["task_id"] != task.id
        unverified_prompts += "prompt_sha256" not in result
    if not groups:
        if models:
            raise ValueError("No results for the selected models")
        return "No results found."
    lines = [
        "# TrustBench leaderboard\n",
        (
            f"Replayed {count} scores. Resolved {aliases} historical task IDs. "
            f"{unverified_prompts} runs lack prompt fingerprints."
        ),
    ]
    for version, runs in sorted(groups.items()):
        missing = set(models or []) - set(runs)
        if missing:
            raise ValueError(f"No {version} results for {sorted(missing)}. Select --protocol.")
        lines.extend(_table(version, tasks, runs, bool(models)))
    return "\n".join(lines)
