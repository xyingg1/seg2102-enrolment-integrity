"""E5: write-acknowledgement cost and reporting read offload for M2 on a three-member replica set (one host).
Mixed trace: 20% W1 creates / 80% W5 reports, 4 client threads, fixed request list reused for every cell.
Usage: python e5_replication.py --requests 10000 --reps 5
"""
import argparse
import json
import os
import random
import threading
import time

import numpy as np
from pymongo import MongoClient, ReadPreference, WriteConcern

from common import ADMIN_PW, APP_PW, read_keys, read_trace, setup_mongo
from ops import MongoOps

RES = os.path.join(os.path.dirname(__file__), "..", "results")
RS1 = "127.0.0.1:27017"
RS3 = "127.0.0.1:27031,127.0.0.1:27032,127.0.0.1:27033"


def rs_uri(user, pw, hosts, rs, db):
    return f"mongodb://{user}:{pw}@{hosts}/?authSource={db}&replicaSet={rs}"


class RSOps(MongoOps):
    """MongoOps connected through a replica-set-aware client (needed for secondary reads)."""

    def __init__(self, hosts, rs, wc, route):
        self.cfg = "M2"
        self.strict = True
        self.wc = wc
        db = "uni_m2"
        self.reg_client = MongoClient(rs_uri("registrar_m2", APP_PW, hosts, rs, db))
        self.rep_client = MongoClient(rs_uri("reporter_m2", APP_PW, hosts, rs, db))
        self.db = self.reg_client.get_database(db, write_concern=wc)
        rp = ReadPreference.PRIMARY if route == "primary" else ReadPreference.SECONDARY  # SECONDARY never falls back
        self.rdb = self.rep_client.get_database(db, read_preference=rp)
        self.retries = 0


def admin(hosts, rs):
    return MongoClient(f"mongodb://setup_admin:{ADMIN_PW}@{hosts}/?authSource=admin&replicaSet={rs}")


def reset(hosts, rs):
    a = admin(hosts, rs)
    db = a.get_database("uni_m2", write_concern=WriteConcern(w="majority"))
    db.audit_events.delete_many({})
    db.enrolments.delete_many({"semester": "2026S2"})
    a.close()


def build_requests(n, seed=2102):
    n_create = n // 5
    kinds = ["W1"] * n_create + ["W5"] * (n - n_create)
    random.Random(seed).shuffle(kinds)
    return kinds


def probe(hosts, rs, stop, out):
    """Client-observed visibility delay: write a marker on the primary (w:1), poll a secondary until it is readable."""
    a = admin(hosts, rs)
    pdb = a.get_database("uni_m2", write_concern=WriteConcern(w=1))
    sdb = a.get_database("uni_m2", read_preference=ReadPreference.SECONDARY)
    i = 0
    while not stop.is_set():
        mid = f"probe-{time.time_ns()}-{i}"
        t0 = time.perf_counter_ns()
        pdb.probe.insert_one({"_id": mid})
        seen = False
        while (time.perf_counter_ns() - t0) < 2e9:
            if sdb.probe.find_one({"_id": mid}) is not None:
                seen = True
                break
            time.sleep(0.0005)
        out.append(((time.perf_counter_ns() - t0) / 1e6) if seen else None)
        i += 1
        time.sleep(0.2)
    a.close()


def run_cell(hosts, rs, wc, route, kinds, keys, trace, clients=4, with_probe=False):
    lock = threading.Lock()
    state = {"i": 0, "w1": 0}
    lat = {"W1": [], "W5": []}
    errors = []

    def worker():
        ops = RSOps(hosts, rs, wc, route)
        mine = {"W1": [], "W5": []}
        while True:
            with lock:
                if state["i"] >= len(kinds):
                    break
                i = state["i"]; state["i"] += 1
                k = kinds[i]
                if k == "W1":
                    rec = trace[state["w1"]]; state["w1"] += 1
            try:
                if k == "W1":
                    s = time.perf_counter_ns(); ops.create_enrolment(rec); mine["W1"].append(time.perf_counter_ns() - s)
                else:
                    cs = keys["W3_W5_course_semester"][i % len(keys["W3_W5_course_semester"])]
                    s = time.perf_counter_ns(); ops.report_enrolments(cs["course_id"], cs["semester"]); mine["W5"].append(time.perf_counter_ns() - s)
            except Exception as e:  # noqa
                errors.append(repr(e)[:200])
        with lock:
            lat["W1"].extend(mine["W1"]); lat["W5"].extend(mine["W5"])
        ops.close()

    stop = threading.Event()
    vis = []
    pt = threading.Thread(target=probe, args=(hosts, rs, stop, vis)) if with_probe else None
    if pt:
        pt.start()
    th = [threading.Thread(target=worker) for _ in range(clients)]
    t0 = time.perf_counter()
    [t.start() for t in th]
    [t.join() for t in th]
    el = time.perf_counter() - t0
    stop.set()
    if pt:
        pt.join()
    return lat, el, vis, errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--requests", type=int, default=10000)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--clients", type=int, default=4)
    a = ap.parse_args()
    keys = read_keys("100k")
    trace = read_trace("100k")
    kinds = build_requests(a.requests)
    outdir = os.path.join(RES, "raw", "e5")
    os.makedirs(outdir, exist_ok=True)
    # build M2 on both deployments
    setup_mongo("M2", "100k", host=RS1)
    a3 = admin(RS3, "rs3")
    primary = a3.admin.command("hello")["primary"]
    a3.close()
    setup_mongo("M2", "100k", host=primary)
    cells = [
        ("1-member", RS1, "rs1", WriteConcern(w="majority", j=True), "primary", "w:majority"),
        ("3-member", RS3, "rs3", WriteConcern(w=1, j=True), "primary", "w:1"),
        ("3-member", RS3, "rs3", WriteConcern(w="majority", j=True), "primary", "w:majority"),
        ("3-member", RS3, "rs3", WriteConcern(w="majority", j=True), "secondary", "w:majority"),
    ]
    summ = []
    # warm-up each deployment
    for dep, hosts, rs, wc, route, wcl in cells:
        run_cell(hosts, rs, wc, route, kinds[:1000], keys, trace[-2000:], a.clients)
        reset(hosts, rs)
    for rep in range(1, a.reps + 1):
        r = (rep - 1) % len(cells)
        order = cells[r:] + cells[:r]
        for dep, hosts, rs, wc, route, wcl in order:
            reset(hosts, rs)
            lat, el, vis, errs = run_cell(hosts, rs, wc, route, kinds, keys, trace, a.clients,
                                          with_probe=(dep == "3-member" and route == "secondary"))
            name = f"{dep}_{wcl.replace(':', '')}_{route}"
            np.savez_compressed(os.path.join(outdir, f"{name}_rep{rep}.npz"),
                                w1=np.array(lat["W1"]), w5=np.array(lat["W5"]),
                                vis=np.array([v if v is not None else np.nan for v in vis]))
            w1, w5 = np.array(lat["W1"]) / 1e6, np.array(lat["W5"]) / 1e6
            vv = [v for v in vis if v is not None]
            s = {"cell": name, "deployment": dep, "write_concern": wcl, "read_route": route, "rep": rep,
                 "w1_median": float(np.median(w1)), "w1_p95": float(np.percentile(w1, 95)),
                 "w5_median": float(np.median(w5)), "w5_p95": float(np.percentile(w5, 95)),
                 "throughput": (len(w1) + len(w5)) / el, "errors": len(errs),
                 "vis_median": float(np.median(vv)) if vv else None, "vis_p95": float(np.percentile(vv, 95)) if vv else None,
                 "vis_samples": len(vis), "vis_timeouts": sum(1 for v in vis if v is None)}
            summ.append(s)
            print(json.dumps(s), flush=True)
            reset(hosts, rs)
    with open(os.path.join(outdir, "summary.jsonl"), "w") as f:
        for s in summ:
            f.write(json.dumps(s) + "\n")


if __name__ == "__main__":
    main()
