"""E4: run the 36-case enforcement catalogue against M0, M1, M2 and P1.
Usage: python e4_tests.py 100k  -> results/e4_results.csv
"""
import csv
import json
import os
import sys
import threading

import psycopg
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

from common import (ALL_CFGS, APP_PW, DATA_ROOT, MONGO_HOST, REPORT_FIELDS, mongo_admin, mongo_user, parse_date,
                    pg_admin, pg_user, setup_mongo, setup_pg, PG_HOST, PG_PORT)
from ops import MongoOps, PgOps, classify_mongo, classify_pg

OUT = os.path.join(os.path.dirname(__file__), "..", "results")


def conv(d):
    d = dict(d)
    if "enrolment_date" in d:
        d["enrolment_date"] = parse_date(d["enrolment_date"])
    return d


# ---------------------------------------------------------------- MongoDB helpers
class MongoCase:
    def __init__(self, cfg):
        self.cfg = cfg
        self.name = f"uni_{cfg.lower()}"
        self.admin = mongo_admin()
        self.adb = self.admin[self.name]
        self.ops = MongoOps(cfg)
        self.reg = self.ops.db
        self.rep = self.ops.rep_client[self.name]

    def cleanup(self):
        a = self.adb
        a.enrolments.delete_many({"$or": [{"enrolment_id": {"$regex": "^E9"}}, {"semester": "2027S1"},
                                          {"student_id": {"$regex": "^S999"}}, {"enrolment_id": ""},
                                          {"student_id": "S0000018"}, {"student_id": {"$exists": False}}]})
        a.enrolments.delete_many({"enrolment_id": "E000000001", "student_id": {"$ne": "S0000001"}})
        a.enrolments.delete_many({"enrolment_id": "E900000009"})
        a.audit_events.delete_many({})
        a.courses.delete_many({"course_id": {"$regex": "^C9"}})
        a.courses.delete_many({"course_id": "C00001", "title": "Duplicate Course"})
        a.students.delete_many({"student_id": "S0000001", "name": "Duplicate Student"})
        a.enrolments.update_one({"enrolment_id": "E000000002"}, {"$set": {"status": "ACTIVE"}})
        a.enrolments.update_one({"enrolment_id": "E000000001"}, {"$set": {"status": "COMPLETED"}})
        a.students.update_one({"student_id": "S0000001"}, {"$set": {"programme": "BIS"}})

    def count(self, coll, flt):
        return self.adb[coll].count_documents(flt)

    def try_(self, fn):
        try:
            r = fn()
            return "ACCEPT", "", r
        except Exception as e:  # noqa
            return "REJECT", classify_mongo(e), None


class PgCase:
    cfg = "P1"

    def __init__(self):
        self.admin = pg_admin("uni_p1")
        self.ops = PgOps()

    def cleanup(self):
        a = self.admin
        a.execute("DELETE FROM enrol.audit_events")
        a.execute("DELETE FROM enrol.enrolments WHERE enrolment_id LIKE 'E9%%' OR semester='2027S1'")
        a.execute("DELETE FROM enrol.courses WHERE course_id LIKE 'C9%%'")
        a.execute("UPDATE enrol.enrolments SET status='ACTIVE' WHERE enrolment_id='E000000002'")
        a.execute("UPDATE enrol.enrolments SET status='COMPLETED' WHERE enrolment_id='E000000001'")
        a.execute("UPDATE enrol.students SET programme='BIS' WHERE student_id='S0000001'")

    def count(self, table, where, params=()):
        return self.admin.execute(f"SELECT count(*) FROM enrol.{table} WHERE {where}", params).fetchone()[0]

    def try_(self, fn):
        try:
            r = fn()
            return "ACCEPT", "", r
        except Exception as e:  # noqa
            return "REJECT", classify_pg(e), None


def pg_insert(conn, table, d):
    cols = list(d.keys())
    sql = f"INSERT INTO enrol.{table} ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})"
    with conn.transaction():
        conn.execute(sql, [d[c] for c in cols])


# ---------------------------------------------------------------- case runner
def run_case(case, tc):
    tid, path, actor = tc["test_id"], tc["path"], tc["actor"]
    cfg = case.cfg
    isP = cfg == "P1"
    inp = tc["input"]
    try:
        inp = json.loads(inp)
    except Exception:
        pass
    res = {"outcome": "", "layer": "", "post": ""}

    def admin_insert(coll, d):
        if isP:
            return pg_insert(case.admin, coll, d)
        return case.adb[coll].insert_one(dict(d))

    def reg_insert(coll, d):
        if isP:
            return pg_insert(case.ops.reg, coll, d)
        return case.reg[coll].insert_one(dict(d))

    g = tc["group"]
    if tid in ("V01", "T02", "U04", "F01", "F02"):
        o, l, _ = case.try_(lambda: case.ops.create_enrolment(conv(inp)))
        e = inp["enrolment_id"]
        if isP:
            ne, na = case.count("enrolments", "enrolment_id=%s", (e,)), case.count("audit_events", "enrolment_id=%s", (e,))
        else:
            ne, na = case.count("enrolments", {"enrolment_id": e}), case.count("audit_events", {"enrolment_id": e})
        res.update(outcome=o, layer=l, post=f"enrolments={ne}; audits={na}")
        if tid == "T02":
            res["outcome"] = "BOTH_PERSIST" if (ne, na) == (1, 1) else f"enr={ne},aud={na}"
        if tid == "V01" and not isP:
            d = case.adb.enrolments.find_one({"enrolment_id": e})
            res["post"] += f"; date_type={type(d['enrolment_date']).__name__}" if d else ""
    elif tid == "V02":
        o, l, _ = case.try_(lambda: case.ops.update_status(inp["enrolment_id"], inp["status"]))
        res.update(outcome=o, layer=l, post="one row changed" if o == "ACCEPT" else "")
    elif tid in ("V03", "V04", "R03", "D02", "D03", "U02"):
        o, l, _ = case.try_(lambda: admin_insert("courses", inp))
        if not isP and o == "ACCEPT":
            d = case.adb.courses.find_one({"course_id": inp["course_id"], "title": inp["title"]})
            res["post"] = f"credits type={type(d['credits']).__name__}"
        if isP and o == "ACCEPT":
            t = case.admin.execute("SELECT pg_typeof(credits)::text, credits FROM enrol.courses WHERE course_id=%s",
                                   (inp["course_id"],)).fetchone()
            res["post"] = f"stored {t[0]} {t[1]}" + (" (string coerced by server)" if tid == "R03" else "")
        res.update(outcome=o, layer=l)
    elif tid == "U01":
        o, l, _ = case.try_(lambda: admin_insert("students", inp))
        res.update(outcome=o, layer=l)
    elif tid in ("R01", "R02", "R04", "R05", "D01", "D04", "U03", "F03"):
        o, l, _ = case.try_(lambda: reg_insert("enrolments", conv(inp)))
        res.update(outcome=o, layer=l)
        if tid == "F03":
            if o == "ACCEPT":
                res["outcome"] = "BYPASS_ACCEPTS" if cfg in ("M1", "M2") else "ACCEPT"
            res["post"] = "dangling enrolment persists" if o == "ACCEPT" else "nothing stored"
        if tid == "R04" and o == "ACCEPT" and not isP:
            res["post"] = "date stored as string"
    elif tid == "D05":
        if isP:
            o, l, _ = case.try_(lambda: case.ops.reg.execute(
                "UPDATE enrol.enrolments SET status=%s WHERE enrolment_id=%s", (inp["status"], inp["enrolment_id"])))
        else:
            o, l, _ = case.try_(lambda: case.reg.enrolments.update_one({"enrolment_id": inp["enrolment_id"]},
                                                                       {"$set": {"status": inp["status"]}}))
        res.update(outcome=o, layer=l)
    elif tid == "C01":
        n = inp["attempts"]
        bar = threading.Barrier(n)
        results = [None] * n
        base = {k: inp[k] for k in ("student_id", "course_id", "semester")}
        base["status"] = inp.get("status", "ACTIVE")
        base["enrolment_date"] = parse_date(inp.get("enrolment_date", "2027-01-15T08:00:00Z"))

        def worker(i):
            ops = PgOps() if isP else MongoOps(cfg)
            rec = dict(base, enrolment_id=inp["enrolment_ids"][i], audit_id=inp["audit_ids"][i])
            bar.wait()
            try:
                ops.create_enrolment(rec)
                results[i] = "commit"
            except Exception as e:  # noqa
                results[i] = classify_pg(e) if isP else classify_mongo(e)
            ops.close()
        th = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
        [t.start() for t in th]
        [t.join() for t in th]
        if isP:
            ne = case.count("enrolments", "student_id=%s AND course_id=%s AND semester=%s",
                            (base["student_id"], base["course_id"], base["semester"]))
            na = case.count("audit_events", "enrolment_id = ANY(%s)", (inp["enrolment_ids"],))
        else:
            ne = case.count("enrolments", {k: base[k] for k in ("student_id", "course_id", "semester")})
            na = case.count("audit_events", {"enrolment_id": {"$in": inp["enrolment_ids"]}})
        res["outcome"] = "ONE_COMMITS" if ne == 1 and na == 1 else f"{ne}_COMMIT"
        res["layer"] = ";".join(sorted(set(r for r in results if r != "commit")))
        res["post"] = f"enrolments={ne}; audits={na}; commits={results.count('commit')}"
    elif tid == "T01":
        rec = conv({k: v for k, v in inp.items() if k != "inject_failure"})
        o, l, _ = case.try_(lambda: case.ops.create_enrolment(rec, inject_failure=True))
        e = rec["enrolment_id"]
        if isP:
            ne, na = case.count("enrolments", "enrolment_id=%s", (e,)), case.count("audit_events", "enrolment_id=%s", (e,))
        else:
            ne, na = case.count("enrolments", {"enrolment_id": e}), case.count("audit_events", {"enrolment_id": e})
        res["outcome"] = "NEITHER_PERSISTS" if (ne, na) == (0, 0) else ("PARTIAL" if ne == 1 and na == 0 else f"{ne}/{na}")
        res["layer"] = "transaction abort" if (ne, na) == (0, 0) else "none"
        res["post"] = f"enrolments={ne}; audits={na}"
    elif g == "Reporting security":
        res.update(run_security(case, tid))
    elif tid == "P01":
        if isP:
            o, l, _ = case.try_(lambda: case.ops.reg.execute("UPDATE enrol.students SET programme='BSE' WHERE student_id='S0000001'"))
        else:
            o, l, _ = case.try_(lambda: case.reg.students.update_one({"student_id": "S0000001"}, {"$set": {"programme": "BSE"}}))
        res.update(outcome="ALLOW" if o == "ACCEPT" else "DENY", layer=l)
    elif tid == "P02":
        if isP:
            o, l, _ = case.try_(lambda: case.ops.reg.execute("DELETE FROM enrol.courses WHERE course_id='C00001'"))
        else:
            o, l, _ = case.try_(lambda: case.reg.courses.delete_one({"course_id": "C00001"}))
        res.update(outcome="ALLOW" if o == "ACCEPT" else "DENY", layer=l)
    elif tid == "P03":
        if isP:
            res.update(outcome="N/A", layer="no equivalent bypass option")
        else:
            d = conv(inp)
            o, l, _ = case.try_(lambda: case.reg.enrolments.insert_one(d, bypass_document_validation=True))
            if cfg == "M0":
                res.update(outcome="N/A" if o == "ACCEPT" else "DENY", layer=l or "no validator to bypass")
            else:
                res.update(outcome="ALLOW" if o == "ACCEPT" else "DENY", layer=l)
    return res


def run_security(case, tid):
    cfg = case.cfg
    isP = cfg == "P1"

    def attempt(fn):
        try:
            r = fn()
            return "ALLOW", "", r
        except Exception as e:  # noqa
            return "DENY", (classify_pg(e) if isP else classify_mongo(e)), None
    if isP:
        rep = case.ops.rep
        fns = {
            "S01": lambda: rep.execute("SELECT * FROM enrol.enrolment_report WHERE course_id='C00102' AND semester='2026S1' LIMIT 5").fetchall(),
            "S02": lambda: rep.execute("SELECT * FROM enrol.enrolments LIMIT 5").fetchall(),
            "S03": lambda: rep.execute("SELECT name, email FROM enrol.students LIMIT 5").fetchall(),
            "S04": lambda: rep.execute("INSERT INTO enrol.enrolments VALUES ('E900000099','S0000001','C00002','2027S1',now(),'ACTIVE')"),
            "S05": lambda: rep.execute("UPDATE enrol.enrolments SET status='DROPPED' WHERE enrolment_id='E000000001'"),
            "S06": lambda: rep.execute("DELETE FROM enrol.enrolments WHERE enrolment_id='E000000001'"),
            "S07": lambda: rep.execute("CREATE OR REPLACE VIEW enrol.enrolment_report AS SELECT e.enrolment_id, e.student_id, e.course_id, e.semester, e.status, s.email FROM enrol.enrolments e JOIN enrol.students s USING (student_id)"),
            "S08": lambda: rep.execute("GRANT SELECT ON enrol.students TO reporter_p1"),
            "S09": lambda: psycopg.connect(host=PG_HOST, port=PG_PORT, user="reporter_p1", dbname="uni_p1", password="").execute("SELECT 1"),
        }
    else:
        rep = case.rep
        name = case.name
        fns = {
            "S01": lambda: list(rep.enrolment_report.find({"course_id": "C00102", "semester": "2026S1"}).limit(5)),
            "S02": lambda: list(rep.enrolments.find().limit(5)),
            "S03": lambda: list(rep.students.find({}, {"name": 1, "email": 1}).limit(5)),
            "S04": lambda: rep.enrolments.insert_one({"enrolment_id": "E900000099"}),
            "S05": lambda: rep.enrolments.update_one({"enrolment_id": "E000000001"}, {"$set": {"status": "DROPPED"}}),
            "S06": lambda: rep.enrolments.delete_one({"enrolment_id": "E000000001"}),
            "S07": lambda: rep.command("collMod", "enrolment_report", viewOn="enrolments", pipeline=[]),
            "S08": lambda: rep.command("grantRolesToUser", f"reporter_{cfg.lower()}", roles=[{"role": "read", "db": name}]),
            "S09": lambda: list(MongoClient(f"mongodb://{MONGO_HOST}/?directConnection=true", serverSelectionTimeoutMS=3000)[name].enrolments.find().limit(1)),
        }
    if tid == "S01" and cfg in ("M0", "M1"):
        return {"outcome": "N/A", "layer": "no view; safe projection on source", "post": ""}
    if tid == "S07" and cfg in ("M0", "M1"):
        return {"outcome": "N/A", "layer": "no view", "post": ""}
    o, l, r = attempt(fns[tid])
    post = ""
    if o == "ALLOW" and r is not None and isinstance(r, list):
        keys = set()
        for row in r:
            keys |= set(row.keys()) if isinstance(row, dict) else set()
        post = f"rows={len(r)}" + (f"; fields={sorted(keys - {'_id'})}" if keys else "")
        if tid == "S01" and isP:
            post = f"rows={len(r)}; columns={len(r[0])} (approved only)"
    if tid == "S07" and isP and o == "DENY":
        post = "view definition unchanged"
    return {"outcome": o, "layer": l, "post": post}


def main(profile="100k"):
    os.makedirs(OUT, exist_ok=True)
    cases = list(csv.DictReader(open(os.path.join(DATA_ROOT, profile, "test_cases.csv"), encoding="utf-8")))
    rows = []
    for cfg in ALL_CFGS:
        print("setting up", cfg, flush=True)
        if cfg == "P1":
            setup_pg(profile)
            case = PgCase()
        else:
            setup_mongo(cfg, profile)
            case = MongoCase(cfg)
        for tc in cases:
            case.cleanup()
            r = run_case(case, tc)
            exp = tc[f"expected_{cfg}"]
            got = r["outcome"]
            exp_norm = exp.split(" ")[0]
            verdict = "as expected" if got == exp_norm or (exp_norm == "MEASURE") else "differs"
            rows.append({"config": cfg, "test_id": tc["test_id"], "group": tc["group"], "rule": tc["rule"],
                         "expected": exp, "actual": got, "layer": r["layer"], "post_state": r["post"], "verdict": verdict})
            print(cfg, tc["test_id"], exp, "->", got, r["layer"], r["post"], flush=True)
        case.cleanup()
    with open(os.path.join(OUT, "e4_results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(*(sys.argv[1:] or ["100k"]))
