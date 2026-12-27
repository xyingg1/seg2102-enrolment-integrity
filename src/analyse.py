"""Single analysis script: every number and chart in the report comes from here (results/raw -> results/tables, figs)."""
import glob
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import read_keys

ROOT = os.path.join(os.path.dirname(__file__), "..")
RAW = os.path.join(ROOT, "results", "raw")
TAB = os.path.join(ROOT, "results", "tables")
FIG = os.path.join(ROOT, "figs")
os.makedirs(TAB, exist_ok=True)
COL = {"M0": "#2a78d6", "M1": "#eb6834", "M2": "#1baf7a", "P1": "#eda100"}
CFGS = ["M0", "M1", "M2", "P1"]
from matplotlib import font_manager
_AVAILABLE = {f.name for f in font_manager.fontManager.ttflist}
SERIF = next((f for f in ("Times New Roman", "Liberation Serif", "Times", "DejaVu Serif") if f in _AVAILABLE), "serif")
plt.rcParams.update({"font.family": SERIF, "font.size": 8, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#808080", "axes.linewidth": 0.6,
                     "xtick.color": "#404040", "ytick.color": "#404040", "axes.grid": True, "grid.color": "#e6e6e6",
                     "grid.linewidth": 0.5, "axes.axisbelow": True, "legend.frameon": False})


def load(tag):
    p = os.path.join(RAW, tag, "summary.jsonl")
    return pd.DataFrame([json.loads(l) for l in open(p)]) if os.path.exists(p) else None


def agg(df):
    g = df.groupby(["config", "workload"])
    out = g.agg(med_mean=("median_ms", "mean"), med_sd=("median_ms", "std"), med_min=("median_ms", "min"),
                med_max=("median_ms", "max"), p95_mean=("p95_ms", "mean"), p95_sd=("p95_ms", "std"),
                tput_mean=("throughput", "mean"), tput_sd=("throughput", "std"), n=("n", "first"),
                reps=("rep", "count"), retries=("retries", "sum")).reset_index()
    base = out[out.config == "M0"].set_index("workload")
    m1 = out[out.config == "M1"].set_index("workload")
    out["lat_ovh_vs_M0"] = out.apply(lambda r: 100 * (r.med_mean / base.loc[r.workload, "med_mean"] - 1), axis=1)
    out["tput_loss_vs_M0"] = out.apply(lambda r: 100 * (1 - r.tput_mean / base.loc[r.workload, "tput_mean"]), axis=1)
    out["lat_ovh_vs_M1"] = out.apply(lambda r: 100 * (r.med_mean / m1.loc[r.workload, "med_mean"] - 1), axis=1)
    return out


def fig6(a):
    wl = ["W1", "W2", "W3", "W4", "W5"]
    fig, ax = plt.subplots(1, 2, figsize=(7.0, 2.4))
    x = np.arange(len(wl)); w = 0.2
    for i, c in enumerate(CFGS):
        d = a[a.config == c].set_index("workload").loc[wl]
        xs = x + (i - 1.5) * w
        ax[0].bar(xs, d.med_mean, w * 0.9, color=COL[c], label=c,
                  yerr=[d.med_mean - d.med_min, d.med_max - d.med_mean], error_kw={"elinewidth": 0.6, "capsize": 1.5})
        ax[0].scatter(xs, d.p95_mean, marker="_", s=40, color="#202020", linewidths=1.0, zorder=3)
        ax[1].bar(xs, d.tput_mean, w * 0.9, color=COL[c], yerr=d.tput_sd, error_kw={"elinewidth": 0.6, "capsize": 1.5})
    for k in (0, 1):
        ax[k].set_xticks(x); ax[k].set_xticklabels(wl)
    ax[0].set_ylabel("Latency (ms)"); ax[0].set_title("(a) Median latency (bars) and p95 (dash)", fontsize=8)
    ax[1].set_ylabel("Throughput (ops/s)"); ax[1].set_title("(b) Throughput, single client", fontsize=8)
    ax[0].legend(ncol=4, loc="upper right", fontsize=7, handlelength=1)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig6_e1.png"), dpi=300)


def fig7(a10, a100):
    fig, ax = plt.subplots(1, 2, figsize=(3.4, 1.9))
    for k, w in enumerate(["W1", "W5"]):
        for c in CFGS:
            y = [a10[(a10.config == c) & (a10.workload == w)].med_mean.iloc[0],
                 a100[(a100.config == c) & (a100.workload == w)].med_mean.iloc[0]]
            ax[k].plot([10, 100], y, marker="o", ms=3.5, lw=1.4, color=COL[c], label=c)
        ax[k].set_xscale("log"); ax[k].set_xticks([10, 100]); ax[k].set_xticklabels(["10k", "100k"])
        ax[k].set_title(f"{w}", fontsize=8); ax[k].set_ylim(bottom=0)
        ax[k].set_xlabel("Enrolments")
    ax[0].set_ylabel("Median latency (ms)")
    ax[1].legend(fontsize=6.5, loc="center right", handlelength=1)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig7_e2.png"), dpi=300)


def busy_quiet(tag, profile):
    keys = read_keys(profile)["W3_W5_course_semester"]
    sizes = np.array([k["enrolments_in_pair"] for k in keys])
    hi = sizes >= np.percentile(sizes, 90); lo = sizes <= np.percentile(sizes, 10)
    rows = []
    for c in CFGS:
        for w in ("W3", "W5"):
            busy, quiet = [], []
            for f in glob.glob(os.path.join(RAW, tag, f"{c}_{w}_rep*.npz")):
                z = np.load(f)
                lat = z["lat_ns"] / 1e6; ki = z["key_idx"]
                busy.append(np.median(lat[hi[ki]])); quiet.append(np.median(lat[lo[ki]]))
            rows.append({"config": c, "workload": w, "busy_med": np.mean(busy), "quiet_med": np.mean(quiet),
                         "busy_size_min": int(sizes[hi].min()), "quiet_size_max": int(sizes[lo].max())})
    return pd.DataFrame(rows)


def fig8(a100, a6, bq):
    fig, ax = plt.subplots(1, 2, figsize=(3.4, 2.2))
    wl = ["W2", "W3", "W5"]; x = np.arange(len(wl)); w = 0.2
    for i, c in enumerate(CFGS):
        ctrl = a100[a100.config == c].set_index("workload").loc[wl].med_mean
        real = a6[a6.config == c].set_index("workload").loc[wl].med_mean
        ax[0].bar(x + (i - 1.5) * w, 100 * (real / ctrl - 1), w * 0.9, color=COL[c], label=c)
    ax[0].axhline(0, color="#808080", lw=0.6)
    ax[0].set_xticks(x); ax[0].set_xticklabels(wl); ax[0].set_ylabel("r100k vs 100k median (%)")
    ax[0].set_title("(a) r100k vs 100k", fontsize=8)
    xs = np.arange(4)
    for j, (wk, hatch) in enumerate([("W5", None)]):
        d = bq[bq.workload == wk].set_index("config").loc[CFGS]
        ax[1].bar(xs - 0.2, d.quiet_med, 0.38, color=[COL[c] for c in CFGS], alpha=0.45, label="quiet 10%")
        ax[1].bar(xs + 0.2, d.busy_med, 0.38, color=[COL[c] for c in CFGS], label="busy 10%")
    ax[1].set_xticks(xs); ax[1].set_xticklabels(CFGS); ax[1].set_ylabel("W5 median (ms)")
    ax[1].set_title("(b) W5 by pair size", fontsize=8)
    h, l = ax[0].get_legend_handles_labels()
    fig.legend(h, l, ncol=4, fontsize=6.5, loc="lower center", handlelength=0.9, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(os.path.join(FIG, "fig8_e6.png"), dpi=300)


def e5():
    df = load("e5")
    if df is None:
        return None
    g = df.groupby(["cell", "deployment", "write_concern", "read_route"]).agg(
        w1_med=("w1_median", "mean"), w1_sd=("w1_median", "std"), w1_p95=("w1_p95", "mean"),
        w5_med=("w5_median", "mean"), w5_sd=("w5_median", "std"), w5_p95=("w5_p95", "mean"),
        tput=("throughput", "mean"), tput_sd=("throughput", "std"), errors=("errors", "sum"),
        vis_med=("vis_median", "mean"), vis_p95=("vis_p95", "mean"), vis_n=("vis_samples", "sum"),
        vis_to=("vis_timeouts", "sum"), reps=("rep", "count")).reset_index()
    order = ["1-member_wmajority_primary", "3-member_w1_primary", "3-member_wmajority_primary", "3-member_wmajority_secondary"]
    g = g.set_index("cell").loc[[o for o in order if o in g.cell.values]].reset_index()
    labels = ["1n\nmaj", "3n\nw:1", "3n\nmaj", "3n maj\nsec rd"]
    fig, ax = plt.subplots(1, 2, figsize=(3.4, 2.0))
    x = np.arange(len(g))
    ax[0].bar(x - 0.2, g.w1_med, 0.38, color=COL["M1"], yerr=g.w1_sd, error_kw={"elinewidth": 0.6, "capsize": 1.5}, label="W1 create")
    ax[0].bar(x + 0.2, g.w5_med, 0.38, color=COL["M2"], yerr=g.w5_sd, error_kw={"elinewidth": 0.6, "capsize": 1.5}, label="W5 report")
    ax[0].set_xticks(x); ax[0].set_xticklabels(labels[:len(g)], fontsize=6.5); ax[0].set_ylabel("Median latency (ms)")
    ax[0].legend(fontsize=6, handlelength=0.8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, borderaxespad=0.2)
    ax[1].bar(x, g.tput, 0.6, color=COL["M0"], yerr=g.tput_sd, error_kw={"elinewidth": 0.6, "capsize": 1.5})
    ax[1].set_xticks(x); ax[1].set_xticklabels(labels[:len(g)], fontsize=6.5); ax[1].set_ylabel("Throughput (req/s)")
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "fig9_e5.png"), dpi=300)
    return g


def main():
    out = {}
    e1 = load("e1")
    a100 = agg(e1); a100.to_csv(os.path.join(TAB, "e1_agg.csv"), index=False); out["e1"] = a100
    fig6(a100)
    e2 = load("e2_10k")
    if e2 is not None:
        a10 = agg(e2); a10.to_csv(os.path.join(TAB, "e2_10k_agg.csv"), index=False); out["e2"] = a10
        fig7(a10, a100)
    e6 = load("e6")
    if e6 is not None:
        a6 = agg(e6); a6.to_csv(os.path.join(TAB, "e6_agg.csv"), index=False); out["e6"] = a6
        bq = busy_quiet("e6", "r100k"); bq.to_csv(os.path.join(TAB, "e6_busy_quiet.csv"), index=False)
        bq1 = busy_quiet("e1", "100k"); bq1.to_csv(os.path.join(TAB, "e1_busy_quiet.csv"), index=False)
        fig8(a100, a6, bq)
    g = e5()
    if g is not None:
        g.to_csv(os.path.join(TAB, "e5_agg.csv"), index=False)
    meta = json.load(open(os.path.join(RAW, "e1", "meta.json")))
    st = []
    for c in CFGS:
        for phase in ("seed", "after_W1"):
            s = meta["storage"].get(f"{c}/{phase}")
            if s:
                st.append({"config": c, "phase": phase, "data_MB": sum(v["data"] for v in s.values()) / 1e6,
                           "storage_MB": sum(v["storage"] for v in s.values()) / 1e6,
                           "index_MB": sum(v["index"] for v in s.values()) / 1e6,
                           "enr_index_MB": s["enrolments"]["index"] / 1e6})
    pd.DataFrame(st).to_csv(os.path.join(TAB, "storage.csv"), index=False)
    print(pd.DataFrame(st).round(2).to_string())
    for k, v in out.items():
        print(k); print(v.round(3).to_string())
    if g is not None:
        print(g.round(3).to_string())
    print(json.dumps(meta["plans"], indent=0))


if __name__ == "__main__":
    main()
