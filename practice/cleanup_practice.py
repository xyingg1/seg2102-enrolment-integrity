"""Remove the practice databases from steps 3-7 (the real uni_m0..uni_p1 are not touched)."""
from _helpers import mongo_admin, pg_admin

m = mongo_admin()
for d in ("practice_m0", "practice_m1", "practice_m2"):
    try:
        m[d].command("dropAllUsersFromDatabase"); m[d].command("dropAllRolesFromDatabase")
    except Exception:
        pass
    m.drop_database(d)
pg_admin().execute("DROP SCHEMA IF EXISTS practice CASCADE")
print("Practice databases removed.")
