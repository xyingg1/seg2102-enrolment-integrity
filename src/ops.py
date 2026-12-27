"""Shared operation layer: one adapter per DBMS, same five functions."""
from datetime import datetime, timezone

import psycopg
from psycopg import errors as pge
from pymongo import ReadPreference, WriteConcern
from pymongo.errors import (ConnectionFailure, DuplicateKeyError, OperationFailure, WriteError)
from pymongo.read_concern import ReadConcern

from common import REPORT_FIELDS, WC, mongo_user, pg_user

MAX_RETRIES = 3


class InjectedFailure(Exception):
    pass


class ReferenceViolation(Exception):
    pass


def classify_mongo(e):
    code = getattr(e, "code", None)
    if isinstance(e, ReferenceViolation):
        return "reference(adapter)"
    if isinstance(e, InjectedFailure):
        return "injected"
    if isinstance(e, DuplicateKeyError) or code == 11000:
        return "duplicate(index)"
    if code == 121:
        return "validation(validator)"
    if code in (13, 18):
        return "permission"
    if code == 112:
        return "write_conflict"
    return f"other({code})"


def classify_pg(e):
    if isinstance(e, InjectedFailure):
        return "injected"
    if isinstance(e, pge.UniqueViolation):
        return "duplicate(constraint)"
    if isinstance(e, pge.ForeignKeyViolation):
        return "reference(constraint)"
    if isinstance(e, (pge.NotNullViolation, pge.CheckViolation)):
        return "validation(constraint)"
    if isinstance(e, (pge.InvalidDatetimeFormat, pge.DatetimeFieldOverflow, pge.InvalidTextRepresentation)):
        return "validation(type)"
    if isinstance(e, pge.InsufficientPrivilege):
        return "permission"
    if isinstance(e, psycopg.OperationalError):
        return "permission(auth)"
    return f"other({type(e).__name__})"


class MongoOps:
    def __init__(self, cfg, host=None, write_concern=WC, report_route="primary"):
        kw = {"host": host} if host else {}
        self.cfg = cfg
        self.strict = cfg in ("M1", "M2")
        self.wc = write_concern
        self.reg_client = mongo_user(cfg, "registrar", **kw)
        self.rep_client = mongo_user(cfg, "reporter", **kw)
        name = f"uni_{cfg.lower()}"
        self.db = self.reg_client.get_database(name, write_concern=write_concern)
        rp = ReadPreference.PRIMARY if report_route == "primary" else ReadPreference.SECONDARY
        self.rdb = self.rep_client.get_database(name, read_preference=rp)
        self.retries = 0

    def close(self):
        self.reg_client.close()
        self.rep_client.close()

    # W1
    def create_enrolment(self, rec, inject_failure=False):
        enr = {k: rec[k] for k in ("enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status") if k in rec}
        audit = {"audit_id": rec["audit_id"], "enrolment_id": rec["enrolment_id"], "action": "CREATE",
                 "event_time": datetime.now(timezone.utc)}
        if not self.strict:  # M0: two independent writes
            self.db.enrolments.insert_one(enr)
            if inject_failure:
                raise InjectedFailure()
            self.db.audit_events.insert_one(audit)
            return
        for attempt in range(MAX_RETRIES + 1):
            enr_i, audit_i = dict(enr), dict(audit)
            with self.reg_client.start_session() as s:
                try:
                    s.start_transaction(read_concern=ReadConcern("snapshot"), write_concern=self.wc)
                    if self.db.students.find_one({"student_id": enr["student_id"]}, {"_id": 1}, session=s) is None:
                        raise ReferenceViolation("student")
                    if self.db.courses.find_one({"course_id": enr["course_id"]}, {"_id": 1}, session=s) is None:
                        raise ReferenceViolation("course")
                    self.db.enrolments.insert_one(enr_i, session=s)
                    if inject_failure:
                        raise InjectedFailure()
                    self.db.audit_events.insert_one(audit_i, session=s)
                    s.commit_transaction()
                    return
                except (OperationFailure, ConnectionFailure) as e:
                    if s.in_transaction:
                        s.abort_transaction()
                    if e.has_error_label("TransientTransactionError") and attempt < MAX_RETRIES:
                        self.retries += 1
                        continue
                    raise
                except Exception:
                    if s.in_transaction:
                        s.abort_transaction()
                    raise

    # W2
    def get_student_enrolments(self, sid):
        return list(self.db.enrolments.find({"student_id": sid}, {"_id": 0}).sort("enrolment_id", 1))

    # W3
    def get_course_semester_enrolments(self, cid, sem, limit=100):
        return list(self.db.enrolments.find({"course_id": cid, "semester": sem}, {"_id": 0})
                    .sort("enrolment_id", 1).limit(limit))

    # W4
    def update_status(self, eid, status):
        r = self.db.enrolments.update_one({"enrolment_id": eid}, {"$set": {"status": status}})
        assert r.modified_count == 1, eid
        return r.modified_count

    # W5
    def report_enrolments(self, cid, sem, limit=100):
        if self.cfg == "M2":
            cur = self.rdb.enrolment_report.find({"course_id": cid, "semester": sem})
        else:  # safe projection on source data with the ordinary reporting account
            cur = self.rdb.enrolments.find({"course_id": cid, "semester": sem},
                                           {"_id": 0, **{f: 1 for f in REPORT_FIELDS}})
        return list(cur.sort("enrolment_id", 1).limit(limit))


class PgOps:
    cfg = "P1"

    def __init__(self):
        self.reg = pg_user("registrar")
        self.reg.autocommit = True
        self.rep = pg_user("reporter")
        self.rep.autocommit = True
        self.retries = 0

    def close(self):
        self.reg.close()
        self.rep.close()

    def create_enrolment(self, rec, inject_failure=False):
        with self.reg.transaction():
            self.reg.execute(
                "INSERT INTO enrol.enrolments (enrolment_id, student_id, course_id, semester, enrolment_date, status)"
                " VALUES (%s,%s,%s,%s,%s,%s)",
                (rec["enrolment_id"], rec["student_id"], rec["course_id"], rec["semester"], rec["enrolment_date"], rec["status"]))
            if inject_failure:
                raise InjectedFailure()
            self.reg.execute(
                "INSERT INTO enrol.audit_events (audit_id, enrolment_id, action, event_time) VALUES (%s,%s,'CREATE',now())",
                (rec["audit_id"], rec["enrolment_id"]))

    def get_student_enrolments(self, sid):
        return self.reg.execute("SELECT * FROM enrol.enrolments WHERE student_id=%s ORDER BY enrolment_id", (sid,)).fetchall()

    def get_course_semester_enrolments(self, cid, sem, limit=100):
        return self.reg.execute("SELECT * FROM enrol.enrolments WHERE course_id=%s AND semester=%s ORDER BY enrolment_id LIMIT %s",
                                (cid, sem, limit)).fetchall()

    def update_status(self, eid, status):
        n = self.reg.execute("UPDATE enrol.enrolments SET status=%s WHERE enrolment_id=%s", (status, eid)).rowcount
        assert n == 1, eid
        return n

    def report_enrolments(self, cid, sem, limit=100):
        return self.rep.execute(
            "SELECT enrolment_id, student_id, course_id, semester, status FROM enrol.enrolment_report"
            " WHERE course_id=%s AND semester=%s ORDER BY enrolment_id LIMIT %s", (cid, sem, limit)).fetchall()


def make_ops(cfg, **kw):
    return PgOps() if cfg == "P1" else MongoOps(cfg, **kw)
