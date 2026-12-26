# Evaluation Guide

## Prerequisites

```bash
git clone https://github.com/varungurnaney/trustbench.git
cd trustbench
pip install -r requirements.txt
```

Only live runs need a provider key. The default protocol is `grounded-v1`. Use `--protocol legacy` on `run`, `run-all` or `score` for the archived free-text format. Both protocols now use stable document ordering. Historical runs used a process-dependent shuffle.

Set a provider key for live runs.

```bash
# For Anthropic models (claude-*)
export ANTHROPIC_API_KEY=sk-ant-...

# For OpenAI models (gpt-*, o1, o3, o4)
export OPENAI_API_KEY=sk-...

# For Google Gemini models (gemini-*)
export GEMINI_API_KEY=AIza...
```

## CLI Commands

### Run a single task

```bash
python3 -m trustbench.cli run tasks/cc6.1-3-001 --model claude-sonnet-4-6
```

Options:
- `--quiet` — suppress model response, show only scores
- `--dry-run` — print the prompt without calling the API

Output includes: score, recall, precision, F1, per-finding detection status with matched keywords.

### Run all tasks

```bash
python3 -m trustbench.cli run-all --model claude-sonnet-4-6
```

Filters:
- `--control CC6.1` — run only tasks for a specific control
- `--difficulty 4` — run only D4 tasks
- `--category red_herring` — run only red herring tasks
- `--tasks-dir path/to/tasks` — use a custom tasks directory

### Score a local answer

```bash
python3 -m trustbench.cli score calibration/cc6.1-4-902 examples/expired.json
```

Pass a file containing the raw answer. This prints JSON without writing a result. See [scoring](scoring.md) for the response format and match rules.

### Verify and compare results

```bash
python3 -m trustbench.cli leaderboard
python3 -m trustbench.cli leaderboard --protocol legacy --models gpt-5.5 gpt-4.1
```

The first command verifies all stored scores against their raw responses and current rubrics. A changed score or a mismatched prompt fingerprint stops the comparison with the affected file name. The archived results have no fingerprints. Twelve of them use older top-level task IDs. The loader recognizes only the known mappings from `cc6.1-hard-001` to `cc6.1-3-001` and `cc6.1-001` to `cc6.1-1-002`, requiring the directory and replayed score to agree.

Each protocol has its own table. By default only models covering every task are ranked. Select models explicitly to compare the intersection of their tasks. Repeated scores are averaged per model and task before calculating overall, difficulty and control means. Coverage and run counts refer to all selected responses before intersection. Control and difficulty come from task metadata.

### Validate tasks

```bash
python3 -m trustbench.cli validate
```

Checks schema conformance, directory IDs, document paths and counts, finding IDs, evidence references and keyword thresholds. Run this after changing a task.

## Results

Results are saved to `tasks/{task_id}/results/{model}_{timestamp}.json` alongside the task, or under the selected custom tasks directory. Each new record contains the protocol, UTC timestamp, model, task ID, raw answer, token usage, score details and SHA-256 of the ordered message blocks before provider conversion. A fingerprint detects changes in the prompt and evidence. It cannot prove what a provider received or which model generated an answer.

## Supported Models

Any model available through the Anthropic, OpenAI, or Google Gemini APIs. Tested models:

**Anthropic:** `claude-opus-4-7`, `claude-opus-4-6`, `claude-sonnet-4-6`, `claude-haiku-4-5-20251001`

**OpenAI:** `gpt-5.5`, `gpt-4.1`, `gpt-4o`, `gpt-4o-mini`, `o3`

**Google:** `gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-3.1-pro-preview`, `gemini-3.1-flash-lite-preview`

The runner auto-detects which API to use based on model name prefix (`claude-*` → Anthropic, `gpt-*/o1/o3/o4` → OpenAI, `gemini-*` → Google).

## Run size

The main collection requires 153 model requests per pass before retries. Use `--dry-run` on a single task to preview inputs for free. Run the two calibration cases with `run-all --tasks-dir calibration` before committing to a full evaluation.

## Multimodal Evidence

Tasks with screenshot evidence (`.png`, `.jpg`, `.jpeg`, `.webp`) are automatically sent as base64-encoded images via the model's vision API. The CLI indicates when a task includes screenshots:

```
Evidence includes screenshots (multimodal)
```

Models without vision capabilities will not be able to process screenshot evidence. The scorer still evaluates keyword matches in the text response — it does not attempt to evaluate what the model "saw" in the image beyond what it wrote about it.
