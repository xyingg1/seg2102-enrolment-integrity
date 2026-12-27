"""STEP 7 - P1: the same rules in PostgreSQL, where references are enforced by the database itself."""
import psycopg

from _helpers import pg_admin, title, tryit

title("STEP 7: P1 = PostgreSQL constraints")
a = pg_admin()
a.execute("DROP SCHEMA IF EXISTS practice CASCADE")
a.execute("""
CREATE SCHEMA practice;
CREATE TABLE practice.students (student_id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE practice.courses  (course_id TEXT PRIMARY KEY, credits INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 4));
CREATE TABLE practice.enrolments (
  enrolment_id TEXT PRIMARY KEY,
  student_id TEXT NOT NULL REFERENCES practice.students(student_id),
  course_id  TEXT NOT NULL REFERENCES practice.courses(course_id),
  semester   TEXT NOT NULL CHECK (semester ~ '^[0-9]{4}S[12]$'),
  status     TEXT NOT NULL CHECK (status IN ('ACTIVE','COMPLETED','DROPPED')),
  UNIQUE (student_id, course_id, semester));
INSERT INTO practice.students VALUES ('S0000001', 'Test Student');
INSERT INTO practice.courses VALUES ('C00009', 4);
""")
print("Created practice.students, courses, enrolments with PRIMARY KEY, FOREIGN KEY, CHECK and UNIQUE.")
ins = "INSERT INTO practice.enrolments VALUES (%s,%s,%s,%s,%s)"
tryit("insert a VALID enrolment", lambda: a.execute(ins, ("E1", "S0000001", "C00009", "2026S1", "ACTIVE")).rowcount)
tryit("insert for student S9999999 (foreign key, rule I6)", lambda: a.execute(ins, ("E2", "S9999999", "C00009", "2026S1", "ACTIVE")))
tryit("insert status 'PENDING' (CHECK, rule I3)", lambda: a.execute(ins, ("E3", "S0000001", "C00009", "2026S2", "PENDING")))
tryit("insert the same student+course+semester again (UNIQUE, rule I5)", lambda: a.execute(ins, ("E4", "S0000001", "C00009", "2026S1", "ACTIVE")))
tryit("insert a course with credits '3' as TEXT (test R03)", lambda: a.execute("INSERT INTO practice.courses VALUES ('C00010', %s)", ("3",)).rowcount)
print("  stored credits type:", a.execute("SELECT pg_typeof(credits) FROM practice.courses WHERE course_id='C00010'").fetchone())
print("\nLESSON: PostgreSQL rejects the missing student BY ITSELF (no Python check needed),")
print("but it quietly converts the text '3' to the number 3, where MongoDB's validator would reject it.")
