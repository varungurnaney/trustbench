"""Recompute TrustBench paper results locally. Usage: python replay.py PATH_TO_CHECKOUT"""

import json, sys, csv, subprocess
from pathlib import Path
from collections import defaultdict, Counter
from statistics import mean
import numpy as np

root = Path(sys.argv[1]).resolve()
out = Path(__file__).resolve().parent
commit = "d7d2a9568cf5272fb0ba1ff23e7c44d14090a66c"
assert (
    subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    == commit
)
sys.path.insert(0, str(root))
from trustbench.loader import load_all_tasks
from trustbench.scorer import score_response
from trustbench.grounded import score_grounded
from trustbench.reporter import generate_leaderboard, load_all_results

models = [
    "claude-sonnet-4-6",
    "gpt-5.5",
    "claude-opus-4-7",
    "claude-haiku-4-5-20251001",
    "gpt-4.1",
    "gpt-4o",
]
names = ["Sonnet 4.6", "GPT-5.5", "Opus 4.7", "Haiku 4.5", "GPT-4.1", "GPT-4o"]
tasks = {t.id: t for t in load_all_tasks(str(root / "tasks"))}
table = generate_leaderboard(str(root / "tasks"), models, "legacy")
assert table.strip() == (root / "docs/comparison.md").read_text().strip()
print(table.split("### Difficulty")[0])
for d in range(1, 6):
    a = [t for t in tasks.values() if t.difficulty == d]
    print(
        "level, tasks, files, noise, gaps, traps, multi-source gaps",
        d,
        len(a),
        sum(len(t.evidence_files) for t in a),
        sum(len(t.noise_files) for t in a),
        *(
            sum(f.type == k for t in a for f in t.findings)
            for k in ["gap", "red_herring"]
        ),
        sum(
            f.type == "gap" and len(set(f.evidence_sources)) > 1
            for t in a
            for f in t.findings
        ),
    )
print(
    "tasks with decoys",
    sum(any(f.type == "red_herring" for f in t.findings) for t in tasks.values()),
)
print("controls", Counter(t.control for t in tasks.values()))
print(
    "file labels",
    Counter(
        x["type"] for t in tasks.values() for x in t.evidence_files + t.noise_files
    ),
)
print(
    "gap counts",
    Counter(sum(f.type == "gap" for f in t.findings) for t in tasks.values()),
)
by = defaultdict(list)
archive = load_all_results(str(root / "tasks"))
for r in archive:
    if r["model"] in models:
        by[r["model"], Path(r["_file"]).parent.parent.name].append(r)
ids = sorted(t for t in tasks if all((m, t) in by for m in models))
print(
    len(archive),
    len(by),
    len(ids),
    "repeats",
    [(k, len(v)) for k, v in by.items() if len(v) > 1],
)
print("excluded", set(tasks) - set(ids))
rows = []
raw = Counter()
for m in models:
    for tid in ids:
        t = tasks[tid]
        batch = by[m, tid]
        vals = []
        for r in batch:
            s = r["score"]
            shifted = score_response(t, " " + r["raw_response"].replace("\n", "\n "), m)
            assert (
                shifted.gaps_detected == s["gaps_detected"]
                and shifted.red_herrings_flagged == s["red_herrings_flagged"]
            )
            assert [
                (f.finding_id, f.detected, f.correctly_dismissed)
                for f in shifted.finding_results
            ] == [
                (f["finding_id"], f["detected"], f["correctly_dismissed"])
                for f in s["finding_results"]
            ]
            assert shifted.model_findings_count == 1
            raw["replayed"] += 1
            raw["changed"] += int(abs(s["score"] - shifted.score) > 1e-10)
            raw["changed_counts"] += int(s["model_findings_count"] > 1)
            raw["changed_f1"] += int(
                s["scoring_method"] == "f1" and abs(s["score"] - shifted.score) > 1e-10
            )
            vals.append(
                [
                    s["score"],
                    s["recall"],
                    s["f1"],
                    s["model_findings_count"],
                    shifted.score,
                    s["red_herrings_flagged"],
                ]
            )
        base = dict(
            model=m, task=tid, control=t.control, level=t.difficulty, runs=len(batch)
        )
        base.update(
            zip(
                ["score", "recall", "legacy_f1", "reports", "indented", "flags"],
                np.mean(vals, axis=0),
            )
        )
        rows.append(base)
print(raw)
assert len(by) == 917 and len(ids) == 152 and len(rows) == 912
assert raw["replayed"] == 915 and raw["changed"] == 612
assert raw["changed_counts"] == 913 and raw["changed_f1"] == 568
with (out / "panel.csv").open("w", newline="") as file:
    w = csv.DictWriter(file, fieldnames=rows[0])
    w.writeheader()
    w.writerows(rows)
x = np.array(
    [
        [
            r[key]
            for key in ["score", "recall", "legacy_f1", "reports", "indented", "flags"]
        ]
        for r in rows
    ]
).reshape(6, len(ids), 6)
levels = np.array([tasks[t].difficulty for t in ids])
print("score recall uniform-F1 reports indented flags")
print(np.round(x.mean(1), 5))
for d in range(1, 6):
    print(
        "D",
        d,
        "all-model, per-model",
        np.round(x[:, levels == d].mean((0, 1)), 4),
        np.round(x[:, levels == d, 0].mean(1), 5),
    )
print("by model, D4/D5 recall, reports, flags")
print(np.round(x[:, levels >= 4].mean(1), 4))
print("by control")
ctrl = sorted({tasks[t].control for t in ids})
groups = [np.array([tasks[t].control == c for t in ids]) for c in ctrl]
for c, mask in zip(ctrl, groups):
    print(c, mask.sum(), round(x[:, mask, 0].mean(), 5))
# Resample the same whole controls across every model, retaining task weighting.
sums = np.array([x[:, mask, 0].sum(axis=1) for mask in groups])
sizes = np.array([mask.sum() for mask in groups])
draw = np.random.default_rng(2027).integers(0, len(ctrl), size=(10000, len(ctrl)))
boot = sums[draw].sum(1) / sizes[draw].sum(1)[:, None]
ci = np.percentile(boot, [2.5, 97.5], axis=0)
print("control bootstrap", ci)
for a, b in [(0, 1), (1, 2), (0, 2)]:
    print(
        "diff",
        a,
        b,
        np.percentile(boot[:, a] - boot[:, b], [2.5, 97.5]),
        "win tie loss",
        Counter(np.sign(np.round(x[a, :, 0] - x[b, :, 0], 10))),
    )
print("drop disputed item", x[:, np.array(ids) != "cc6.1-4-001", 0].mean(1))
print("grand delta", x[:, :, 4].mean() - x[:, :, 0].mean())


# Score constructed responses, with no calls to a model.
def score(t, items, indent=None):
    return score_grounded(
        t, json.dumps({"findings": items}, indent=indent), "fixture"
    ).score


tests = defaultdict(list)
for t in tasks.values():
    gaps = [f for f in t.findings if f.type == "gap"]
    gold = [
        dict(
            title=f.title,
            reason=f.expected_reasoning,
            severity=f.severity,
            evidence=f.evidence_sources,
        )
        for f in gaps
    ]
    keys = [
        dict(
            title="Finding",
            reason=" | ".join(f.required_keywords),
            severity="low",
            evidence=f.evidence_sources,
        )
        for f in gaps
    ]
    for label, items in [
        ("authored", gold),
        ("keywords", keys),
        ("missing source", [dict(z, evidence=z["evidence"][1:]) for z in keys]),
        ("duplicated", keys + keys),
    ]:
        tests[label].append(score(t, items))
        assert score(t, items) == score(t, items, indent=2)
for label, vals in tests.items():
    print(label, round(mean(vals), 6), Counter(vals).most_common(4))
for t in load_all_tasks(str(root / "calibration")):
    print(
        t.id,
        [
            score_grounded(
                t, (root / "examples" / f"{label}.json").read_text(), "fixture"
            ).score
            for label in ["clean", "expired"]
        ],
    )
missed = 0
for t in tasks.values():
    gaps = [f for f in t.findings if f.type == "gap"]
    gold = [
        dict(
            title=f.title,
            reason=f.expected_reasoning,
            severity=f.severity,
            evidence=f.evidence_sources,
        )
        for f in gaps
    ]
    keys = [
        dict(
            title="Finding",
            reason=" | ".join(f.required_keywords),
            severity="low",
            evidence=f.evidence_sources[1:],
        )
        for f in gaps
    ]
    s = score_grounded(t, json.dumps(dict(findings=gold)), "fixture")
    missed += s.gaps_total - s.gaps_detected
    if s.gaps_total > s.gaps_detected and missed <= 3:
        for f in gaps:
            if f.id not in s.matches:
                print("unmatched example", t.id, f.id, f.title)
    k = score_grounded(t, json.dumps(dict(findings=keys)), "fixture")
    if k.score:
        print("crossmatch", t.id, k.matches, [f.id for f in gaps])
print("unmatched", missed, "original and shifted", x[:, :, 0].mean(), x[:, :, 4].mean())
print(
    "dates",
    min(r["timestamp"] for b in by.values() for r in b),
    max(r["timestamp"] for b in by.values() for r in b),
)

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.size": 8, "pdf.fonttype": 42, "font.family": "DejaVu Sans"})
ink = "#142f46"
teal = "#037b75"
rust = "#af4a21"
fig, ax = plt.subplots(figsize=(3.31, 2.05))
a, b = 100 * x[:, :, 0].mean(1), 100 * x[:, :, 4].mean(1)
y = np.arange(len(a))[::-1]
ax.hlines(y, a, b, color="#b5c7cf", lw=1.6)
ax.scatter(a, y, color=ink, s=19, marker="o", zorder=3, label="Archived")
ax.scatter(b, y, color=rust, s=21, marker="D", zorder=3, label="Indented")
for i, j, k in zip(a, b, y):
    ax.text(i - 3.3, k, f"{i:.1f}", ha="right", va="center", color=ink, fontsize=7)
    ax.text(j + 3.3, k, f"{j:.1f}", ha="left", va="center", color=rust, fontsize=7)
ax.set_yticks(y, names)
ax.set_xticks([30, 50, 70, 90])
ax.set_xlim(23, 110)
ax.set_ylim(-0.5, 5.5)
ax.set_xlabel("Mean legacy score (%)", labelpad=2)
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=2)
ax.grid(axis="x", lw=0.4, color="#dce3e7")
ax.set_axisbelow(True)
ax.legend(
    loc="lower center",
    bbox_to_anchor=(0.46, 0.965),
    ncol=2,
    frameon=False,
    handlelength=1,
    columnspacing=1.6,
)
fig.subplots_adjust(left=0.235, bottom=0.205, top=0.85, right=0.995)
fig.savefig(out / "indentation.pdf", metadata={"CreationDate": None})
plt.close(fig)
fig, ax = plt.subplots(figsize=(3.31, 1.99))
grid = np.array([x[:, levels == d].mean((0, 1)) for d in range(1, 6)]) * 100
for j, label, col, m in [(1, "Gap recall", teal, "o"), (0, "Legacy score", ink, "s")]:
    ax.plot(
        range(1, 6),
        grid[:, j],
        color=col,
        lw=1.4,
        marker=m,
        label=label,
        markersize=4.5,
        markerfacecolor="white" if j else col,
    )
    for i, u in enumerate(grid[:, j]):
        if i < 2 and j == 0:
            continue
        ax.text(
            i + 1,
            u + (5.25 if j else -6.8),
            f"{u:.1f}",
            ha="center",
            va="center",
            color=col,
            fontsize=7,
        )
ax.set_xticks(range(1, 6), [f"D{d}" for d in range(1, 6)])
ax.set_xlim(0.67, 5.33)
ax.set_ylim(35, 100)
ax.set_yticks([40, 60, 80, 100], ["40%", "60%", "80%", "100%"])
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=3)
ax.grid(axis="y", lw=0.4, color="#dce3e7")
ax.set_axisbelow(True)
ax.legend(
    loc="lower center",
    bbox_to_anchor=(0.5, 1),
    ncol=2,
    frameon=False,
    handlelength=1.7,
    columnspacing=1.4,
)
fig.subplots_adjust(left=0.14, bottom=0.13, top=0.81, right=0.99)
fig.savefig(out / "levels.pdf", metadata={"CreationDate": None})

with (out / "diagnostics.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["task", *tests.keys()])
    w.writerows(zip(tasks, *tests.values()))
with (out / "breakdown.tex").open("w") as f:
    for label, mask in [(f"D{d}", levels == d) for d in range(1, 6)] + list(
        zip(ctrl, groups)
    ):
        if label == "A1.2":
            print(r"\midrule", file=f)
        print(
            label,
            "&",
            mask.sum(),
            "&",
            " & ".join(f"{score:.1f}" for score in x[:, mask, 0].mean(1) * 100),
            r"\\",
            file=f,
        )
