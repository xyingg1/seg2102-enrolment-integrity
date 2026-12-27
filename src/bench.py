"""E1/E2/E6 benchmark harness. Saves per-request latencies (raw logs) and run summaries.
Usage: python bench.py --profile 100k --workloads W1,W2,W3,W4,W5 --ops 5000 --reps 5 --tag e1
"""
import argparse
import json
import os
import time

import numpy as np

from common import ALL_CFGS, mongo_admin, mongo_storage, pg_admin, pg_storage, read_keys, read_trace, setup_mongo, setup_pg
from ops import make_ops

RES = os.path.join(os.path.dirname(__file__), "..", "results")


def reset_w1(cfg):
    if cfg == "P1":
        a = pg_admin("uni_p1")
        a.execute("DELETE FROM enrol.audit_events")
        a.execute("DELETE FROM enrol.enrolments WHERE semester <> '2026S1' AND semester NOT IN ('2025S1','2025S2')")
        a.execute("VACUUM ANALYZE enrol.enrolments")
        a.execute("VACUUM ANALYZE enrol.audit_events")
        a.close()
    else:
        a = mongo_admin()
        db = a[f"uni_{cfg.lower()}"]
        db.audit_events.delete_many({})
        db.enrolments.delete_many({"semester": {"$in": ["2026S2"]}})
        a.close()


def reset_w4(cfg, ids):
    if cfg == "P1":
        a = pg_admin("uni_p1")
        a.execute("UPDATE enrol.enrolments SET status='ACTIVE' WHERE enrolment_id = ANY(%s)", (ids,))
        a.execute("VACUUM ANALYZE enrol.enrolments")
        a.close()
    else:
        a = mongo_admin()
        a[f"uni_{cfg.lower()}"].enrolments.update_many({"enrolment_id": {"$in": ids}}, {"$set": {"status": "ACTIVE"}})
        a.close()


def storage(cfg):
    return pg_storage() if cfg == "P1" else mongo_storage(cfg)


def save_plans(profile, keys, tag):
    d = os.path.join(RES, "plans", tag)
    os.makedirs(d, exist_ok=True)
    sid = keys["W2_student_ids"][0]
    cs = keys["W3_W5_course_semester"][0]
    for cfg in ALL_CFGS:
        out = {}
        if cfg == "P1":
            a = pg_admin("uni_p1")
            q = {
                "W2": ("SELECT * FROM enrol.enrolments WHERE student_id=%s ORDER BY enrolment_id", (sid,)),
                "W3": ("SELECT * FROM enrol.enrolments WHERE course_id=%s AND semester=%s ORDER BY enrolment_id LIMIT 100", (cs["course_id"], cs["semester"])),
                "W5": ("SELECT enrolment_id, student_id, course_id, semester, status FROM enrol.enrolment_report WHERE course_id=%s AND semester=%s ORDER BY enrolment_id LIMIT 100", (cs["course_id"], cs["semester"])),
            }
            for w, (sql, p) in q.items():
                out[w] = "\n".join(r[0] for r in a.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, p).fetchall())
            a.close()
        else:
            a = mongo_admin()
            db = a[f"uni_{cfg.lower()}"]
            out["W2"] = db.enrolments.find({"student_id": sid}).sort("enrolment_id", 1).explain()
            out["W3"] = db.enrolments.find({"course_id": cs["course_id"], "semester": cs["semester"]}).sort("enrolment_id", 1).limit(100).explain()
            coll = "enrolment_report" if cfg == "M2" else "enrolments"
            out["W5"] = db.command("explain", {"find": coll, "filter": {"course_id": cs["course_id"], "semester": cs["semester"]},
                                               "sort": {"enrolment_id": 1}, "limit": 100}, verbosity="executionStats")
            a.close()
        with open(os.path.join(d, f"{cfg}.json"), "w") as f:
            json.dump(out, f, default=str, indent=1)


def plan_summary(tag):
    """Short summary of index use per configuration and workload."""
    d = os.path.join(RES, "plans", tag)
    summ = {}
    for cfg in ALL_CFGS:
        p = json.load(open(os.path.join(d, f"{cfg}.json")))
        for w, v in p.items():
            if cfg == "P1":
                txt = v
                idx = [l.strip() for l in txt.splitlines() if "Index" in l and " on " in l]
                summ[f"{cfg}/{w}"] = idx[0].split("  (")[0] if idx else txt.splitlines()[0]
            else:
                s = json.dumps(v)
                stage = "IXSCAN" if "IXSCAN" in s else ("COLLSCAN" if "COLLSCAN" in s else "?")
                import re
                m = re.search(r'"indexName": "([^"]+)"', s)
                ex = re.search(r'"totalDocsExamined": (\d+)', s)
                summ[f"{cfg}/{w}"] = f"{stage} {m.group(1) if m else ''} docsExamined={ex.group(1) if ex else '?'}"
    return summ


def run_cell(ops, workload, n, keys, trace, rep, offset=0):
    lat = np.empty(n, dtype=np.int64)
    key_idx = np.zeros(n, dtype=np.int32)
    rows = []
    if workload == "W1":
        reqs = trace[offset:offset + n]
    elif workload == "W4":
        reqs = keys["W4_active_enrolment_ids_by_repetition"][f"rep{rep}"][:n]
    clock = time.perf_counter_ns
    t0 = clock()
    for i in range(n):
        if workload == "W1":
            s = clock(); ops.create_enrolment(reqs[i]); lat[i] = clock() - s
        elif workload == "W2":
            k = keys["W2_student_ids"][i % len(keys["W2_student_ids"])]
            s = clock(); r = ops.get_student_enrolments(k); lat[i] = clock() - s
            key_idx[i] = i % len(keys["W2_student_ids"]); rows.append(len(r))
        elif workload == "W3":
            j = i % len(keys["W3_W5_course_semester"]); k = keys["W3_W5_course_semester"][j]
            s = clock(); r = ops.get_course_semester_enrolments(k["course_id"], k["semester"]); lat[i] = clock() - s
            key_idx[i] = j; rows.append(len(r))
        elif workload == "W4":
            s = clock(); ops.update_status(reqs[i], keys.get("W4_new_status", "COMPLETED")); lat[i] = clock() - s
        elif workload == "W5":
            j = i % len(keys["W3_W5_course_semester"]); k = keys["W3_W5_course_semester"][j]
            s = clock(); r = ops.report_enrolments(k["course_id"], k["semester"]); lat[i] = clock() - s
            key_idx[i] = j; rows.append(len(r))
    elapsed = (clock() - t0) / 1e9
    return lat, key_idx, rows, elapsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="100k")
    ap.add_argument("--workloads", default="W1,W2,W3,W4,W5")
    ap.add_argument("--configs", default=",".join(ALL_CFGS))
    ap.add_argument("--ops", type=int, default=5000)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--tag", default="e1")
    ap.add_argument("--skip-setup", action="store_true")
    a = ap.parse_args()
    cfgs = a.configs.split(",")
    keys = read_keys(a.profile)
    trace = read_trace(a.profile)
    outdir = os.path.join(RES, "raw", a.tag)
    os.makedirs(outdir, exist_ok=True)
    meta = {"profile": a.profile, "ops": a.ops, "warmup": a.warmup, "reps": a.reps, "configs": cfgs,
            "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "schedule": [], "storage": {}}
    if not a.skip_setup:
        for cfg in cfgs:
            print("setup", cfg, flush=True)
            setup_pg(a.profile) if cfg == "P1" else setup_mongo(cfg, a.profile)
    for cfg in cfgs:
        meta["storage"][f"{cfg}/seed"] = storage(cfg)
    save_plans(a.profile, keys, a.tag)
    meta["plans"] = plan_summary(a.tag)
    summaries = []
    for w in a.workloads.split(","):
        nops = a.ops if w != "W4" else min(a.ops, len(keys["W4_active_enrolment_ids_by_repetition"]["rep1"]))
        # warm-up per configuration (outside timing); W1 uses the tail of the trace, W4 the warm-up uses W2 reads
        for cfg in cfgs:
            ops = make_ops(cfg)
            if w == "W1":
                run_cell(ops, "W1", a.warmup, keys, trace, 1, offset=len(trace) - a.warmup)
                reset_w1(cfg)
            elif w == "W4":
                run_cell(ops, "W2", a.warmup, keys, trace, 1)
            else:
                run_cell(ops, w, a.warmup, keys, trace, 1)
            ops.close()
        for rep in range(1, a.reps + 1):
            order = cfgs[rep - 1:] + cfgs[:rep - 1]  # rotate configuration order
            meta["schedule"].append({"workload": w, "rep": rep, "order": order})
            for cfg in order:
                ops = make_ops(cfg)
                lat, kidx, rows, el = run_cell(ops, w, nops, keys, trace, rep)
                retries = ops.retries
                ops.close()
                if w == "W1" and rep == a.reps:
                    meta["storage"][f"{cfg}/after_W1"] = storage(cfg)
                if w == "W1":
                    reset_w1(cfg)
                if w == "W4":
                    reset_w4(cfg, keys["W4_active_enrolment_ids_by_repetition"][f"rep{rep}"][:nops])
                np.savez_compressed(os.path.join(outdir, f"{cfg}_{w}_rep{rep}.npz"), lat_ns=lat, key_idx=kidx,
                                    rows=np.array(rows, dtype=np.int32))
                ms = lat / 1e6
                s = {"tag": a.tag, "profile": a.profile, "config": cfg, "workload": w, "rep": rep, "n": int(nops),
                     "median_ms": float(np.median(ms)), "p95_ms": float(np.percentile(ms, 95)),
                     "mean_ms": float(ms.mean()), "throughput": nops / el, "elapsed_s": el, "retries": retries,
                     "rows_mean": float(np.mean(rows)) if rows else None}
                summaries.append(s)
                print(json.dumps(s), flush=True)
    meta["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(outdir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1, default=str)
    with open(os.path.join(outdir, "summary.jsonl"), "w") as f:
        for s in summaries:
            f.write(json.dumps(s) + "\n")


if __name__ == "__main__":
    main()
