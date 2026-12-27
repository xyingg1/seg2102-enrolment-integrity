"""Capture console evidence for the report: validator rejection, denied reporter query, rollback check (M2)."""
import os
from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import mongo_admin, mongo_user
from ops import InjectedFailure, MongoOps

lines = []
out = lambda s="": lines.append(s)

reg = mongo_user("M2", "registrar")["uni_m2"]
out("$ python evidence.py   # configuration M2, registrar and reporter accounts")
out(">>> registrar: insert enrolment with status 'PENDING'   (case D01)")
try:
    reg.enrolments.insert_one({"enrolment_id": "E900000006", "student_id": "S0000016", "course_id": "C00057",
                               "semester": "2027S1", "enrolment_date": datetime(2027, 1, 15, tzinfo=timezone.utc), "status": "PENDING"})
except Exception as e:
    det = e.details.get("errInfo", {}).get("details", {}).get("schemaRulesNotSatisfied", [{}])[0]
    out(f"WriteError code={e.code}: {e.details.get('errmsg')}")
    prop = det.get("propertiesNotSatisfied", [{}])[0]
    out(f"  rule={det.get('operatorName')} property={prop.get('propertyName')} reason={prop.get('details', [{}])[0].get('reason')}")
out()
rep = mongo_user("M2", "reporter")["uni_m2"]
out(">>> reporter: db.students.find({}, {name:1, email:1})   (case S03)")
try:
    list(rep.students.find({}, {"name": 1, "email": 1}).limit(1))
except Exception as e:
    out(f"OperationFailure code={e.code} ({e.details.get('codeName')}): {str(e.details.get('errmsg'))[:78]}")
out(">>> reporter: db.enrolment_report.findOne()")
out("  " + str(rep.enrolment_report.find_one({"course_id": "C00102", "semester": "2026S1"}))[:92])
out()
out(">>> create_enrolment(E900000201, inject_failure=after_enrolment_before_audit)   (case T01)")
ops = MongoOps("M2")
try:
    ops.create_enrolment({"enrolment_id": "E900000201", "audit_id": "A900000201", "student_id": "S0000031", "course_id": "C00081",
                          "semester": "2027S1", "enrolment_date": datetime(2027, 1, 15, tzinfo=timezone.utc), "status": "ACTIVE"},
                         inject_failure=True)
except InjectedFailure:
    out("InjectedFailure raised -> transaction aborted")
adb = mongo_admin()["uni_m2"]
out(f"separate connection: enrolments={adb.enrolments.count_documents({'enrolment_id': 'E900000201'})}, "
    f"audit_events={adb.audit_events.count_documents({'enrolment_id': 'E900000201'})}")
print("\n".join(lines))
fig = plt.figure(figsize=(7.0, 0.16 * len(lines) + 0.2))
fig.patch.set_facecolor("#1e1e1e")
fig.text(0.01, 0.97, "\n".join(lines), family="DejaVu Sans Mono", fontsize=7.2, color="#e6e6e6", va="top", linespacing=1.35)
fig.savefig(os.path.join(os.path.dirname(__file__), "..", "figs", "fig_console.png"), dpi=300, facecolor=fig.get_facecolor())
