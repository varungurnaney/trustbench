"""Experimental finding-level evaluation with explicit document citations."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .loader import Finding, Task
from .scorer import FindingResult, TaskScore

INSTRUCTIONS = """
Report only actual control gaps. Omit resolved exceptions and compliant items.
Return one JSON object with a "findings" array and no commentary. Each entry
must describe ONE gap. Use this format:
{"findings":[{"title":"short title","reason":"specific facts and why they matter",
"severity":"high","evidence":["evidence/filename.ext"]}]}
Use critical, high, medium or low for severity. Cite the exact paths printed
in the document headings. List only the documents needed to establish each
gap, including those needed for cross-checks. Do not cite unrelated documents.
If there are no gaps, return {"findings":[]}.
"""


@dataclass
class GroundedScore(TaskScore):
    # Keys are reference IDs, values are 1-based response positions.
    matches: dict[str, int] = field(default_factory=dict)
    invalid_response: bool = False


def _parse(response: str) -> list[dict]:
    data = json.loads(response)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        raise TypeError("Expected a findings array")
    for item in data["findings"]:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str) and item[k].strip()
            for k in ("title", "reason", "severity")
        ):
            raise ValueError("Invalid finding")
        if item["severity"].lower() not in {"critical", "high", "medium", "low"}:
            raise ValueError("Invalid severity")
        sources = item.get("evidence")
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            raise ValueError("Expected an evidence array")
    return data["findings"]


def _keywords(finding: Finding, text: str) -> list[str]:
    return [
        kw
        for kw in finding.required_keywords
        if re.search(r"(?<!\w)" + re.escape(kw.casefold()) + r"(?!\w)", text)
    ]


def _assign(candidates: dict[str, dict[int, list[str]]]) -> dict[str, int]:
    """Maximum cardinality bipartite matching. Try stronger matches first."""
    owners = {}

    def place(fid, seen):
        options = candidates[fid]
        for index in sorted(options, key=lambda i: -len(options[i])):
            if index in seen:
                continue
            seen.add(index)
            if index not in owners or place(owners[index], seen):
                owners[index] = fid
                return True
        return False

    for fid in candidates:
        place(fid, set())
    return {fid: index for index, fid in owners.items()}


def score_grounded(task: Task, response: str, model: str) -> GroundedScore:
    invalid = False
    try:
        reports = _parse(response)
    except (TypeError, ValueError, RecursionError):
        # Keep malformed answers in the denominator, even on a clean task.
        reports = []
        invalid = True

    # Duplicate reports still count towards the precision denominator.
    unique = {}
    for index, report in enumerate(reports, 1):
        text = " ".join((report["title"] + " " + report["reason"]).casefold().split())
        unique.setdefault((text, frozenset(report["evidence"])), index)

    candidates = {}
    for finding in task.findings:
        options = candidates[finding.id] = {}
        for (text, sources), index in unique.items():
            if sources != set(finding.evidence_sources):
                continue
            hits = _keywords(finding, text)
            if len(hits) >= finding.minimum_keyword_matches:
                options[index] = hits

    gaps = [f.id for f in task.findings if f.type == "gap"]
    traps = [f.id for f in task.findings if f.type == "red_herring"]
    matched = _assign({fid: candidates[fid] for fid in gaps})
    used = set(matched.values())
    flagged = _assign(
        {fid: {i: hits for i, hits in candidates[fid].items() if i not in used} for fid in traps}
    )
    # Red herrings are diagnostic labels on already unmatched predictions.
    matches = {**matched, **flagged}
    results = [
        FindingResult(
            finding_id=f.id,
            finding_type=f.type,
            severity=f.severity,
            detected=f.id in matches,
            total_keywords=len(f.required_keywords),
            matched_keywords=candidates[f.id].get(matches.get(f.id), []),
        )
        for f in task.findings
    ]

    tp = len(matched)
    recall = tp / len(gaps) if gaps else float(not invalid)
    precision = tp / len(reports) if reports else float(not gaps and not invalid)
    denom = len(reports) + len(gaps)
    f1 = 2 * tp / denom if denom else float(not invalid)
    return GroundedScore(
        task_id=task.id,
        model=model,
        scoring_method="grounded-v1",
        recall=recall,
        precision=precision,
        f1=f1,
        score=f1,
        gaps_detected=tp,
        gaps_total=len(gaps),
        red_herrings_flagged=len(flagged),
        red_herrings_total=len(traps),
        model_findings_count=len(reports),
        finding_results=results,
        matches=matches,
        invalid_response=invalid,
    )
