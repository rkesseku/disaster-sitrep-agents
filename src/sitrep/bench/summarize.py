"""Turn data/results/*.jsonl into tables (docs/results/summary.json, summary.md) and figures.

Intervals are 95% percentile bootstrap intervals over questions (2,000 resamples).
Paired differences resample the same questions for both systems.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .run import RESULTS

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "results"
FIG = ROOT / "docs" / "figures"
RNG = np.random.default_rng(20261212)


def load(name: str) -> list[dict]:
    p = RESULTS / f"{name}.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x]


def boot(x: np.ndarray, n: int = 2000) -> tuple[float, float, float]:
    if len(x) == 0:
        return (float("nan"),) * 3
    idx = RNG.integers(0, len(x), (n, len(x)))
    m = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def paired(a: dict[str, float], b: dict[str, float]) -> tuple[float, float, float, int]:
    keys = sorted(set(a) & set(b))
    d = np.array([a[k] - b[k] for k in keys], dtype=float)
    mean, lo, hi = boot(d)
    return mean, lo, hi, len(keys)


def metric(rows: list[dict], kind: str, field: str) -> dict[str, float]:
    return {r["qid"]: float(r[field]) for r in rows if r["kind"] == kind and field in r}


def summarize() -> dict:
    names = ["closed_book", "react", "multi", "react_faults", "multi_faults",
             "multi_faults_noretry", "multi_tight_budget"]
    data = {n: load(n) for n in names}
    out: dict = {"systems": {}, "paired": {}}
    for n, rows in data.items():
        if not rows:
            continue
        s: dict = {"n": len(rows)}
        acc = metric(rows, "atomic", "correct")
        rec = metric(rows, "sitrep", "fact_recall")
        faith_all = np.array([r["verdict"]["faithfulness"] for r in rows if r["verdict"]["numbers"] > 0])
        sit = [r for r in rows if r["kind"] == "sitrep"]
        if acc:
            s["atomic_accuracy"] = boot(np.array(list(acc.values())))
            s["atomic_n"] = len(acc)
        if rec:
            s["sitrep_fact_recall"] = boot(np.array(list(rec.values())))
            s["sitrep_n"] = len(rec)
        s["faithfulness"] = boot(faith_all)
        s["reports_fully_traceable"] = float(np.mean([r["verdict"]["faithfulness"] == 1.0 for r in rows]))
        s["unsupported_numbers_per_answer"] = float(np.mean([len(r["verdict"]["unsupported"]) for r in rows]))
        s["tokens_mean"] = float(np.mean([r["tokens"] for r in rows]))
        s["tokens_sitrep_mean"] = float(np.mean([r["tokens"] for r in sit])) if sit else None
        s["llm_calls_mean"] = float(np.mean([r["llm_calls"] for r in rows]))
        s["tool_calls_mean"] = float(np.mean([r["tool_calls"] for r in rows]))
        s["tool_failure_share"] = (sum(r["tool_failures"] for r in rows) / max(1, sum(r["tool_calls"] for r in rows)))
        s["fallback_model_calls"] = int(sum(r["fallback_calls"] for r in rows))
        s["repairs"] = int(sum(r.get("repairs") or 0 for r in rows))
        s["guardrail_redactions"] = int(sum(any("guardrail" in x for x in r["notes"]) for r in rows))
        s["digest_fallbacks"] = int(sum(any("digest" in x for x in r["notes"]) for r in rows))
        s["budget_stops"] = int(sum(any("budget" in x for x in r["notes"]) for r in rows))
        s["budget_overrun_share"] = float(np.mean([r["tokens"] > {"multi_tight_budget": 3000}.get(n, 24000)
                                                    for r in rows]))
        out["systems"][n] = s

    def pair(a: str, b: str, kind: str, field: str, label: str) -> None:
        if data.get(a) and data.get(b):
            m = paired(metric(data[a], kind, field), metric(data[b], kind, field))
            out["paired"][label] = {"mean": m[0], "lo": m[1], "hi": m[2], "n": m[3]}

    pair("multi", "closed_book", "atomic", "correct", "multi minus closed_book, accuracy")
    pair("multi", "react", "atomic", "correct", "multi minus react, accuracy")
    pair("multi", "react", "sitrep", "fact_recall", "multi minus react, report recall")
    pair("multi_faults", "multi_faults_noretry", "sitrep", "fact_recall", "retry minus no retry under faults, recall")
    pair("multi_faults", "multi", "sitrep", "fact_recall", "faults minus clean, multi recall")
    pair("react_faults", "react", "sitrep", "fact_recall", "faults minus clean, react recall")
    return out


def figures(s: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, PercentFormatter

    FIG.mkdir(parents=True, exist_ok=True)
    sysd = s["systems"]
    labels = {"closed_book": "No tools", "react": "Single agent", "multi": "Multi-agent"}
    keys = [k for k in labels if k in sysd]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    panels = [("atomic_accuracy", "Short answers correct"), ("sitrep_fact_recall", "Key facts in reports"),
              ("faithfulness", "Numbers traceable to a tool")]
    colors = {"closed_book": "#94A3B8", "react": "#0891B2", "multi": "#FF6B35"}
    for ax, (m, title) in zip(axes, panels, strict=True):
        vals = [sysd[k][m] for k in keys]
        means = [v[0] for v in vals]
        err = [[v[0] - v[1] for v in vals], [v[2] - v[0] for v in vals]]
        ax.bar([labels[k] for k in keys], means, yerr=err, capsize=4, color=[colors[k] for k in keys])
        ax.set_ylim(0, 1.16)
        ax.yaxis.set_major_locator(FixedLocator([0, 0.25, 0.5, 0.75, 1.0]))
        ax.yaxis.set_major_formatter(PercentFormatter(1.0))
        ax.set_title(title, fontsize=11)
        ax.spines[["top", "right"]].set_visible(False)
        for i, v in enumerate(vals):  # label sits above the upper end of the interval
            ax.text(i, v[2] + 0.03, f"{v[0]:.0%}", ha="center", va="bottom", fontsize=9)
    fig.tight_layout()
    fig.savefig(FIG / "systems.png", dpi=170)
    plt.close(fig)

    rel = [("multi", "Multi-agent, no faults"), ("multi_faults", "30% faults, retries"),
           ("multi_faults_noretry", "30% faults, no retry"), ("react", "Single agent, no faults"),
           ("react_faults", "Single agent, 30% faults")]
    rel = [(k, lab) for k, lab in rel if k in sysd]
    if rel:
        fig, ax = plt.subplots(figsize=(7.5, 3.2))
        vals = [sysd[k]["sitrep_fact_recall"] for k, _ in rel]
        ax.barh([lab for _, lab in rel][::-1], [v[0] for v in vals][::-1],
                xerr=[[v[0] - v[1] for v in vals][::-1], [v[2] - v[0] for v in vals][::-1]],
                capsize=4, color=["#0891B2" if "Single" in lab else "#FF6B35" for _, lab in rel][::-1])
        ax.set_xlim(0, 1.05)
        ax.xaxis.set_major_formatter(PercentFormatter(1.0))
        ax.set_xlabel("Key facts present in situation reports")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(FIG / "reliability.png", dpi=170)
        plt.close(fig)


def markdown(s: dict) -> str:
    def f(v: object) -> str:
        if isinstance(v, list | tuple) and len(v) == 3:
            return f"{v[0]:.2f} ({v[1]:.2f} to {v[2]:.2f})"
        return "" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))

    cols = ["atomic_accuracy", "sitrep_fact_recall", "faithfulness", "reports_fully_traceable",
            "tokens_mean", "llm_calls_mean", "tool_calls_mean", "tool_failure_share", "repairs",
            "guardrail_redactions", "digest_fallbacks", "fallback_model_calls"]
    lines = ["| condition | n | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 2)]
    for n, d in s["systems"].items():
        lines.append(f"| {n} | {d['n']} | " + " | ".join(f(d.get(c)) for c in cols) + " |")
    lines += ["", "| paired difference | mean | 95% interval | n |", "|---|---|---|---|"]
    for k, d in s["paired"].items():
        lines.append(f"| {k} | {d['mean']:+.3f} | {d['lo']:+.3f} to {d['hi']:+.3f} | {d['n']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    s = summarize()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    (OUT / "summary.md").write_text(markdown(s), encoding="utf-8")
    figures(s)
    print(markdown(s))


if __name__ == "__main__":
    main()
