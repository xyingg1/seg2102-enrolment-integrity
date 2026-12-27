"""Shared configuration, data loading and setup for M0, M1, M2 (MongoDB) and P1 (PostgreSQL)."""
import csv
import json
import os
from datetime import datetime, timezone

import psycopg
from pymongo import ASCENDING, MongoClient, WriteConcern
from pymongo.read_concern import ReadConcern

DATA_ROOT = os.environ.get("SEG_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datasets", "data"))
MONGO_HOST = os.environ.get("SEG_MONGO", "127.0.0.1:27017")
PG_HOST, PG_PORT = "127.0.0.1", 5433
ADMIN_PW = os.environ.get("SEG_ADMIN_PW", "adminpw")
APP_PW = os.environ.get("SEG_APP_PW", "apppw")

MONGO_CFGS = ("M0", "M1", "M2")
ALL_CFGS = ("M0", "M1", "M2", "P1")
STATUSES = ["ACTIVE", "COMPLETED", "DROPPED"]
PROGRAMMES = ["BIS", "BCS", "BIT", "BSE"]
SEM_PATTERN = r"^[0-9]{4}S[12]$"
REPORT_FIELDS = ["enrolment_id", "student_id", "course_id", "semester", "status"]
WC = WriteConcern(w="majority", j=True)


def parse_date(v):
    """Convert an ISO-8601 UTC string to an aware datetime; leave anything else unchanged."""
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return v
    return v


def read_jsonl(profile, name):
    out = []
    with open(os.path.join(DATA_ROOT, profile, name + ".jsonl"), encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if "enrolment_date" in d:
                d["enrolment_date"] = parse_date(d["enrolment_date"])
            out.append(d)
    return out


def read_keys(profile):
    with open(os.path.join(DATA_ROOT, profile, "workload_keys.json")) as f:
        return json.load(f)


def read_trace(profile):
    return read_jsonl(profile, "w1_trace")


# ---------------------------------------------------------------- MongoDB
def mongo_admin(host=MONGO_HOST):
    return MongoClient(f"mongodb://setup_admin:{ADMIN_PW}@{host}/?authSource=admin&directConnection=true")


def mongo_user(cfg, role, host=MONGO_HOST, **kw):
    db = f"uni_{cfg.lower()}"
    return MongoClient(f"mongodb://{role}_{cfg.lower()}:{APP_PW}@{host}/?authSource={db}&directConnection=true", **kw)


def mongo_validators():
    return {
        "students": {"$jsonSchema": {
            "bsonType": "object", "required": ["student_id", "name", "email", "programme"],
            "properties": {
                "student_id": {"bsonType": "string", "minLength": 1},
                "name": {"bsonType": "string", "minLength": 1},
                "email": {"bsonType": "string", "minLength": 3},
                "programme": {"enum": PROGRAMMES}}}},
        "courses": {"$jsonSchema": {
            "bsonType": "object", "required": ["course_id", "title", "credits"],
            "properties": {
                "course_id": {"bsonType": "string", "minLength": 1},
                "title": {"bsonType": "string", "minLength": 1},
                "credits": {"bsonType": "int", "minimum": 1, "maximum": 4}}}},
        "enrolments": {"$jsonSchema": {
            "bsonType": "object",
            "required": ["enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status"],
            "properties": {
                "enrolment_id": {"bsonType": "string", "minLength": 1},
                "student_id": {"bsonType": "string", "minLength": 1},
                "course_id": {"bsonType": "string", "minLength": 1},
                "semester": {"bsonType": "string", "pattern": SEM_PATTERN},
                "enrolment_date": {"bsonType": "date"},
                "status": {"enum": STATUSES}}}},
        "audit_events": {"$jsonSchema": {
            "bsonType": "object", "required": ["audit_id", "enrolment_id", "action", "event_time"],
            "properties": {
                "audit_id": {"bsonType": "string", "minLength": 1},
                "enrolment_id": {"bsonType": "string", "minLength": 1},
                "action": {"enum": ["CREATE"]},
                "event_time": {"bsonType": "date"}}}},
    }


def setup_mongo(cfg, profile, host=MONGO_HOST, strict=None):
    """Drop and rebuild one MongoDB configuration (M0, M1 or M2) from a dataset profile."""
    cl = mongo_admin(host)
    name = f"uni_{cfg.lower()}"
    cl[name].command("dropAllUsersFromDatabase")
    cl[name].command("dropAllRolesFromDatabase")
    cl.drop_database(name)
    db = cl.get_database(name, write_concern=WC)
    strict = cfg in ("M1", "M2") if strict is None else strict
    val = mongo_validators()
    for c in ("students", "courses", "enrolments", "audit_events"):
        if strict:
            db.create_collection(c, validator=val[c], validationLevel="strict", validationAction="error")
        else:
            db.create_collection(c)
    # indexes shared by every configuration (workload indexes)
    db.enrolments.create_index([("student_id", ASCENDING), ("enrolment_id", ASCENDING)], name="w2_student")
    db.enrolments.create_index([("course_id", ASCENDING), ("semester", ASCENDING), ("enrolment_id", ASCENDING)], name="w3_course_sem")
    db.enrolments.create_index("enrolment_id", unique=strict, name="enrolment_id")
    db.students.create_index("student_id", unique=strict, name="student_id")
    db.courses.create_index("course_id", unique=strict, name="course_id")
    if strict:
        db.enrolments.create_index([("student_id", 1), ("course_id", 1), ("semester", 1)], unique=True, name="uniq_student_course_sem")
        db.audit_events.create_index("enrolment_id", unique=True, name="uniq_audit_enrolment")
        db.audit_events.create_index("audit_id", unique=True, name="uniq_audit_id")
    # load parents first, then enrolments
    for c in ("students", "courses", "enrolments"):
        docs = read_jsonl(profile, c)
        db[c].insert_many(docs, ordered=False)
    # roles and users
    db.command("createRole", "registrar_role", privileges=[
        {"resource": {"db": name, "collection": "students"}, "actions": ["find"]},
        {"resource": {"db": name, "collection": "courses"}, "actions": ["find"]},
        {"resource": {"db": name, "collection": "enrolments"}, "actions": ["find", "insert", "update"]},
        {"resource": {"db": name, "collection": "audit_events"}, "actions": ["find", "insert"]},
    ], roles=[])
    if cfg == "M2":
        db.command("create", "enrolment_report", viewOn="enrolments",
                   pipeline=[{"$project": {"_id": 0, **{f: 1 for f in REPORT_FIELDS}}}])
        rep_priv = [{"resource": {"db": name, "collection": "enrolment_report"}, "actions": ["find"]}]
    else:  # ordinary reporting account reads source data
        rep_priv = [{"resource": {"db": name, "collection": c}, "actions": ["find"]}
                    for c in ("students", "courses", "enrolments")]
    db.command("createRole", "reporter_role", privileges=rep_priv, roles=[])
    db.command("createUser", f"registrar_{cfg.lower()}", pwd=APP_PW, roles=["registrar_role"])
    db.command("createUser", f"reporter_{cfg.lower()}", pwd=APP_PW, roles=["reporter_role"])
    cl.close()


def mongo_storage(cfg, host=MONGO_HOST):
    cl = mongo_admin(host)
    db = cl[f"uni_{cfg.lower()}"]
    out = {}
    for c in ("students", "courses", "enrolments", "audit_events"):
        s = db.command("collStats", c)
        out[c] = {"data": s.get("size", 0), "storage": s.get("storageSize", 0), "index": s.get("totalIndexSize", 0)}
    cl.close()
    return out


# ---------------------------------------------------------------- PostgreSQL
def pg_admin(db="postgres"):
    return psycopg.connect(host=PG_HOST, port=PG_PORT, user="setup_admin", password=ADMIN_PW, dbname=db, autocommit=True)


def pg_user(role):
    return psycopg.connect(host=PG_HOST, port=PG_PORT, user=f"{role}_p1", password=APP_PW, dbname="uni_p1")


P1_DDL = f"""
CREATE SCHEMA enrol AUTHORIZATION schema_owner;
SET ROLE schema_owner;
CREATE TABLE enrol.students (
  student_id TEXT PRIMARY KEY CHECK (length(student_id) > 0),
  name TEXT NOT NULL CHECK (length(name) > 0),
  email TEXT NOT NULL CHECK (length(email) >= 3),
  programme TEXT NOT NULL CHECK (programme IN ('BIS','BCS','BIT','BSE')));
CREATE TABLE enrol.courses (
  course_id TEXT PRIMARY KEY CHECK (length(course_id) > 0),
  title TEXT NOT NULL CHECK (length(title) > 0),
  credits INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 4));
CREATE TABLE enrol.enrolments (
  enrolment_id TEXT PRIMARY KEY CHECK (length(enrolment_id) > 0),
  student_id TEXT NOT NULL REFERENCES enrol.students(student_id),
  course_id TEXT NOT NULL REFERENCES enrol.courses(course_id),
  semester TEXT NOT NULL CHECK (semester ~ '{SEM_PATTERN}'),
  enrolment_date TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE','COMPLETED','DROPPED')),
  CONSTRAINT uniq_student_course_sem UNIQUE (student_id, course_id, semester));
CREATE INDEX w2_student ON enrol.enrolments (student_id, enrolment_id);
CREATE INDEX w3_course_sem ON enrol.enrolments (course_id, semester, enrolment_id);
CREATE TABLE enrol.audit_events (
  audit_id TEXT PRIMARY KEY CHECK (length(audit_id) > 0),
  enrolment_id TEXT NOT NULL UNIQUE REFERENCES enrol.enrolments(enrolment_id),
  action TEXT NOT NULL CHECK (action = 'CREATE'),
  event_time TIMESTAMPTZ NOT NULL);
CREATE VIEW enrol.enrolment_report AS
  SELECT enrolment_id, student_id, course_id, semester, status FROM enrol.enrolments;
RESET ROLE;
REVOKE ALL ON SCHEMA enrol FROM PUBLIC;
GRANT USAGE ON SCHEMA enrol TO registrar_p1, reporter_p1;
GRANT SELECT ON enrol.students, enrol.courses TO registrar_p1;
GRANT SELECT, INSERT, UPDATE ON enrol.enrolments TO registrar_p1;
GRANT SELECT, INSERT ON enrol.audit_events TO registrar_p1;
GRANT SELECT ON enrol.enrolment_report TO reporter_p1;
"""


def setup_pg(profile):
    a = pg_admin()
    a.execute("DROP DATABASE IF EXISTS uni_p1 WITH (FORCE)")
    for r in ("registrar_p1", "reporter_p1", "schema_owner"):
        a.execute(f"DROP ROLE IF EXISTS {r}")
    a.execute("CREATE ROLE schema_owner NOLOGIN")
    for r in ("registrar_p1", "reporter_p1"):
        a.execute(f"CREATE ROLE {r} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{APP_PW}'")
    a.execute("CREATE DATABASE uni_p1")
    a.execute("REVOKE ALL ON DATABASE uni_p1 FROM PUBLIC")
    a.execute("GRANT CONNECT ON DATABASE uni_p1 TO registrar_p1, reporter_p1")
    a.close()
    c = pg_admin("uni_p1")
    c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    c.execute(P1_DDL)
    for t in ("students", "courses", "enrolments"):
        path = os.path.join(DATA_ROOT, profile, t + ".csv")
        with open(path, encoding="utf-8") as f, c.cursor() as cur:
            with cur.copy(f"COPY enrol.{t} FROM STDIN WITH (FORMAT csv, HEADER true)") as cp:
                while data := f.read(1 << 20):
                    cp.write(data)
    c.execute("VACUUM ANALYZE")
    c.close()


def pg_storage():
    c = pg_admin("uni_p1")
    out = {}
    for t in ("students", "courses", "enrolments", "audit_events"):
        r = c.execute(f"SELECT pg_table_size('enrol.{t}'), pg_indexes_size('enrol.{t}')").fetchone()
        out[t] = {"data": r[0], "storage": r[0], "index": r[1]}
    c.close()
    return out
