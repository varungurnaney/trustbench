# How scoring rules shape TrustBench rankings

This directory reproduces the comparison of six language models on 152 shared security compliance tasks. It also tests how the graders handle indentation, citations and keyword lists. All tests use archived responses or programmatically constructed inputs. No API keys or model calls are needed.

## Reproduce the results

Start in this directory in a full clone of the TrustBench repository. Use a separate worktree for the [benchmark snapshot](https://github.com/varungurnaney/trustbench/tree/d7d2a9568cf5272fb0ba1ff23e7c44d14090a66c). The script checks its revision, verifies the archived scores and compares the six-model leaderboard with the saved comparison. Run Python with assertions enabled. Tested with Python 3.12.

```sh
git worktree add --detach ./benchmark d7d2a9568cf5272fb0ba1ff23e7c44d14090a66c
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python replay.py benchmark > results.txt
```

The replay overwrites the generated files in this directory. To repeat it with the same setup, run only the last command.

## Outputs

- [panel.csv](panel.csv) contains one row per model and shared task. Scores and recall are fractions. Reports and flags are counts. Repeated runs are averaged.
- [diagnostics.csv](diagnostics.csv) contains four controlled tests per task. The test inputs come from the answer key.
- [results.txt](results.txt) reports coverage, summary statistics, paired resampling, calibration checks and grader diagnostics. The two calibration cases are ordered clean, then expired.
- [breakdown.tex](breakdown.tex) contains the appendix table. The script also generates the figures in `indentation.pdf` and `levels.pdf`.

The archive lacks prompt fingerprints, so the replay cannot reconstruct the original model requests. The tests measure scorer behavior. Auditors have not independently validated these scores.

The code uses the repository's MIT license.
