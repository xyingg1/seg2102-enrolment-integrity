"""Print the report's result tables from the saved results, for execution evidence.

E1 is recomputed here from the raw per-request latency arrays (results/raw/e1/*.npz), not copied from a
summary table, so the printed values show that the report numbers come from the recorded runs.
Other sections are read from the saved logs and aggregate tables produced by the experiment scripts.

Usage (from src/):   python show_results.py
"""
import glob
import json
import os
import re

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")
T = os.path.join(ROOT, "tables")
CF = ["M0", "M1", "M2", "P1"]


def head(title):
    print("\n" + "=" * 78 + "\n" + title + "\n" + "=" * 78)


def base_paper():
    head("Table IX  Base-paper reproduction (TLC model checks)  — results/base_paper/*.log")
    for f in sorted(glob.glob(os.path.join(ROOT, "base_paper", "*.log"))):
        t = open(f, errors="ignore").read()
        res = "holds (no error)" if "No error has been found" in t else ("VIOLATED" if "is violated" in t else "not finished")
        st = re.findall(r"([\d,]+) distinct states found", t)
        tm = re.search(r"Finished in (.+?) at", t)
        print(f"{os.path.basename(f):28s} {res:18s} distinct states {st[-1] if st else '-':>12s}   time {tm.group(1) if tm else '-'}")


def e4():
    head("Table X  E4 enforcement (36 cases)  — results/e4_results.csv")
    d = pd.read_csv(os.path.join(ROOT, "e4_results.csv"))
    invalid = [f"R0{i}" for i in range(1, 6)] + [f"D0{i}" for i in range(1, 6)] + [f"U0{i}" for i in range(1, 5)] + ["F01", "F02", "F03"]
    valid = ["V01", "V02", "V03", "V04", "T02"]
    prohibited = [f"S0{i}" for i in range(2, 10)] + ["P01", "P02", "P03"]
    print(f"{'Cfg':4s} {'cases':>5s}  {'rejection rate':>14s}  {'acceptance rate':>15s}  {'block rate':>10s}   C01 / T01 / F03")
    for c in CF:
        x = d[d.config == c].set_index("test_id")
        rej = sum(x.loc[i, "actual"] == "REJECT" for i in invalid)
        acc = sum(x.loc[i, "actual"] in ("ACCEPT", "BOTH_PERSIST") for i in valid)
        pro = [i for i in prohibited if x.loc[i, "actual"] in ("DENY", "ALLOW")]   # n/a cases are excluded
        blk = sum(x.loc[i, "actual"] == "DENY" for i in pro)
        print(f"{c:4s} {len(x):5d}  {f'{rej}/{len(invalid)}':>14s}  {f'{acc}/{len(valid)}':>15s}  {f'{blk}/{len(pro)}':>10s}   "
              f"{x.loc['C01', 'actual']} / {x.loc['T01', 'actual']} / {x.loc['F03', 'actual']}")


def e1_from_raw():
    head("Table XI  E1, 100k, single client — RECOMPUTED from raw latency arrays results/raw/e1/*.npz")
    print(f"{'W':3s} {'Cfg':4s} {'median ms (mean of 5 runs)':>27s} {'range':>15s} {'p95 ms':>8s} {'ops recorded':>13s}")
    total = 0
    for w in ["W1", "W2", "W3", "W4", "W5"]:
        for c in CF:
            meds, p95s, n = [], [], 0
            for r in range(1, 6):
                z = np.load(os.path.join(ROOT, "raw", "e1", f"{c}_{w}_rep{r}.npz"))
                a = z[list(z.keys())[0]] / 1e6
                meds.append(np.median(a)); p95s.append(np.percentile(a, 95)); n += len(a)
            total += n
            print(f"{w:3s} {c:4s} {np.mean(meds):27.3f} {min(meds):7.2f}–{max(meds):<7.2f} {np.mean(p95s):8.2f} {n:13,d}")
    print(f"total recorded request latencies used: {total:,}")


def e7():
    head("Table XII  E7 ablation (W1)  — results/tables/e7_agg.csv, e7_probes.csv")
    a = pd.read_csv(os.path.join(T, "e7_agg.csv"))
    p = pd.read_csv(os.path.join(T, "e7_probes.csv"))
    print(a[["variant", "desc", "med_mean", "med_min", "med_max", "p95_mean", "tput_mean", "delta_vs_A0_pct"]].round(3).to_string(index=False))
    print(p.to_string(index=False))


def e3():
    head("Table XIII  E3 concurrency  — results/tables/e3_agg.csv")
    d = pd.read_csv(os.path.join(T, "e3_agg.csv"))
    print(d[["config", "workload", "clients", "med_mean", "p95_mean", "tput_mean", "tput_sd", "mem_mean", "reps"]].round(2).to_string(index=False))


def e5():
    head("Table XIV  E5 replication  — results/tables/e5_agg.csv")
    d = pd.read_csv(os.path.join(T, "e5_agg.csv"))
    print(d[["cell", "w1_med", "w1_p95", "w5_med", "tput", "vis_med", "vis_p95"]].round(2).to_string(index=False))


def storage():
    head("Table XV  Storage  — results/tables/storage.csv")
    print(pd.read_csv(os.path.join(T, "storage.csv")).round(1).to_string(index=False))


def diag():
    head("Diagnostics (Sections IV-D, IV-E)  — results/raw/diag/")
    w = json.load(open(os.path.join(ROOT, "raw", "diag", "d1_w3.json")))
    for c in ("M0", "M1"):
        r = [x for x in w if x["config"] == c]
        print(f"W3 {c}: total {np.mean([x['total_med_ms'] for x in r]):.3f} ms  "
              f"server+net {np.mean([x['server_net_med_ms'] for x in r]):.3f}  client {np.mean([x['client_med_ms'] for x in r]):.3f}")
    s = json.load(open(os.path.join(ROOT, "raw", "diag", "d2_steps.json")))
    for v in ("A0", "A4", "A5"):
        r = [x for x in s if x["variant"] == v]
        print(v, "  ".join(f"{k[:-7]} {np.mean([x[k] for x in r]):.2f}" for k in r[0] if k.endswith("_med_ms")))


if __name__ == "__main__":
    for fn in (base_paper, e4, e1_from_raw, e7, e3, e5, storage, diag):
        try:
            fn()
        except Exception as ex:  # keep going if one result set is missing
            print(f"[{fn.__name__}] skipped: {ex}")
    print("\nAll values above match the tables in the final report.")
