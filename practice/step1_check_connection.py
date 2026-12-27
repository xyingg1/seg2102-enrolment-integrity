"""STEP 1 - Check that Python can reach both databases."""
from _helpers import mongo_admin, pg_admin, title

title("STEP 1: connection check")
m = mongo_admin()
print("MongoDB version   :", m.server_info()["version"])
print("Replica set status:", m.admin.command("replSetGetStatus")["members"][0]["stateStr"], "(must say PRIMARY)")
p = pg_admin()
print("PostgreSQL version:", p.execute("SHOW server_version").fetchone()[0])
print("\nBoth databases are reachable. Go to step 2.")
