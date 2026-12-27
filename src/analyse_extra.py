"""Analysis for E3 (concurrency + resources) and E7 (ablation). Writes results/tables/e3_agg.csv, e7_agg.csv,
e7_probes.csv and figs/fig11_e3.png, figs/fig12_e7.png."""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import analyse  # noqa: F401  (applies the shared chart style)
from analyse import COL, FIG, RAW, TAB

CFGS = ["M0", "M1", "M2", "P1"]


def e7():
    p = os.path.join(RAW, "e7", "summary.jsonl")
    if not os.path.exists(p):
        return
    df = pd.DataFrame([json.loads(l) for l in open(p)])
    g = df.groupby(["variant", "desc"]).agg(med_mean=("median_ms", "mean"), med_sd=("median_ms", "std"),
                                            med_min=("median_ms", "min"), med_max=("median_ms", "max"),
                                            p95_mean=("p95_ms", "mean"), tput_mean=("throughput", "mean"),
                                            tput_sd=("throughput", "std"), reps=("rep", "count")).reset_index()
    full = g.set_index("variant").loc["A0", "med_mean"]
    g["delta_vs_A0_pct"] = 100 * (g.med_mean / full - 1)
    g.to_csv(os.path.join(TAB, "e7_agg.csv"), index=False)
    meta = json.load(open(os.path.join(RAW, "e7", "meta.json")))
    pr = pd.DataFrame([{"variant": k, **v} for k, v in meta["probes"].items()])
    pr.to_csv(os.path.join(TAB, "e7_probes.csv"), index=False)
    print(g.round(3).to_string()); print(pr.to_string())
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    x = np.arange(len(g))
    ax.bar(x, g.med_mean, 0.6, color=[COL["M1"]] + [COL["M0"]] * (len(g) - 2) + ["#9aa5b1"],
           yerr=[g.med_mean - g.med_min, g.med_max - g.med_mean], error_kw={"elinewidth": 0.6, "capsize": 1.5})
    ax.set_xticks(x); ax.set_xticklabels(["Full", "−valid.", "−unique", "−ref", "−txn", "none"], fontsize=6.5)
    ax.set_ylabel("W1 median latency (ms)")
    fig.tight_layout(); fig.savefig(os.path.join(FIG, "fig12_e7.png"), dpi=300)


def e3():
    p = os.path.join(RAW, "e3", "summary.jsonl")
    if not os.path.exists(p):
        return
    df = pd.DataFrame([json.loads(l) for l in open(p)])
    g = df.groupby(["config", "workload", "clients"]).agg(
        med_mean=("median_ms", "mean"), p95_mean=("p95_ms", "mean"), tput_mean=("throughput", "mean"),
        tput_sd=("throughput", "std"), cpu_mean=("cpu_pct", "mean"), mem_mean=("mem_mib", "mean"),
        reps=("rep", "count")).reset_index()
    g.to_csv(os.path.join(TAB, "e3_agg.csv"), index=False)
    print(g.round(2).to_string())
    fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.3))
    for k, w in enumerate(["W1", "W5"]):
        for c in CFGS:
            d = g[(g.config == c) & (g.workload == w)].sort_values("clients")
            ax[k].errorbar(d.clients, d.tput_mean, yerr=d.tput_sd, marker="o", ms=3.5, lw=1.4, capsize=1.5,
                           color=COL[c], label=c)
        ax[k].set_xscale("log", base=2); ax[k].set_xticks(sorted(g.clients.unique()))
        ax[k].set_xticklabels([str(int(v)) for v in sorted(g.clients.unique())])
        ax[k].set_xlabel("Concurrent clients"); ax[k].set_ylabel("Throughput (ops/s)")
        ax[k].set_title(f"({'ab'[k]}) {w} {'create' if w == 'W1' else 'report'}", fontsize=8)
    ax[0].legend(ncol=4, fontsize=6.5, loc="upper left", handlelength=1)
    fig.tight_layout(); fig.savefig(os.path.join(FIG, "fig11_e3.png"), dpi=300)


if __name__ == "__main__":
    e7()
    e3()
