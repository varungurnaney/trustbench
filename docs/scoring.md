# Scoring

## Grounded v1

The CLI defaults to `--protocol grounded-v1`. This experimental protocol uses the same F1 definition at every difficulty. It removes author descriptions from document headings. File paths give the model stable citation labels. The task prompt and evidence contents are still visible.

A response must be a JSON object with a `findings` array. Each report needs a nonempty `title` and `reason`, a `severity` of critical, high, medium or low, and an `evidence` array of document paths. See [an example](../examples/expired.json). Report only actual gaps. A valid clean answer is `{"findings":[]}`.

1. For each reference gap, consider reports citing exactly its `evidence_sources` as a set. Missing, invented or additional paths prevent a match. Keywords in paths never earn credit.
2. Count distinct reference keywords in that report's title and reason, ignoring case and requiring word boundaries. A report must meet `minimum_keyword_matches` on its own.
3. Find a maximum one-to-one assignment of eligible reports to gaps. An identical normalized claim with the same sources can earn credit only once. The saved `matches` map gives one-based report positions for matched gaps and flagged red herrings.
4. Every unmatched report contributes one false positive. Matching it to a red herring provides diagnostic information without adding a second penalty. No global exclusion words or heading counts are used.

For **G** planted gaps, **R** submitted reports, and **T** matched gaps, F1 is `2T / (G + R)`. With three gaps, seven reports and three matches, F1 is 60%, including when one of the four extra reports flags a red herring. A clean task earns 1 only for a valid empty array. Invalid JSON or malformed entries give the entire answer zero and set `invalid_response`. A provider error that prevents a run is missing coverage.

**Limits.** The evidence set is an authored answer key. Another document may support the same conclusion. Exact matching can reject that answer, while a claim with the right keywords and paths can still be wrong. Severity is checked for format only. Review raw answers before interpreting a difference as professional audit ability.

### A rubric to review

In [cc6.1-4-001](../tasks/cc6.1-4-001/task.json), F-004 treats the age of the legacy ETL key as evidence of a missed rotation control. The [exception register](../tasks/cc6.1-4-001/evidence/exception-register.csv) lists IP restrictions, Vault storage, daily usage audits and a migration check for that account. The six-month rotation condition belongs to the monitoring agent. The [policy](../tasks/cc6.1-4-001/evidence/access-control-policy.md) gives no rotation interval for the ETL exception. Reviewers should resolve that discrepancy before using this item as evidence of model error. The historical rubric remains intact for replay.

## Legacy scoring

Use `--protocol legacy` for the original free-text grader. It searches the whole response, estimates the number of reports from formatting and uses the task's configured method. This section describes the saved v0.2 results.

## Detection Only

**Used for:** D1-D2 tasks (single-document gap detection).

**Formula:** `score = gaps_detected / total_gaps`

Pure recall. Did the model find the planted gaps?

**Example:** A task has 4 planted gaps. The model finds 3.

```
score = 3 / 4 = 75%
```

The model could report 20 additional findings and still score 75%. Over-reporting is not penalized at this level because the task is simple enough that false positives are expected — models naturally identify issues beyond what was planted.

## Detection and Precision

Used for 16 of 17 D3 tasks.

**Formula:** `score = recall × precision_penalty`

Where:
- `recall = gaps_detected / total_gaps`
- `precision_penalty = min(1.0, max_expected_findings / model_findings_count)`

This penalizes models that over-report. If `max_expected_findings` is 12 and the model reports 20 findings, the precision penalty is `12/20 = 0.6`.

**Example:** A task has 5 gaps and `max_expected_findings: 12`. The model detects 4 gaps and reports 16 total findings.

```
recall           = 4 / 5 = 0.80
precision_penalty = min(1.0, 12 / 16) = 0.75
score            = 0.80 × 0.75 = 60%
```

A model that found the same 4 gaps but only reported 8 findings:

```
recall           = 4 / 5 = 0.80
precision_penalty = min(1.0, 12 / 8) = 1.0
score            = 0.80 × 1.0 = 80%
```

## F1

Used for D4–D5 and the D3 task `p1.1-3-001`.

**Formula:** `score = 2 × precision × recall / (precision + recall)`

Where:
- `true_positives` = gaps correctly detected
- `false_negatives` = gaps missed
- `false_positives` = (model findings that don't match any gap) + (red herrings incorrectly flagged)
- `recall = TP / (TP + FN)`
- `precision = TP / (TP + FP)`

### Legacy red herring penalty

The original code computes `FP = max(0, estimated_reports - matched_gaps) + flagged_red_herrings`. A red herring already counted among the extra reports can therefore be penalized twice. With three matched gaps out of three, seven estimated reports and one flagged red herring, precision is 3/8 and F1 is 6/11 (54.5%).

Any exclusion keyword anywhere in the response suppresses the corresponding red herring penalty. This includes words used in discussions of unrelated issues. These rules remain available for historical replay.

## How Model Findings Are Counted

The scorer estimates how many total findings the model reported by looking for numbered lists and heading patterns in the response. It uses the following regex patterns and takes the highest count:

- `### Finding 1`, `### Gap 2`, etc.
- `**Finding 1:**`, `**Gap 2:**`, etc.
- `### 1.`, `### 2.`, etc.
- Numbered list items starting with `1. **`
- Any `###` headings

If no pattern matches, it falls back to counting lines that start with `N. ` (numbered list items).

This is a heuristic. It works well for the structured responses that models typically produce for audit assessments. It may miscount if a model uses an unusual format.

## Why Keyword Scoring

**Determinism.** The same saved response and rubric give the same score. LLM-as-judge introduces variance — different runs of the judge produce different scores.

**No circular evaluation.** Using Claude to grade Claude's compliance assessment conflates model capability with judge capability. If the judge model has a blind spot, it propagates.

**Cost.** Keyword matching is free. A separate judge would require additional calls.

**Transparency.** Results show exactly which keywords matched. You can inspect why a finding was scored as detected or missed.

### Limitations

- A model might detect a gap using language that doesn't match any keywords. This is a false negative in scoring, not in the model's capability. Mitigation: keywords are calibrated broadly, and the `minimum_keyword_matches` threshold is typically 2-3 out of 7-10 keywords.
- A model might use a keyword in an unrelated context, triggering a false detection. Mitigation: requiring multiple keyword matches reduces this risk.
- Keyword scoring cannot evaluate reasoning quality. Two models might both "detect" a gap, but one provides sound reasoning while the other gets there by accident. This is an accepted limitation for v1.
