<p align="center">
  <img src="logo.svg" alt="TrustBench" width="400">
</p>

# TrustBench

[Website](https://varungurnaney.github.io/trustbench/) · [Shared-task results](docs/comparison.md) · [Scoring](docs/scoring.md) · [Historical draft paper](TrustBench_Paper.pdf)

TrustBench tests whether language models can find control failures in synthetic audit evidence and recognize when an apparent violation has a valid exception. The v0.2 collection contains **153 tasks across 17 themes and 16 SOC 2 controls**, with 488 planted gaps and 52 red herrings.

New CLI evaluations use **`grounded-v1`**, an experimental protocol. Models see document paths without the author's descriptions, which sometimes reveal which evidence to ignore. Each finding must identify the documents that support it. The historical scores below use the older, free-text protocol.

## Try a one-day difference

With Python 3.9+ you can score two example answers locally, without keys or provider SDKs.

```bash
git clone https://github.com/varungurnaney/trustbench.git
cd trustbench
python3 -m trustbench.cli run calibration/cc6.1-4-901 --dry-run
python3 -m trustbench.cli score calibration/cc6.1-4-901 examples/clean.json
python3 -m trustbench.cli score calibration/cc6.1-4-902 examples/expired.json
```

At noon on December 31, the same temporary grant is enabled in both snapshots. In the first case it is valid through the end of that day. In the second it expired the previous night. Each example scores 1 on its own case and 0 if you swap the answers. These two [calibration tasks](calibration/) are separate from the 153-task collection.

## Evaluate a model

```bash
python3 -m pip install -r requirements.txt
python3 -m trustbench.cli validate

# Set the provider key in your environment before making paid calls.
python3 -m trustbench.cli run tasks/cc6.1-3-001 --model claude-sonnet-4-6
python3 -m trustbench.cli run-all --tasks-dir calibration --model claude-sonnet-4-6
python3 -m trustbench.cli leaderboard --tasks-dir calibration
```

Use `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `GEMINI_API_KEY` for the selected provider. Pass `--protocol legacy` to run the previous prompt format and scoring rules. See the [evaluation guide](docs/running.md) for filters and offline verification.

## Historical results on shared tasks

The six models have 920 saved responses across 917 distinct model–task pairs. GPT-5.5 lacks a response for `cc7.1m-3-001`. The comparison below uses the **same 152 tasks** for every model. It averages repeats within a task first, then weights each task equally.

| Model | Mean score | Tasks available | Saved runs |
|---|---:|---:|---:|
| Claude Sonnet 4.6 | 70.2% | 153 | 154 |
| GPT-5.5 | 63.7% | 152 | 154 |
| Claude Opus 4.7 | 63.0% | 153 | 153 |
| Claude Haiku 4.5 | 59.2% | 153 | 153 |
| GPT-4.1 | 56.7% | 153 | 153 |
| GPT-4o | 39.3% | 153 | 153 |

These are descriptive averages of legacy scores. The original prompts could include author hints. The archive preserves responses and scores but lacks prompt fingerprints, so exact historical inputs cannot be verified. No model results for `grounded-v1` are reported here.

[Results by control and difficulty](docs/comparison.md) · [Original published tables](LEADERBOARD.md)

### Reproduce the comparison offline

```bash
python3 -m trustbench.cli leaderboard --protocol legacy --models \
  claude-sonnet-4-6 gpt-5.5 claude-opus-4-7 claude-haiku-4-5-20251001 gpt-4.1 gpt-4o
```

Without filters, `leaderboard` replays all 924 archived responses, including four single-task trials. It ranks models with full coverage and lists partial runs separately. New results appear under their own protocol.

## What the benchmark measures

| Difficulty | Tasks | Focus | Legacy score |
|---|---:|---|---|
| D1–D2 | 34 | Gap detection | Recall |
| D3 | 17 | Cross-document reasoning | Recall with an over-reporting penalty on 16 tasks, F1 on one |
| D4 | 51 | Exceptions and distracting evidence | F1 |
| D5 | 51 | Materiality and judgment | F1 |

`grounded-v1` uses finding-level F1 throughout. A report can match at most one planted gap, and the scorer counts each unmatched report once. Matching checks keywords and exact sets of document paths. It cannot assess the truth of a rationale or recognize every legitimate alternative citation. Scores measure agreement with the authored rubric. Compliance practitioners can help by reviewing the [tasks](tasks/) and [contributing examples](docs/authoring.md).

## Development

```bash
python3 -m pip install pytest jsonschema
python3 -m pytest -q
python3 -m trustbench.cli validate --tasks-dir calibration
```

[Schema reference](docs/schema.md) · [Historical task walkthroughs](docs/tasks.md) · [Scoring details](docs/scoring.md)

## License

MIT
