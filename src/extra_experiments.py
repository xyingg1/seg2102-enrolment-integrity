"""Extra experiments requested by the assignment tips.

E7  Ablation: remove one integrity component at a time from M1 and measure (a) W1 create latency and
    (b) which protection is lost (one correctness probe per component).
E3  Concurrency scalability: W1 and W5 with 1, 2, 4 and 8 client threads on M0, M1, M2 and P1.
    While E3 runs, `docker stats` is sampled to record CPU and memory of the database containers.

Usage:  python extra_experiments.py            (both, ~25-35 min)
        python extra_experiments.py --only e7  /  --only e3
Results: results/raw/e7/, results/raw/e3/  -> run analyse_extra.py afterwards.
"""
import argparse
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone

import numpy as np
from pymongo.errors import OperationFailure, ConnectionFailure
from pymongo.read_concern import ReadConcern

from common import mongo_admin, read_keys, read_trace, setup_mongo, setup_pg
from ops import InjectedFailure, MongoOps, ReferenceViolation, classify_mongo, make_ops
from bench import reset_w1

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "raw")
PROFILE = "100k"

# ------------------------------------------------------------------ E7 ablation
VARIANTS = {
    # name: (description, keep_validator, keep_unique, use_txn, ref_check)
    "A0": ("M1 complete", True, True, True, True),
    "A1": ("without validator", False, True, True, True),
    "A2": ("without unique business indexes", True, False, True, True),
    "A3": ("without reference check", True, True, True, False),
    "A4": ("without transaction (two separate writes)", True, True, False, True),
    "A5": ("no integrity controls (= M0 behaviour)", False, False, False, False),
}


class AblationOps(MongoOps):
    def __init__(self, cfg, use_txn, ref_check):
        super().__init__(cfg)
        self.strict = True
        self.use_txn, self.ref_check = use_txn, ref_check

    def create_enrolment(self, rec, inject_failure=False):
        enr = {k: rec[k] for k in ("enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status") if k in rec}
        audit = {"audit_id": rec["audit_id"], "enrolment_id": rec["enrolment_id"], "action": "CREATE",
                 "event_time": datetime.now(timezone.utc)}
        if not self.use_txn:
            if self.ref_check:
                if self.db.students.find_one({"student_id": enr["student_id"]}, {"_id": 1}) is None:
                    raise ReferenceViolation("student")
                if self.db.courses.find_one({"course_id": enr["course_id"]}, {"_id": 1}) is None:
                    raise ReferenceViolation("course")
            self.db.enrolments.insert_one(enr)
            if inject_failure:
                raise InjectedFailure()
            self.db.audit_events.insert_one(audit)
            return
        for attempt in range(4):
            with self.reg_client.start_session() as s:
                try:
                    s.start_transaction(read_concern=ReadConcern("snapshot"), write_concern=self.wc)
                    if self.ref_check:
                        if self.db.students.find_one({"student_id": enr["student_id"]}, {"_id": 1}, session=s) is None:
                            raise ReferenceViolation("student")
                        if self.db.courses.find_one({"course_id": enr["course_id"]}, {"_id": 1}, session=s) is None:
                            raise ReferenceViolation("course")
                    self.db.enrolments.insert_one(dict(enr), session=s)
                    if inject_failure:
                        raise InjectedFailure()
                    self.db.audit_events.insert_one(dict(audit), session=s)
                    s.commit_transaction()
                    return
                except (OperationFailure, ConnectionFailure) as e:
                    if s.in_transaction:
                        s.abort_transaction()
                    if e.has_error_label("TransientTransactionError") and attempt < 3:
                        continue
                    raise
                except Exception:
                    if s.in_transaction:
                        s.abort_transaction()
                    raise


def build_variant(name, keep_validator, keep_unique):
    setup_mongo(name, PROFILE, strict=True)
    db = mongo_admin()[f"uni_{name.lower()}"]
    if not keep_validator:
        for c in ("students", "courses", "enrolments", "audit_events"):
            db.command("collMod", c, validator={}, validationLevel="off")
    if not keep_unique:
        for c, idx in (("enrolments", "uniq_student_course_sem"), ("audit_events", "uniq_audit_enrolment"),
                       ("audit_events", "uniq_audit_id"), ("enrolments", "enrolment_id")):
            db[c].drop_index(idx)
        db.enrolments.create_index("enrolment_id", name="enrolment_id")


def probe(ops, name):
    """One correctness probe per component: does this variant still block each kind of bad write?"""
    out = {}
    base = {"student_id": "S0000016", "course_id": "C00057", "semester": "2027S1", "status": "ACTIVE",
            "enrolment_date": datetime(2027, 1, 15, tzinfo=timezone.utc)}

    def attempt(rec, **kw):
        try:
            ops.create_enrolment(rec, **kw)
            return "ACCEPT"
        except Exception as e:  # noqa
            return "REJECT:" + classify_mongo(e)
    out["invalid_status"] = attempt(dict(base, enrolment_id="E9A0001", audit_id="A9A0001", status="PENDING"))
    attempt(dict(base, enrolment_id="E9A0002", audit_id="A9A0002", course_id="C00058"))
    out["duplicate_key"] = attempt(dict(base, enrolment_id="E9A0003", audit_id="A9A0003", course_id="C00058"))
    out["missing_student"] = attempt(dict(base, enrolment_id="E9A0004", audit_id="A9A0004", student_id="S9999999"))
    attempt(dict(base, enrolment_id="E9A0005", audit_id="A9A0005", course_id="C00059"), inject_failure=True)
    db = mongo_admin()[f"uni_{name.lower()}"]
    n_e = db.enrolments.count_documents({"enrolment_id": "E9A0005"})
    n_a = db.audit_events.count_documents({"enrolment_id": "E9A0005"})
    out["atomicity"] = "ROLLED_BACK" if (n_e, n_a) == (0, 0) else f"PARTIAL(enr={n_e},aud={n_a})"
    db.enrolments.delete_many({"enrolment_id": {"$regex": "^E9A"}})
    db.audit_events.delete_many({"enrolment_id": {"$regex": "^E9A"}})
    return out


def run_e7(ops_n, reps, warmup):
    outdir = os.path.join(RES, "e7")
    os.makedirs(outdir, exist_ok=True)
    trace = read_trace(PROFILE)
    summ, probes = [], {}
    for name, (desc, kv, ku, txn, ref) in VARIANTS.items():
        print("building", name, desc, flush=True)
        build_variant(name, kv, ku)
    for name, (desc, kv, ku, txn, ref) in VARIANTS.items():
        ops = AblationOps(name, txn, ref)
        probes[name] = probe(ops, name)
        for r in trace[-warmup:]:
            ops.create_enrolment(r)
        ops.close()
        reset_w1(name)
        print(name, probes[name], flush=True)
    names = list(VARIANTS)
    for rep in range(1, reps + 1):
        k = (rep - 1) % len(names)
        for name in names[k:] + names[:k]:
            desc, kv, ku, txn, ref = VARIANTS[name]
            ops = AblationOps(name, txn, ref)
            lat = np.empty(ops_n, dtype=np.int64)
            t0 = time.perf_counter()
            for i in range(ops_n):
                s = time.perf_counter_ns(); ops.create_enrolment(trace[i]); lat[i] = time.perf_counter_ns() - s
            el = time.perf_counter() - t0
            ops.close()
            reset_w1(name)
            ms = lat / 1e6
            row = {"variant": name, "desc": desc, "rep": rep, "median_ms": float(np.median(ms)),
                   "p95_ms": float(np.percentile(ms, 95)), "mean_ms": float(ms.mean()), "throughput": ops_n / el}
            summ.append(row)
            np.savez_compressed(os.path.join(outdir, f"{name}_rep{rep}.npz"), lat_ns=lat)
            print(json.dumps(row), flush=True)
    with open(os.path.join(outdir, "summary.jsonl"), "w") as f:
        for r in summ:
            f.write(json.dumps(r) + "\n")
    json.dump({"variants": VARIANTS, "probes": probes, "ops": ops_n, "reps": reps}, open(os.path.join(outdir, "meta.json"), "w"), indent=1)


# ------------------------------------------------------------------ E3 concurrency + resources
class DockerStats(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.samples, self.stop = [], threading.Event()
        self.ok = shutil.which("docker") is not None

    def run(self):
        while self.ok and not self.stop.is_set():
            try:
                out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}},{{.CPUPerc}},{{.MemUsage}}"],
                                     capture_output=True, text=True, timeout=10).stdout
                for line in out.strip().splitlines():
                    n, cpu, mem = line.split(",", 2)
                    used = mem.split("/")[0].strip()
                    mib = float(used[:-3]) * (1024 if used.endswith("GiB") else 1) if used[-3:] in ("MiB", "GiB") else float("nan")
                    self.samples.append({"name": n, "cpu": float(cpu.rstrip("%")), "mem_mib": mib})
            except Exception:  # noqa
                self.ok = False


def run_threads(cfg, workload, clients, n, keys, trace):
    lock = threading.Lock()
    state = {"i": 0}
    lats = []

    def worker():
        ops = make_ops(cfg)
        mine = []
        while True:
            with lock:
                if state["i"] >= n:
                    break
                i = state["i"]; state["i"] += 1
            if workload == "W1":
                s = time.perf_counter_ns(); ops.create_enrolment(trace[i]); mine.append(time.perf_counter_ns() - s)
            else:
                k = keys["W3_W5_course_semester"][i % 100]
                s = time.perf_counter_ns(); ops.report_enrolments(k["course_id"], k["semester"]); mine.append(time.perf_counter_ns() - s)
        ops.close()
        with lock:
            lats.extend(mine)
    th = [threading.Thread(target=worker) for _ in range(clients)]
    t0 = time.perf_counter()
    [t.start() for t in th]
    [t.join() for t in th]
    return np.array(lats), time.perf_counter() - t0


def run_e3(ops_n, reps, levels):
    outdir = os.path.join(RES, "e3")
    os.makedirs(outdir, exist_ok=True)
    keys, trace = read_keys(PROFILE), read_trace(PROFILE)
    cfgs = ["M0", "M1", "M2", "P1"]
    for c in cfgs:
        print("setup", c, flush=True)
        setup_pg(PROFILE) if c == "P1" else setup_mongo(c, PROFILE)
    summ = []
    for w in ("W1", "W5"):
        for c in cfgs:  # warm-up
            run_threads(c, w, 2, 1000, keys, trace[-1000:] if w == "W1" else trace)
            if w == "W1":
                reset_w1(c)
        for rep in range(1, reps + 1):
            for clients in levels:
                k = (rep - 1) % len(cfgs)
                for c in cfgs[k:] + cfgs[:k]:
                    ds = DockerStats(); ds.start()
                    lat, el = run_threads(c, w, clients, ops_n, keys, trace)
                    ds.stop.set(); ds.join(timeout=15)
                    if w == "W1":
                        reset_w1(c)
                    tgt = "seg_postgres" if c == "P1" else "seg_mongo"
                    cs = [s for s in ds.samples if s["name"] == tgt]
                    ms = lat / 1e6
                    row = {"config": c, "workload": w, "clients": clients, "rep": rep, "median_ms": float(np.median(ms)),
                           "p95_ms": float(np.percentile(ms, 95)), "throughput": len(lat) / el,
                           "cpu_pct": float(np.mean([s["cpu"] for s in cs])) if cs else None,
                           "mem_mib": float(np.mean([s["mem_mib"] for s in cs])) if cs else None, "stat_samples": len(cs)}
                    summ.append(row)
                    print(json.dumps(row), flush=True)
    with open(os.path.join(outdir, "summary.jsonl"), "w") as f:
        for r in summ:
            f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["e3", "e7"])
    ap.add_argument("--e7-ops", type=int, default=5000)
    ap.add_argument("--e3-ops", type=int, default=4000)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--e3-reps", type=int, default=3)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--levels", default="1,2,4,8")
    a = ap.parse_args()
    if a.only in (None, "e7"):
        run_e7(a.e7_ops, a.reps, a.warmup)
    if a.only in (None, "e3"):
        run_e3(a.e3_ops, a.e3_reps, [int(x) for x in a.levels.split(",")])
    print("done")
