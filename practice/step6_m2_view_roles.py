"""STEP 6 - M2: a reporting view that shows only 5 fields, and a reporter user who can read ONLY the view."""
from pymongo import MongoClient

from _helpers import MONGO_HOST, mongo_admin, title, tryit

title("STEP 6: M2 = reporting view + reporter role")
admin = mongo_admin()
db = admin["practice_m2"]
try:
    db.command("dropAllUsersFromDatabase"); db.command("dropAllRolesFromDatabase")
except Exception:
    pass
admin.drop_database("practice_m2")
db.students.insert_one({"student_id": "S0000001", "name": "Test Student", "email": "s1@example.invalid"})
db.enrolments.insert_one({"enrolment_id": "E1", "student_id": "S0000001", "course_id": "C00009",
                          "semester": "2026S1", "status": "ACTIVE", "secret_note": "hidden"})
db.command("create", "enrolment_report", viewOn="enrolments", pipeline=[
    {"$project": {"_id": 0, "enrolment_id": 1, "student_id": 1, "course_id": 1, "semester": 1, "status": 1}}])
db.command("createRole", "reporter_role", roles=[],
           privileges=[{"resource": {"db": "practice_m2", "collection": "enrolment_report"}, "actions": ["find"]}])
db.command("createUser", "reporter_demo", pwd="demo_pw", roles=["reporter_role"])
print("Created view enrolment_report (5 fields), role reporter_role (find on the view only), user reporter_demo.")

rep = MongoClient(f"mongodb://reporter_demo:demo_pw@{MONGO_HOST}/?authSource=practice_m2&directConnection=true")["practice_m2"]
tryit("reporter reads the VIEW", lambda: rep.enrolment_report.find_one())
tryit("reporter reads the source enrolments collection", lambda: rep.enrolments.find_one())
tryit("reporter reads student names and emails", lambda: rep.students.find_one({}, {"name": 1, "email": 1}))
tryit("reporter tries to change a status", lambda: rep.enrolments.update_one({"enrolment_id": "E1"}, {"$set": {"status": "DROPPED"}}))
print("\nLESSON: the reporter sees exactly 5 approved fields; everything else is denied (code 13 = Unauthorized).")
