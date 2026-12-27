"""
Validate generated SEG2102 dataset profiles.

Checks: manifest checksums, row counts, CSV/JSONL equivalence, unique IDs, parent
references, allowed values, identifier formats, the compound key
(student_id, course_id, semester), and that the W1 trace never collides with seed data.

This validates the DATA FILES only. It is not evidence that database constraints,
transactions or permissions work; those are tested in the project (experiment E4).

Usage:
    python validate_datasets.py data/10k data/100k
"""

import csv
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

PROGRAMMES = {"BIS", "BCS", "BIT", "BSE"}
STATUSES = {"ACTIVE", "COMPLETED", "DROPPED"}
SEMESTER_RE = re.compile(r"^\d{4}S[12]$")
FORMATS = {
    "student_id": re.compile(r"^S\d{7}$"),
    "course_id": re.compile(r"^C\d{5}$"),
    "enrolment_id": re.compile(r"^E\d{9}$"),
    "audit_id": re.compile(r"^A\d{9}$"),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def is_utc(ts):
    try:
        return ts.endswith("Z") and datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ") is not None
    except ValueError:
        return False


def validate(folder):
    folder = Path(folder)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for fname, meta in manifest["files"].items():
        check(f"checksum {fname}", sha256(folder / fname) == meta["sha256"])

    data = {}
    for name in ["students", "courses", "enrolments", "w1_trace"]:
        rows_csv = read_csv(folder / f"{name}.csv")
        rows_json = read_jsonl(folder / f"{name}.jsonl")
        as_str = [{k: str(v) for k, v in r.items()} for r in rows_json]
        check(f"{name}: CSV and JSONL hold the same records", rows_csv == as_str)
        data[name] = rows_json

    st, co, en, tr = data["students"], data["courses"], data["enrolments"], data["w1_trace"]
    c = manifest["counts"]
    check("row counts match manifest",
          (len(st), len(co), len(en), len(tr)) == (c["students"], c["courses"], c["enrolments"], c["w1_trace"]),
          f"{len(st)}/{len(co)}/{len(en)}/{len(tr)}")

    sids = {s["student_id"] for s in st}
    cids = {x["course_id"] for x in co}
    check("student_id unique", len(sids) == len(st))
    check("course_id unique", len(cids) == len(co))
    seed_eids = {e["enrolment_id"] for e in en}
    check("enrolment_id unique in seed", len(seed_eids) == len(en))
    check("enrolment_id unique across seed and W1 trace",
          len(seed_eids | {t["enrolment_id"] for t in tr}) == len(en) + len(tr))
    check("audit_id unique in W1 trace", len({t["audit_id"] for t in tr}) == len(tr))

    for rows, label in [(st, "students"), (co, "courses"), (en, "enrolments"), (tr, "w1_trace")]:
        for field, rx in FORMATS.items():
            if rows and field in rows[0]:
                check(f"{label}.{field} format", all(rx.match(r[field]) for r in rows))
        check(f"{label}: no empty or null values",
              all(v is not None and v != "" for r in rows for v in r.values()))

    check("programme values allowed", all(s["programme"] in PROGRAMMES for s in st))
    check("credits are integers 1-4", all(isinstance(x["credits"], int) and 1 <= x["credits"] <= 4 for x in co))
    for rows, label in [(en, "seed"), (tr, "W1 trace")]:
        check(f"{label}: status values allowed", all(e["status"] in STATUSES for e in rows))
        check(f"{label}: semester format", all(SEMESTER_RE.match(e["semester"]) for e in rows))
        check(f"{label}: enrolment_date is ISO 8601 UTC", all(is_utc(e["enrolment_date"]) for e in rows))
        check(f"{label}: every student_id exists", all(e["student_id"] in sids for e in rows))
        check(f"{label}: every course_id exists", all(e["course_id"] in cids for e in rows))

    seed_keys = {(e["student_id"], e["course_id"], e["semester"]) for e in en}
    trace_keys = {(t["student_id"], t["course_id"], t["semester"]) for t in tr}
    check("compound key unique in seed", len(seed_keys) == len(en))
    check("compound key unique in W1 trace", len(trace_keys) == len(tr))
    check("W1 trace never collides with seed", not (seed_keys & trace_keys))

    per_student = {}
    for e in en:
        per_student[e["student_id"]] = per_student.get(e["student_id"], 0) + 1
    if manifest.get("design", "controlled") == "controlled":
        check("each student has exactly 10 seed enrolments",
              len(per_student) == len(st) and set(per_student.values()) == {10})
    else:
        check("each student has 6-14 seed enrolments",
              len(per_student) == len(st) and all(6 <= v <= 14 for v in per_student.values()))
        per_course = {}
        for e in en:
            per_course[e["course_id"]] = per_course.get(e["course_id"], 0) + 1
        counts = sorted(per_course.values())
        check("course popularity is skewed (busiest course >= 5x median)",
              counts[-1] >= 5 * counts[len(counts) // 2], f"max {counts[-1]}, median {counts[len(counts) // 2]}")
        past_active = sum(1 for e in en if e["semester"] != "2026S1" and e["status"] == "ACTIVE")
        check("no ACTIVE enrolments in past semesters", past_active == 0)

    keys = json.loads((folder / "workload_keys.json").read_text(encoding="utf-8"))
    w4 = [i for rep in keys["W4_active_enrolment_ids_by_repetition"].values() for i in rep]
    status_of = {e["enrolment_id"]: e["status"] for e in en}
    check("W4 targets are ACTIVE seed enrolments", all(status_of.get(i) == "ACTIVE" for i in w4))
    check("W4 repetition sets are disjoint", len(w4) == len(set(w4)))

    passed = sum(ch["passed"] for ch in checks)
    return {"profile": folder.name, "passed": passed, "failed": len(checks) - passed, "checks": checks}


def main():
    folders = sys.argv[1:] or ["data/10k", "data/100k"]
    report = {"note": "Dataset validation only; not a database performance or security result.",
              "profiles": [validate(f) for f in folders]}
    Path("validation_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for p in report["profiles"]:
        print(f"{p['profile']}: {p['passed']} passed, {p['failed']} failed")
        for ch in p["checks"]:
            if not ch["passed"]:
                print(f"  FAILED: {ch['check']} {ch['detail']}")
    sys.exit(1 if any(p["failed"] for p in report["profiles"]) else 0)


if __name__ == "__main__":
    main()
