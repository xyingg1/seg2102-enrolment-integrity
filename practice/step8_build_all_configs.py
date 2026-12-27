"""STEP 8 - Build the four real configurations (M0, M1, M2, P1) from the 100k dataset and show what each contains."""
import sys

from _helpers import mongo_admin, pg_admin, title
from common import setup_mongo, setup_pg

profile = sys.argv[1] if len(sys.argv) > 1 else "100k"
title(f"STEP 8: building M0, M1, M2 and P1 from the {profile} dataset")
for cfg in ("M0", "M1", "M2"):
    print(f"\nBuilding {cfg} ...", flush=True)
    setup_mongo(cfg, profile)
    db = mongo_admin()[f"uni_{cfg.lower()}"]
    for c in ("students", "courses", "enrolments"):
        print(f"  {c:<11} {db[c].count_documents({}):>7,} documents")
    info = {c["name"]: c for c in db.list_collections()}
    print("  validator on enrolments:", "YES" if info["enrolments"].get("options", {}).get("validator") else "no")
    print("  enrolment indexes:", [(i["name"], "unique" if i.get("unique") else "") for i in db.enrolments.list_indexes()])
    print("  reporting view:", "enrolment_report" in info)
    print("  users:", [u["user"] for u in db.command("usersInfo")["users"]])
print("\nBuilding P1 ...", flush=True)
setup_pg(profile)
a = pg_admin("uni_p1")
for t in ("students", "courses", "enrolments"):
    print(f"  {t:<11} {a.execute(f'SELECT count(*) FROM enrol.{t}').fetchone()[0]:>7,} rows")
print("  constraints on enrolments:", [r[0] for r in a.execute(
    "SELECT conname FROM pg_constraint WHERE conrelid='enrol.enrolments'::regclass ORDER BY 1").fetchall()])
print("  reporter can SELECT from:", [r[0] for r in a.execute(
    "SELECT table_name FROM information_schema.role_table_grants WHERE grantee='reporter_p1'").fetchall()])
print("\nAll four configurations are ready. Next: python ../src/e4_tests.py 100k")
