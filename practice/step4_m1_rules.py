"""STEP 4 - M1: add a JSON Schema validator and a unique index."""
from datetime import datetime, timezone

from _helpers import mongo_admin, title, tryit

title("STEP 4: M1 = validator + unique index")
db = mongo_admin()["practice_m1"]
db.drop_collection("enrolments")
db.create_collection("enrolments", validationLevel="strict", validationAction="error", validator={"$jsonSchema": {
    "bsonType": "object",
    "required": ["enrolment_id", "student_id", "course_id", "semester", "enrolment_date", "status"],
    "properties": {
        "enrolment_id": {"bsonType": "string", "minLength": 1},
        "semester": {"bsonType": "string", "pattern": "^[0-9]{4}S[12]$"},
        "enrolment_date": {"bsonType": "date"},
        "status": {"enum": ["ACTIVE", "COMPLETED", "DROPPED"]}}}})
db.enrolments.create_index([("student_id", 1), ("course_id", 1), ("semester", 1)], unique=True)
print("Created practice_m1.enrolments with a $jsonSchema validator and a unique (student, course, semester) index.")
good = {"enrolment_id": "E1", "student_id": "S0000001", "course_id": "C00001", "semester": "2026S2",
        "enrolment_date": datetime(2026, 7, 1, tzinfo=timezone.utc), "status": "ACTIVE"}
tryit("insert a VALID enrolment", lambda: db.enrolments.insert_one(dict(good)).inserted_id)
tryit("insert status 'PENDING' (rule I3)", lambda: db.enrolments.insert_one(dict(good, enrolment_id="E2", course_id="C2", status="PENDING")))
tryit("insert semester '2026S3' (rule I3)", lambda: db.enrolments.insert_one(dict(good, enrolment_id="E3", course_id="C3", semester="2026S3")))
tryit("insert date as text '15/07/2026' (rule I2)", lambda: db.enrolments.insert_one(dict(good, enrolment_id="E4", course_id="C4", enrolment_date="15/07/2026")))
tryit("insert without student_id (rule I1)", lambda: db.enrolments.insert_one({k: v for k, v in dict(good, enrolment_id="E5").items() if k != "student_id"}))
tryit("insert same student+course+semester again (rule I5)", lambda: db.enrolments.insert_one(dict(good, enrolment_id="E6")))
print("\nLESSON: code 121 = validator rejected it; code 11000 = unique index rejected it.")
