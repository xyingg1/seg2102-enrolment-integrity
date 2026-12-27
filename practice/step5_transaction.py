"""STEP 5 - The create-enrolment transaction: reference check (I6) and all-or-nothing audit (I7)."""
from datetime import datetime, timezone

from _helpers import mongo_admin, title, tryit

title("STEP 5: transaction with reference check")
client = mongo_admin()
db = client["practice_m1"]
for c in ("students", "courses", "audit_events"):
    db.drop_collection(c)
db.students.insert_one({"student_id": "S0000001", "name": "Test Student"})
db.courses.insert_one({"course_id": "C00009", "title": "Databases", "credits": 4})


def create_enrolment(rec, fail_in_middle=False):
    with client.start_session() as s:
        with s.start_transaction():
            if db.students.find_one({"student_id": rec["student_id"]}, session=s) is None:
                raise ValueError("student does not exist -> abort")
            if db.courses.find_one({"course_id": rec["course_id"]}, session=s) is None:
                raise ValueError("course does not exist -> abort")
            db.enrolments.insert_one(dict(rec), session=s)
            if fail_in_middle:
                raise RuntimeError("simulated crash after the enrolment, before the audit")
            db.audit_events.insert_one({"audit_id": "A-" + rec["enrolment_id"], "enrolment_id": rec["enrolment_id"],
                                        "action": "CREATE", "event_time": datetime.now(timezone.utc)}, session=s)
    return "committed"


base = {"student_id": "S0000001", "course_id": "C00009", "semester": "2027S1",
        "enrolment_date": datetime(2027, 1, 15, tzinfo=timezone.utc), "status": "ACTIVE"}
tryit("create enrolment for a REAL student and course", lambda: create_enrolment(dict(base, enrolment_id="T1")))
tryit("create enrolment for student S9999999 (does not exist)", lambda: create_enrolment(dict(base, enrolment_id="T2", student_id="S9999999")))
tryit("create enrolment but crash before the audit is written", lambda: create_enrolment(dict(base, enrolment_id="T3", course_id="C00009", semester="2027S2"), fail_in_middle=True))
print("\nWhat is stored now?")
for e in ("T1", "T2", "T3"):
    print(f"  {e}: enrolments={db.enrolments.count_documents({'enrolment_id': e})}, audits={db.audit_events.count_documents({'enrolment_id': e})}")
print("\nLESSON: T1 saved both records; T2 was stopped by the Python check; T3 saved NOTHING because the transaction rolled back.")
tryit("BUT a direct insert that skips the Python check (test F03)", lambda: db.enrolments.insert_one(
    dict(base, enrolment_id="T4", student_id="S9999999", semester="2027S2")).inserted_id)
print("LESSON: the reference rule lives in our code, so a direct write can bypass it. PostgreSQL will stop this in step 7.")
