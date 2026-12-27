"""STEP 3 - M0: a MongoDB collection with NO rules accepts anything."""
from _helpers import mongo_admin, title, tryit

title("STEP 3: M0 = no rules")
db = mongo_admin()["practice_m0"]
db.drop_collection("enrolments")
db.create_collection("enrolments")
db.enrolments.create_index([("course_id", 1), ("semester", 1), ("enrolment_id", 1)])
print("Created practice_m0.enrolments with one ordinary index (for speed, not rules).")
tryit("insert a document with a made-up status and no student", lambda: db.enrolments.insert_one(
    {"enrolment_id": "BAD1", "status": "PENDING", "credits": "lots"}).inserted_id)
tryit("insert the SAME enrolment twice", lambda: db.enrolments.insert_one(
    {"enrolment_id": "DUP", "student_id": "S1", "course_id": "C1", "semester": "2026S1"}) and
    db.enrolments.insert_one({"enrolment_id": "DUP2", "student_id": "S1", "course_id": "C1", "semester": "2026S1"}).inserted_id)
print("\nLESSON: both bad writes were ACCEPTED. MongoDB enforces nothing unless you add rules.")
