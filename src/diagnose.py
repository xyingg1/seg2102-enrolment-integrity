"""Diagnostics for the two results the report could not explain (about 15 minutes).

D1  W3 (M1 slower than M0?): re-run W3 on M0 and M1 alternately for 10 rounds, and split every
    query into server+network time (measured by the driver's command monitor) and client-side time
    (decoding the 100 returned documents in Python).
D2  A4 (why is "no transaction" so slow?): time each step of a create - the two reference lookups,
    the two inserts and the commit - for A0 (full M1), A4 (no transaction) and A5 (no controls).

Usage:   python diagnose.py            Results: results/raw/diag/  (then send the results folder)
"""
import json
import os
import time
from datetime import datetime, timezone

import numpy as np
from pymongo import monitoring
from pymongo.read_concern import ReadConcern


class _Timer(monitoring.CommandListener):
    """Records the driver-measured round trip (server work + network) of the last find."""
    last_us = 0

    def started(self, event):
        pass

    def succeeded(self, event):
        if event.command_name == "find":
            _Timer.last_us = event.duration_micros

    def failed(self, event):
        pass


monitoring.register(_Timer())   # must happen before any client is created

from common import read_keys, read_trace, setup_mongo          # noqa: E402
from ops import MongoOps                                       # noqa: E402
from bench import reset_w1                                     # noqa: E402
from extra_experiments import VARIANTS, AblationOps, build_variant  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "raw", "diag")
PROFILE = "100k"


# ------------------------------------------------------------------ D1: W3
def d1_w3(rounds=10, n=3000, warm=1000):
    keys = read_keys(PROFILE)["W3_W5_course_semester"]
    for cfg in ("M0", "M1"):
        print("setup", cfg, flush=True)
        setup_mongo(cfg, PROFILE)
    rows = []
    for rnd in range(1, rounds + 1):
        order = ("M0", "M1") if rnd % 2 else ("M1", "M0")
        for cfg in order:
            ops = MongoOps(cfg)
            for i in range(warm):
                k = keys[i % len(keys)]; ops.get_course_semester_enrolments(k["course_id"], k["semester"])
            tot = np.empty(n); srv = np.empty(n)
            for i in range(n):
                k = keys[i % len(keys)]
                s = time.perf_counter_ns()
                ops.get_course_semester_enrolments(k["course_id"], k["semester"])
                tot[i] = (time.perf_counter_ns() - s) / 1e6
                srv[i] = _Timer.last_us / 1e3
            ops.close()
            row = {"round": rnd, "config": cfg, "total_med_ms": float(np.median(tot)),
                   "server_net_med_ms": float(np.median(srv)), "client_med_ms": float(np.median(tot - srv))}
            rows.append(row)
            print(json.dumps(row), flush=True)
    return rows


# ------------------------------------------------------------------ D2: A4 step timing
def timed_create(ops, rec, use_txn, ref_check):
    t = {}
    enr = {k: rec[k] for k in ("enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status") if k in rec}
    audit = {"audit_id": rec["audit_id"], "enrolment_id": rec["enrolment_id"], "action": "CREATE",
             "event_time": datetime.now(timezone.utc)}
    clk = time.perf_counter_ns
    if not use_txn:
        a = clk()
        if ref_check:
            ops.db.students.find_one({"student_id": enr["student_id"]}, {"_id": 1})
            ops.db.courses.find_one({"course_id": enr["course_id"]}, {"_id": 1})
        b = clk(); ops.db.enrolments.insert_one(enr)
        c = clk(); ops.db.audit_events.insert_one(audit)
        d = clk()
        t.update(lookups=b - a, insert_enrolment=c - b, insert_audit=d - c, commit=0)
        return t
    with ops.reg_client.start_session() as s:
        a = clk()
        s.start_transaction(read_concern=ReadConcern("snapshot"), write_concern=ops.wc)
        ops.db.students.find_one({"student_id": enr["student_id"]}, {"_id": 1}, session=s)
        ops.db.courses.find_one({"course_id": enr["course_id"]}, {"_id": 1}, session=s)
        b = clk(); ops.db.enrolments.insert_one(enr, session=s)
        c = clk(); ops.db.audit_events.insert_one(audit, session=s)
        d = clk(); s.commit_transaction()
        e = clk()
    t.update(lookups=b - a, insert_enrolment=c - b, insert_audit=d - c, commit=e - d)
    return t


def d2_steps(names=("A0", "A4", "A5"), rounds=3, n=3000, warm=500):
    trace = read_trace(PROFILE)
    for nm in names:
        desc, kv, ku, txn, ref = VARIANTS[nm]
        print("building", nm, desc, flush=True)
        build_variant(nm, kv, ku)
    rows = []
    for rnd in range(1, rounds + 1):
        k = (rnd - 1) % len(names)
        for nm in names[k:] + names[:k]:
            desc, kv, ku, txn, ref = VARIANTS[nm]
            ops = AblationOps(nm, txn, ref)
            for r in trace[-warm:]:
                timed_create(ops, r, txn, ref)
            reset_w1(nm)
            steps = {s: np.empty(n) for s in ("lookups", "insert_enrolment", "insert_audit", "commit", "total")}
            for i in range(n):
                t = timed_create(ops, trace[i], txn, ref)
                for s2, v in t.items():
                    steps[s2][i] = v / 1e6
                steps["total"][i] = sum(t.values()) / 1e6
            ops.close()
            reset_w1(nm)
            row = {"round": rnd, "variant": nm, **{f"{s2}_med_ms": float(np.median(v)) for s2, v in steps.items()}}
            rows.append(row)
            print(json.dumps(row), flush=True)
    return rows


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    w3 = d1_w3()
    json.dump(w3, open(os.path.join(OUT, "d1_w3.json"), "w"), indent=1)
    st = d2_steps()
    json.dump(st, open(os.path.join(OUT, "d2_steps.json"), "w"), indent=1)
    # short summary
    for cfg in ("M0", "M1"):
        r = [x for x in w3 if x["config"] == cfg]
        print(cfg, "W3 total %.3f ms | server+net %.3f | client %.3f" % tuple(
            np.mean([x[k] for x in r]) for k in ("total_med_ms", "server_net_med_ms", "client_med_ms")))
    for nm in ("A0", "A4", "A5"):
        r = [x for x in st if x["variant"] == nm]
        print(nm, " ".join("%s %.3f" % (k.replace("_med_ms", ""), np.mean([x[k] for x in r]))
                           for k in ("lookups_med_ms", "insert_enrolment_med_ms", "insert_audit_med_ms",
                                     "commit_med_ms", "total_med_ms")))
    print("done")
