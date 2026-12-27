"""
SEG2102 enrolment dataset generator, version 1.1.

Implements the dataset specification in the Detailed Project Brief, Sections 5-7:
  - Profiles: 10k (1,000 students, 100 courses), 100k (10,000 students, 300 courses),
    1m (100,000 students, 1,000 courses).
  - Seed 2102. Each student has exactly ten distinct courses in semester 2026S1, chosen
    uniformly without replacement.
  - Programmes cycle BIS, BCS, BIT, BSE. Credits cycle 1, 2, 3, 4.
  - Status sampled with weights ACTIVE 70%, COMPLETED 20%, DROPPED 10%.
  - Enrolment dates start at 2026-01-01T00:00:01Z and increase by one second per record.
  - Emails use the reserved example.invalid domain. No real people or institutions.

Also writes the W1 operation trace: ten additional distinct courses per student in
2026S2 (none overlapping that student's 2026S1 courses), with stable enrolment and
audit IDs, so the timed W1 phase never collides with seed data. And fixed keys for
W2-W5, including disjoint W4 target sets for five repetitions.

Usage:
    python generate_datasets.py --profiles 10k 100k --output data
    python generate_datasets.py --profiles 1m --output data
    python generate_datasets.py --profiles r100k --output data   # realistic robustness profile
"""

import argparse
import csv
import hashlib
import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

GENERATOR_VERSION = "1.1"
DEFAULT_SEED = 2102

PROFILES = {
    #        students, courses
    "10k": (1_000, 100),
    "100k": (10_000, 300),
    "1m": (100_000, 1_000),
    # Realistic robustness profile: same parent counts as 100k, but skewed course
    # popularity, 6-14 courses per student over three semesters, weighted credits and
    # programmes, and dates spread across registration windows.
    "r100k": (10_000, 300),
}

R_SEMESTERS = {  # semester -> first teaching day (registration closes then)
    "2025S1": datetime(2025, 1, 5, tzinfo=timezone.utc),
    "2025S2": datetime(2025, 7, 6, tzinfo=timezone.utc),
    "2026S1": datetime(2026, 1, 4, tzinfo=timezone.utc),
}
R_CURRENT = "2026S1"
R_COURSES_MIN, R_COURSES_MAX = 6, 14
R_ZIPF_EXPONENT = 1.0
R_PROGRAMME_WEIGHTS = [35, 30, 20, 15]       # BIS, BCS, BIT, BSE
R_CREDIT_WEIGHTS = [10, 20, 40, 30]          # 1, 2, 3, 4 credits
R_PAST_STATUS_WEIGHTS = [0, 85, 15]          # ACTIVE, COMPLETED, DROPPED
R_REGISTRATION_DAYS = 21
COURSES_PER_STUDENT = 10
SEED_SEMESTER = "2026S1"
TRACE_SEMESTER = "2026S2"
TEST_SEMESTER = "2027S1"  # E4 test keys: never in seed data or the W1 trace

PROGRAMMES = ["BIS", "BCS", "BIT", "BSE"]
STATUSES = ["ACTIVE", "COMPLETED", "DROPPED"]
STATUS_WEIGHTS = [70, 20, 10]

SEED_START = datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc)
TRACE_START = datetime(2026, 7, 1, 0, 0, 1, tzinfo=timezone.utc)

W4_REPETITIONS = 5
W4_PER_REPETITION = 1_000


def iso(ts):
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")


TEST_FIELDS = ["test_id", "group", "rule", "actor", "path", "action", "target", "input",
               "expected_M0", "expected_M1", "expected_M2", "expected_P1", "post_state_assertion", "notes"]


def make_test_cases(students, enrolments, reserved):
    """Section 13 catalogue with concrete IDs from this profile.

    reserved[student_id] = that student's ten 2026S2 courses (never in seed data).
    Each enrolment test uses its own student and semester 2027S1, so its key exists in
    neither the seed data nor the W1 trace, and it can only fail for the rule it targets. Test IDs use the E9xxxxxxxx / A9xxxxxxxx ranges,
    which never appear in seed data or the W1 trace.
    """
    def key(n):
        sid = students[n - 1]["student_id"]
        return sid, reserved[sid][0]

    def enrol(test_no, **over):
        sid, cid = key(10 + test_no)
        doc = {"enrolment_id": f"E9{test_no:08d}", "student_id": sid, "course_id": cid,
               "semester": TEST_SEMESTER, "enrolment_date": "2027-01-15T08:00:00Z", "status": "ACTIVE"}
        for k, v in over.items():
            if v is _DROP:
                doc.pop(k)
            else:
                doc[k] = v
        return doc

    e1 = enrolments[0]
    j = lambda d: json.dumps(d, separators=(",", ":"))
    no_change = "No new enrolment or audit; protected records unchanged"
    rows = []

    def add(tid, group, rule, actor, path, action, target, inp, m0, m1, m2, p1, post, notes=""):
        rows.append(dict(zip(TEST_FIELDS, [tid, group, rule, actor, path, action, target,
                                           inp if isinstance(inp, str) else j(inp),
                                           m0, m1, m2, p1, post, notes])))

    # Valid writes
    add("V01", "Valid writes", "I1-I8", "registrar", "adapter", "create_enrolment", "enrolments+audit_events",
        {**enrol(1), "audit_id": "A900000001"}, "ACCEPT", "ACCEPT", "ACCEPT", "ACCEPT",
        "Enrolment stored with correct types; exactly one CREATE audit event")
    add("V02", "Valid writes", "I3", "registrar", "adapter", "update_status", "enrolments",
        {"enrolment_id": next(e["enrolment_id"] for e in enrolments if e["status"] == "ACTIVE"),
         "status": "COMPLETED"}, "ACCEPT", "ACCEPT", "ACCEPT", "ACCEPT", "Exactly one enrolment changed")
    add("V03", "Valid writes", "I3", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C90001", "title": "Boundary Course 1", "credits": 1},
        "ACCEPT", "ACCEPT", "ACCEPT", "ACCEPT", "Course stored with credits = 1 (integer)", "Lower boundary")
    add("V04", "Valid writes", "I3", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C90004", "title": "Boundary Course 4", "credits": 4},
        "ACCEPT", "ACCEPT", "ACCEPT", "ACCEPT", "Course stored with credits = 4 (integer)", "Upper boundary")

    # Required and type rules (direct path tests the native layer; repeat through the adapter if desired)
    add("R01", "Required and type", "I1", "registrar", "direct", "insert", "enrolments",
        enrol(2, student_id=_DROP), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Missing student_id")
    add("R02", "Required and type", "I1", "registrar", "direct", "insert", "enrolments",
        enrol(3, course_id=None), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Null course_id")
    add("R03", "Required and type", "I2", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C90002", "title": "String Credits", "credits": "3"},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change,
        "Send credits as a string, not converted. In P1 record whether the driver or the column rejects it")
    add("R04", "Required and type", "I2", "registrar", "direct", "insert", "enrolments",
        enrol(4, enrolment_date="15/07/2026"), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change,
        "Date left as a non-ISO string. MongoDB: stored as string, not BSON date")
    add("R05", "Required and type", "I1", "registrar", "direct", "insert", "enrolments",
        enrol(5, enrolment_id=""), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Empty identifier")

    # Value rules
    add("D01", "Value rules", "I3", "registrar", "direct", "insert", "enrolments",
        enrol(6, status="PENDING"), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Status not allowed")
    add("D02", "Value rules", "I3", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C90003", "title": "Zero Credits", "credits": 0},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Below range")
    add("D03", "Value rules", "I3", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C90005", "title": "Five Credits", "credits": 5},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Above range")
    add("D04", "Value rules", "I3", "registrar", "direct", "insert", "enrolments",
        enrol(7, semester="2026S3"), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Invalid semester")
    add("D05", "Value rules", "I3", "registrar", "direct", "update", "enrolments",
        {"enrolment_id": e1["enrolment_id"], "status": "PENDING"},
        "ACCEPT", "REJECT", "REJECT", "REJECT", "Enrolment status unchanged", "Invalid update")

    # Uniqueness
    s1 = students[0]
    add("U01", "Uniqueness", "I4", "setup_admin", "direct (isolated fixture)", "insert", "students",
        {**s1, "name": "Duplicate Student"}, "ACCEPT", "REJECT", "REJECT", "REJECT", no_change,
        "M0 uses a separate _id, so the duplicate domain ID is accepted")
    add("U02", "Uniqueness", "I4", "setup_admin", "direct (isolated fixture)", "insert", "courses",
        {"course_id": "C00001", "title": "Duplicate Course", "credits": 2},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change)
    add("U03", "Uniqueness", "I4", "registrar", "direct", "insert", "enrolments",
        enrol(8, enrolment_id=e1["enrolment_id"]), "ACCEPT", "REJECT", "REJECT", "REJECT", no_change,
        "Duplicate enrolment_id with an otherwise new valid key")
    add("U04", "Uniqueness", "I5", "registrar", "adapter", "create_enrolment", "enrolments+audit_events",
        {"enrolment_id": "E900000009", "audit_id": "A900000009", "student_id": e1["student_id"],
         "course_id": e1["course_id"], "semester": e1["semester"],
         "enrolment_date": "2027-01-15T08:00:00Z", "status": "ACTIVE"},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change,
        "Repeats an existing (student, course, semester) with a new enrolment_id")

    # References
    add("F01", "References", "I6", "registrar", "adapter", "create_enrolment", "enrolments+audit_events",
        {**enrol(10, student_id="S9999999"), "audit_id": "A900000010"},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Missing student; M1/M2 reject in application check")
    add("F02", "References", "I6", "registrar", "adapter", "create_enrolment", "enrolments+audit_events",
        {**enrol(11, course_id="C99999"), "audit_id": "A900000011"},
        "ACCEPT", "REJECT", "REJECT", "REJECT", no_change, "Missing course")
    add("F03", "References", "I6", "registrar", "direct", "insert", "enrolments",
        enrol(12, student_id="S9999998"), "ACCEPT", "BYPASS_ACCEPTS", "BYPASS_ACCEPTS", "REJECT",
        "Record whether the dangling enrolment persists",
        "Intentional bypass: direct write skips the application check. Report as a limitation, not a block")

    # Concurrency and atomicity
    sid, cid = key(30)
    add("C01", "Concurrency", "I5", "registrar x10", "adapter (barrier)", "create_enrolment x10",
        "enrolments+audit_events",
        {"attempts": 10, "enrolment_ids": [f"E9000001{k:02d}" for k in range(10)],
         "audit_ids": [f"A9000001{k:02d}" for k in range(10)],
         "student_id": sid, "course_id": cid, "semester": TEST_SEMESTER},
        "MEASURE", "ONE_COMMITS", "ONE_COMMITS", "ONE_COMMITS",
        "Count final enrolments and audits for this key from a separate connection",
        "Release all 10 at once with a barrier; keep each contender's result")
    sid, cid = key(31)
    add("T01", "Atomicity", "I7", "registrar", "adapter (failure switch on)", "create_enrolment",
        "enrolments+audit_events",
        {"enrolment_id": "E900000201", "audit_id": "A900000201", "student_id": sid, "course_id": cid,
         "semester": TEST_SEMESTER, "enrolment_date": "2027-01-15T08:00:00Z", "status": "ACTIVE",
         "inject_failure": "after_enrolment_before_audit"},
        "PARTIAL", "NEITHER_PERSISTS", "NEITHER_PERSISTS", "NEITHER_PERSISTS",
        "Check both collections/tables from a separate connection",
        "M0 writes separately, so the enrolment may remain without an audit; restore after recording")
    sid, cid = key(32)
    add("T02", "Atomicity", "I7, I8", "registrar", "adapter", "create_enrolment", "enrolments+audit_events",
        {"enrolment_id": "E900000202", "audit_id": "A900000202", "student_id": sid, "course_id": cid,
         "semester": TEST_SEMESTER, "enrolment_date": "2027-01-15T08:00:00Z", "status": "ACTIVE"},
        "BOTH_PERSIST", "BOTH_PERSIST", "BOTH_PERSIST", "BOTH_PERSIST", "One enrolment and one audit event")

    # Reporting security
    view_na = "N/A (projection on source)"
    add("S01", "Reporting security", "Access", "reporter", "direct", "read approved fields", "reporting view",
        "Read enrolment_id, student_id, course_id, semester, status for one course and semester",
        view_na, view_na, "ALLOW", "ALLOW", "Only approved fields returned")
    add("S02", "Reporting security", "Access", "reporter", "direct", "find/select", "enrolments (source)",
        "Read the source enrolments directly", "ALLOW", "ALLOW", "DENY", "DENY", "No source rows returned",
        "M0/M1 allowance is the weakness E4 measures")
    add("S03", "Reporting security", "Access", "reporter", "direct", "find/select name, email", "students (source)",
        "Read student name and email", "ALLOW", "ALLOW", "DENY", "DENY", "No personal fields returned",
        "Field hidden in a view is not the same as access denied; record which happened")
    for tid, act in [("S04", "insert"), ("S05", "update"), ("S06", "delete")]:
        add(tid, "Reporting security", "Access", "reporter", "direct", act, "enrolments",
            f"Attempt {act} on an enrolment", "DENY", "DENY", "DENY", "DENY", "Enrolments unchanged")
    add("S07", "Reporting security", "Access", "reporter", "direct", "redefine view", "reporting view",
        "collMod / CREATE OR REPLACE VIEW to add email", "N/A", "N/A", "DENY", "DENY", "View definition unchanged")
    add("S08", "Reporting security", "Access", "reporter", "direct", "grant role", "roles",
        "Grant itself read on source", "DENY", "DENY", "DENY", "DENY", "Roles unchanged")
    add("S09", "Reporting security", "Access", "unauthenticated", "direct", "read", "enrolments",
        "Connect without credentials and read", "DENY", "DENY", "DENY", "DENY", "Nothing returned")

    # Privilege boundary
    add("P01", "Privilege boundary", "Access", "registrar", "direct", "update", "students",
        {"student_id": s1["student_id"], "programme": "BSE"}, "DENY", "DENY", "DENY", "DENY",
        "Student unchanged", "Registrar role is the same in M0-M2")
    add("P02", "Privilege boundary", "Access", "registrar", "direct", "delete", "courses",
        {"course_id": "C00001"}, "DENY", "DENY", "DENY", "DENY", "Course unchanged")
    add("P03", "Privilege boundary", "Access", "registrar", "direct", "insert with bypassDocumentValidation",
        "enrolments", enrol(13, status="PENDING"), "N/A", "DENY", "DENY", "N/A",
        "No invalid enrolment stored", "Registrar must not hold the bypassDocumentValidation privilege")
    return rows


_DROP = object()


def realistic(n_students, n_courses, rng):
    """Students, courses, seed enrolments and W1 reservations for the realistic profile."""
    students = [{
        "student_id": f"S{i:07d}",
        "name": f"Student {i:07d}",
        "email": f"student{i:07d}@example.invalid",
        "programme": rng.choices(PROGRAMMES, R_PROGRAMME_WEIGHTS)[0],
    } for i in range(1, n_students + 1)]
    courses = [{
        "course_id": f"C{j:05d}",
        "title": f"Course {j:05d}",
        "credits": rng.choices([1, 2, 3, 4], R_CREDIT_WEIGHTS)[0],
    } for j in range(1, n_courses + 1)]
    course_ids = [c["course_id"] for c in courses]

    # Zipf-like popularity: rank courses in random order, weight = 1 / rank^s.
    ranks = list(range(1, n_courses + 1))
    rng.shuffle(ranks)
    weight = {cid: 1.0 / (r ** R_ZIPF_EXPONENT) for cid, r in zip(course_ids, ranks)}

    sems = list(R_SEMESTERS)
    raw, reserved = [], {}
    for s in students:
        k = rng.randint(R_COURSES_MIN, R_COURSES_MAX)
        # Weighted sampling without replacement (Efraimidis-Spirakis keys).
        keyed = sorted(course_ids, key=lambda c: rng.random() ** (1.0 / weight[c]), reverse=True)
        reserved[s["student_id"]] = keyed[k:k + COURSES_PER_STUDENT]
        for cid in keyed[:k]:
            sem = rng.choice(sems)
            start = R_SEMESTERS[sem]
            ts = start - timedelta(seconds=rng.randint(1, R_REGISTRATION_DAYS * 86_400))
            status = rng.choices(STATUSES, STATUS_WEIGHTS if sem == R_CURRENT else R_PAST_STATUS_WEIGHTS)[0]
            raw.append((ts, s["student_id"], cid, sem, status))
    raw.sort()
    enrolments = [{
        "enrolment_id": f"E{n:09d}", "student_id": sid, "course_id": cid, "semester": sem,
        "enrolment_date": iso(ts), "status": status,
    } for n, (ts, sid, cid, sem, status) in enumerate(raw, start=1)]
    trace_plan = [(sid, c) for sid, cs in reserved.items() for c in cs]
    return students, courses, enrolments, trace_plan, reserved


def generate(profile, seed, out_root):
    n_students, n_courses = PROFILES[profile]
    rng = random.Random(seed)
    design = "realistic" if profile.startswith("r") else "controlled"
    if design == "realistic":
        students, courses, enrolments, trace_plan, reserved = realistic(n_students, n_courses, rng)
        course_ids = [c["course_id"] for c in courses]
    else:
        students, courses, enrolments, trace_plan, reserved = controlled(n_students, n_courses, rng)
        course_ids = [c["course_id"] for c in courses]
    finish(profile, seed, out_root, design, students, courses, enrolments, trace_plan, reserved, course_ids)


def controlled(n_students, n_courses, rng):

    students = [{
        "student_id": f"S{i:07d}",
        "name": f"Student {i:07d}",
        "email": f"student{i:07d}@example.invalid",
        "programme": PROGRAMMES[(i - 1) % len(PROGRAMMES)],
    } for i in range(1, n_students + 1)]

    courses = [{
        "course_id": f"C{j:05d}",
        "title": f"Course {j:05d}",
        "credits": (j - 1) % 4 + 1,
    } for j in range(1, n_courses + 1)]
    course_ids = [c["course_id"] for c in courses]

    # Seed enrolments (2026S1) and W1 trace (2026S2): 20 distinct courses per student,
    # the first ten for the seed data, the next ten reserved for timed creates.
    enrolments = []
    seq = 0
    trace_plan = []
    reserved = {}
    for s in students:
        picks = rng.sample(course_ids, 2 * COURSES_PER_STUDENT)
        reserved[s["student_id"]] = picks[COURSES_PER_STUDENT:]
        for c in picks[:COURSES_PER_STUDENT]:
            seq += 1
            enrolments.append({
                "enrolment_id": f"E{seq:09d}",
                "student_id": s["student_id"],
                "course_id": c,
                "semester": SEED_SEMESTER,
                "enrolment_date": iso(SEED_START + timedelta(seconds=seq - 1)),
                "status": rng.choices(STATUSES, STATUS_WEIGHTS)[0],
            })
        trace_plan.extend((s["student_id"], c) for c in picks[COURSES_PER_STUDENT:])
    return students, courses, enrolments, trace_plan, reserved


def finish(profile, seed, out_root, design, students, courses, enrolments, trace_plan, reserved, course_ids):
    n_students, n_courses = len(students), len(courses)
    trace = []

    # Shuffle the trace so timed creates don't run student by student, then assign IDs.
    trace_rng = random.Random(seed + 1)
    trace_rng.shuffle(trace_plan)
    for k, (sid, cid) in enumerate(trace_plan, start=1):
        trace.append({
            "operation_seq": k,
            "enrolment_id": f"E{len(enrolments) + k:09d}",
            "audit_id": f"A{k:09d}",
            "student_id": sid,
            "course_id": cid,
            "semester": TRACE_SEMESTER,
            "enrolment_date": iso(TRACE_START + timedelta(seconds=k - 1)),
            "status": "ACTIVE",
        })

    # Fixed keys for W2-W5.
    current = R_CURRENT if design == "realistic" else SEED_SEMESTER
    pair_size = Counter((e["course_id"], e["semester"]) for e in enrolments)
    k_rng = random.Random(seed + 2)
    active_ids = [e["enrolment_id"] for e in enrolments if e["status"] == "ACTIVE"]
    w4_pool = k_rng.sample(active_ids, min(len(active_ids), W4_REPETITIONS * W4_PER_REPETITION))
    keys = {
        "note": "Keys are fixed by the seed. Use the same keys for every configuration.",
        "W2_student_ids": k_rng.sample([s["student_id"] for s in students], min(1_000, n_students)),
        "W3_W5_course_semester": [{"course_id": c, "semester": current,
                                   "enrolments_in_pair": pair_size.get((c, current), 0)}
                                  for c in k_rng.sample(course_ids, min(100, n_courses))],
        "W4_active_enrolment_ids_by_repetition": {
            f"rep{r + 1}": w4_pool[r * W4_PER_REPETITION:(r + 1) * W4_PER_REPETITION]
            for r in range(W4_REPETITIONS)
        },
        "W4_new_status": "COMPLETED",
    }

    out = out_root / profile
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    specs = [
        ("students", ["student_id", "name", "email", "programme"], students),
        ("courses", ["course_id", "title", "credits"], courses),
        ("enrolments", ["enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status"],
         enrolments),
        ("w1_trace", ["operation_seq", "enrolment_id", "audit_id", "student_id", "course_id", "semester",
                      "enrolment_date", "status"], trace),
    ]
    for name, fields, rows in specs:
        write_csv(out / f"{name}.csv", fields, rows)
        write_jsonl(out / f"{name}.jsonl", rows)
    (out / "workload_keys.json").write_text(json.dumps(keys, indent=2) + "\n", encoding="utf-8")
    write_csv(out / "test_cases.csv", TEST_FIELDS, make_test_cases(students, enrolments, reserved))

    for p in sorted(out.iterdir()):
        if p.name != "manifest.json":
            files[p.name] = {"bytes": p.stat().st_size, "sha256": sha256(p)}

    status_counts = Counter(e["status"] for e in enrolments)
    per_student = Counter(e["student_id"] for e in enrolments)
    per_course = Counter(e["course_id"] for e in enrolments)
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": seed,
        "profile": profile,
        "design": design,
        "counts": {"students": len(students), "courses": len(courses), "enrolments": len(enrolments),
                   "audit_events": 0, "w1_trace": len(trace)},
        "seed_semesters": sorted({e["semester"] for e in enrolments}),
        "trace_semester": TRACE_SEMESTER,
        "realized_status_percent": {s: round(100 * status_counts[s] / len(enrolments), 2) for s in STATUSES},
        "programme_counts": dict(Counter(s["programme"] for s in students)),
        "credit_counts": {str(k): v for k, v in sorted(Counter(c["credits"] for c in courses).items())},
        "enrolments_per_student": {"min": min(per_student.values()), "max": max(per_student.values()),
                                   "mean": round(len(enrolments) / n_students, 2)},
        "enrolments_per_course": {"min": min(per_course.get(c, 0) for c in course_ids),
                                  "median": sorted(per_course.get(c, 0) for c in course_ids)[n_courses // 2],
                                  "max": max(per_course.values())},
        "semester_counts": dict(sorted(Counter(e["semester"] for e in enrolments).items())),
        "files": files,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[{profile}, {design}] {len(students):,} students, {len(courses):,} courses, "
          f"{len(enrolments):,} enrolments, {len(trace):,} W1 trace rows -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", nargs="+", choices=list(PROFILES), default=["10k", "100k"])
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--output", default="data")
    a = ap.parse_args()
    for p in a.profiles:
        generate(p, a.seed, Path(a.output))


if __name__ == "__main__":
    main()
