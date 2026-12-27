# SEG2102 Implementation Guide

This guide takes you from an empty laptop to the full set of results in the report, one step at a time. Each step tells
you **what to run**, **what you should see**, **what it means** and **what it becomes in your report**.

Plan for about **one day** in total: 1 hour of setup, 2 hours of hands-on practice (Parts 4–8), about 1 hour of
automatic experiment runs (you can leave the laptop running), and the rest to write up.

---

## Part 0: What you are building

The project asks one question:

> *Can a MongoDB database stop bad data and hide private fields as well as PostgreSQL can, and how much slower does that make it?*

You build the same university enrolment database **four times**, each with more protection:

| Version | What it is | What it adds |
|---|---|---|
| **M0** | MongoDB, no rules | Nothing: the baseline |
| **M1** | MongoDB + rules | Validator (checks types and allowed values), unique indexes (no duplicates), a transaction that checks the student and course exist and saves the audit record together with the enrolment |
| **M2** | M1 + restricted reporting | A view that shows only 5 approved fields, and a reporter account that can read only that view |
| **P1** | PostgreSQL | The same rules using primary keys, foreign keys, CHECK and UNIQUE, plus a view and grants |

Then you **test** them:

- **E4 (correctness):** 36 attempts to break the rules. Which version blocks which?
- **E1, E2, E6 (speed):** time five everyday operations (W1–W5) on different data sizes and shapes.
- **E5 (replication):** run M2 on three copies of the database.

### The five operations (workloads)

| ID | Operation | Plain words |
|---|---|---|
| W1 | Create enrolment | Register a student for a course (and write an audit record) |
| W2 | Student lookup | List all courses one student is taking |
| W3 | Course lookup | List the first 100 students in a course for one semester |
| W4 | Status update | Change one enrolment from ACTIVE to COMPLETED |
| W5 | Report | Same as W3, but through the reporting account (5 fields only) |

### What is in this kit

```
SEG2102_Implementation_Kit/
  IMPLEMENTATION_GUIDE.md      this guide
  requirements.txt             Python packages
  docker-compose.yml           MongoDB + PostgreSQL for M0, M1, M2, P1
  docker-compose.e5.yml        three-member MongoDB replica set for E5
  init_replica_set.sh / .ps1   one-time MongoDB set-up (Mac / Windows)
  init_e5_replica_set.sh/.ps1  one-time set-up for E5
  run_experiments.sh / .ps1    runs E4, E1, E2, E6 and the analysis in one go
  datasets/                    the SEG2102 datasets (10k, 100k, r100k) + generator + validator
  practice/                    step1 ... step8 hands-on scripts (Parts 2-9 of this guide)
  src/                         the real experiment code
  figs/                        diagram sources (.dot) for the report figures
  reference_results/           the results already in the report, to compare yours with
```

---

## Part 1: Install the tools (about 30 minutes)

1. **Docker Desktop**: download from docker.com and install it. Open it and leave it running.
   - In Docker Desktop → Settings → Resources, give it **at least 6 GB of memory and 4 CPUs** if you can.
2. **Python 3.11 or newer**: python.org. On Windows, tick *"Add Python to PATH"* during installation.
3. **VS Code** (optional but helpful): code.visualstudio.com.
4. Unzip this kit somewhere simple, e.g. `Documents/SEG2102_Implementation_Kit`.
5. Open a terminal **in the kit folder** (in VS Code: *File → Open Folder*, then *Terminal → New Terminal*) and install the packages:

```bash
pip install -r requirements.txt
```

**Check:** `python --version` shows 3.11 or newer, and `docker --version` prints a version. On a Mac, if `python`
isn't found, use `python3` and `pip3` everywhere in this guide.

---

## Part 2: Start the databases (about 5 minutes)

From the kit folder:

**Mac**
```bash
docker compose up -d
sleep 15
./init_replica_set.sh
```

**Windows (PowerShell)**
```powershell
docker compose up -d
Start-Sleep -Seconds 15
.\init_replica_set.ps1
```

The first time, Docker downloads the MongoDB and PostgreSQL images (about 1 GB). The init script runs only once. It
makes MongoDB a one-member **replica set**, because MongoDB allows multi-document transactions only on a replica set,
and creates the `setup_admin` account the scripts use.

**Check:** run the first practice script:
```bash
cd practice
python step1_check_connection.py
```
You should see:
```
MongoDB version   : 8.0.x
Replica set status: PRIMARY (must say PRIMARY)
PostgreSQL version: 16.x
```

> **In your report (III-C step 5, Table V):** the environment is MongoDB 8.0 and PostgreSQL 16 in Docker containers,
> each limited to 2 CPUs and 3 GB of memory, on *your laptop* (write your laptop's CPU, RAM and OS).

---

## Part 3: Understand the datasets

The datasets are synthetic: made by a program, not real students. That protects privacy and means anyone can recreate
exactly the same files (seed 2102).

| Profile | Students | Courses | Enrolments | Used for |
|---|---:|---:|---:|---|
| `10k` | 1,000 | 100 | 10,000 | E2 (small size) |
| `100k` | 10,000 | 300 | 100,000 | E1, E2, E4, E5 (main) |
| `r100k` | 10,000 | 300 | 100,165 | E6: "realistic", some courses very popular |

Every profile folder has the same files:

| File | What it holds | Used by |
|---|---|---|
| `students.csv/.jsonl` | student_id, name, email, programme | Loaded into every configuration |
| `courses.csv/.jsonl` | course_id, title, credits (1–4) | Loaded into every configuration |
| `enrolments.csv/.jsonl` | Existing enrolments (semester 2026S1) | Loaded into every configuration |
| `w1_trace.csv/.jsonl` | New enrolments to create (semester 2026S2) | W1 create workload |
| `workload_keys.json` | Which students / courses / enrolments each workload uses | W2–W5 |
| `test_cases.csv` | The 36 E4 tests with the expected result for M0, M1, M2, P1 | E4 |
| `manifest.json` | Counts and a SHA-256 checksum of every file | Checking the data is unchanged |

The `.csv` and `.jsonl` files hold the same data. PostgreSQL loads the CSV and MongoDB loads the JSONL.

**Run:**
```bash
python step2_explore_datasets.py
```
It prints the row counts and one example row from each file. Open `datasets/data/100k/test_cases.csv` in Excel too,
and read a few test cases. Each row is one attempt to break a rule, with the expected result for each configuration.

**Optional check that the data is correct:**
```bash
python ../datasets/validate_datasets.py ../datasets/data/100k
```

> **In your report (III-C step 4, Table IV):** synthetic data from a seeded generator, for privacy, control and
> reproducibility; controlled profiles (every student takes exactly 10 courses) and one skewed profile; all files
> passed the validator checks.

---

## Part 4: M0, a database with no rules

**Run:** `python step3_m0_no_rules.py`

**You should see:** both bad inserts → `ACCEPTED`.

**What it means:** a MongoDB collection accepts any document unless you add rules. A made-up status, a missing student
and duplicates are all stored. That's why M0 is the baseline: it shows the speed **without** any protection.

> **In your report (III-D):** M0 has only the indexes needed for speed (the same indexes as every other configuration),
> and authentication, but no validator, no unique business keys and no transactions.

---

## Part 5: M1, adding rules (validator and unique index)

**Run:** `python step4_m1_rules.py`

**You should see:**
```
insert a VALID enrolment                          -> ACCEPTED
insert status 'PENDING' (rule I3)                 -> REJECTED code=121
insert semester '2026S3' (rule I3)                -> REJECTED code=121
insert date as text '15/07/2026' (rule I2)        -> REJECTED code=121
insert without student_id (rule I1)               -> REJECTED code=121
insert same student+course+semester again (I5)    -> REJECTED code=11000
```

**What it means:**

- A **validator** (`$jsonSchema`) is a rulebook attached to the collection. **Code 121** means "Document failed
  validation".

- A **unique index** stops two documents having the same value. **Code 11000** means "duplicate key".

### The eight integrity rules

| Rule | Meaning | M1/M2 uses | P1 uses |
|---|---|---|---|
| I1 | Required fields present and not empty | Validator `required`, `minLength` | NOT NULL, CHECK |
| I2 | Correct data types | Validator `bsonType` | Column types |
| I3 | Allowed values (status, semester format, credits 1–4) | Validator `enum`, `pattern`, min/max | CHECK |
| I4 | IDs are unique | Unique indexes | Primary keys |
| I5 | A student can't enrol in the same course twice in a semester | Compound unique index | UNIQUE |
| I6 | The student and course must exist | Python check inside a transaction | Foreign keys |
| I7 | Enrolment and audit record saved together | Transaction | Transaction |
| I8 | At most one CREATE audit per enrolment | Unique index | UNIQUE + foreign key |

**Look at the real code:** open `src/common.py`, function `mongo_validators()`. It holds the full validators for all
four collections. Then look at `setup_mongo()`, where `strict = cfg in ("M1", "M2")` switches the rules on.

---

## Part 6: The create-enrolment transaction (rules I6 and I7)

**Run:** `python step5_transaction.py`

**You should see:**
```
create enrolment for a REAL student and course            -> ACCEPTED (committed)
create enrolment for student S9999999 (does not exist)    -> REJECTED ... student does not exist
create enrolment but crash before the audit is written    -> REJECTED ... simulated crash
  T1: enrolments=1, audits=1
  T2: enrolments=0, audits=0
  T3: enrolments=0, audits=0        <- nothing saved: the transaction rolled back
BUT a direct insert that skips the Python check (test F03) -> ACCEPTED
```

**What it means:**

1. MongoDB has **no foreign keys**. To check that a student exists, our Python code looks the student up **inside a
   transaction** before inserting.

2. A **transaction** is all-or-nothing: if anything fails, everything in it is undone. That's why T3 saved nothing,
   not even the enrolment.

3. **The important weakness (test F03):** the existence check lives in our Python code, not in the database. Anyone
   who writes to the collection directly skips it, and the dangling enrolment is stored. PostgreSQL doesn't have this
   problem (Part 8).

**Look at the real code:** `src/ops.py`, method `MongoOps.create_enrolment`. It's the same logic as the practice script,
plus a retry of up to 3 times when MongoDB reports a temporary conflict (`TransientTransactionError`).

> **In your report (III-D, Fig. 3 workflow):** describe these steps: start the transaction, check the student,
> check the course, insert the enrolment, insert the audit, commit; any failure → abort; retry ≤ 3 times with the same IDs.

---

## Part 7: M2, restricted reporting (view and role)

**Run:** `python step6_m2_view_roles.py`

**You should see:**
```
reporter reads the VIEW                        -> ACCEPTED {5 fields only}
reporter reads the source enrolments collection-> REJECTED code=13 not authorized
reporter reads student names and emails        -> REJECTED code=13 not authorized
reporter tries to change a status              -> REJECTED code=13 not authorized
```

**What it means:**

- A **view** is a saved query that looks like a collection. Ours shows only `enrolment_id, student_id, course_id,
  semester, status`, and hides everything else.

- A **role** is a set of permissions. `reporter_role` may only `find` on the view, so the reporter can't read the source
  collections, see names or emails, or change anything. **Code 13** means "Unauthorized".

- In M0 and M1 there's no view, so the ordinary reporter account reads the source collections and **can** see names and
  emails. That's the access-control weakness M2 fixes.

**Look at the real code:** `setup_mongo()` in `src/common.py`: `createRole` for `registrar_role` and `reporter_role`,
and `create ... viewOn` for the view.

---

## Part 8: P1, the same rules in PostgreSQL

**Run:** `python step7_p1_postgres.py`

**You should see:**
```
insert a VALID enrolment                                 -> ACCEPTED
insert for student S9999999 (foreign key, rule I6)       -> REJECTED ForeignKeyViolation
insert status 'PENDING' (CHECK, rule I3)                 -> REJECTED CheckViolation
insert the same student+course+semester again (UNIQUE)   -> REJECTED UniqueViolation
insert a course with credits '3' as TEXT (test R03)      -> ACCEPTED, stored as integer
```

**What it means:**

- PostgreSQL rejects the missing student **by itself**, with no Python check, so even a direct write can't bypass it.
  That's the biggest integrity difference between P1 and M2.

- But PostgreSQL quietly **converts** the text `"3"` into the number 3, whereas MongoDB's validator rejects the wrong
  type. That's a small point in MongoDB's favour.

**Look at the real code:** `P1_DDL` in `src/common.py`: tables, constraints, the `enrolment_report` view, and the
`GRANT` statements that let the reporter SELECT only from the view.

**Clean up the practice databases:** `python cleanup_practice.py`

---

## Part 9: Build the four real configurations

**Run:** `python step8_build_all_configs.py 100k` (about 1–2 minutes)

It loads the full 100k dataset into all four configurations and prints what each contains: document counts, whether
there's a validator, the indexes, the view and the users. Check that:

- M0 has **no** validator and no unique business indexes
- M1 and M2 have the validator and `uniq_student_course_sem`
- Only M2 has `enrolment_report`
- P1 has foreign keys, CHECK constraints and `uniq_student_course_sem`, and the reporter can only SELECT from `enrolment_report`

### How the real code is organised (read these while it runs)

| File | What it does |
|---|---|
| `src/common.py` | Connections; `setup_mongo(cfg, profile)` builds M0/M1/M2; `setup_pg(profile)` builds P1; storage measurements |
| `src/ops.py` | The shared operation layer: `create_enrolment`, `get_student_enrolments`, `get_course_semester_enrolments`, `update_status`, `report_enrolments`, one class per DBMS |
| `src/e4_tests.py` | Runs the 36 test cases on all four configurations |
| `src/bench.py` | Times W1–W5 (E1, E2, E6) and saves every request's latency |
| `src/e5_replication.py` | Mixed workload on the three-member replica set (E5) |
| `src/analyse.py` | Turns the raw logs into every table and chart |
| `src/evidence.py` | Makes the console screenshot figure |

---

## Part 10: Run the correctness tests (E4, about 2 minutes)

```bash
cd ../src
python e4_tests.py 100k
```

Every line shows `config  test_id  expected -> actual`. When it finishes, open `results/e4_results.csv` in Excel. The
`verdict` column should say `as expected` for every row except two, and both are real findings, not
errors: **M0 P03** (the registrar is denied instead of "not applicable") and **P1 R03** (PostgreSQL accepts `"3"`).
Compare with `reference_results/e4_results.csv`.

The key results to understand (Table IX in the report):

- **M0** accepts every bad write (rejection rate 0/17).
- **M1 and M2** reject 16/17. The one they miss is **F03**, the direct write that bypasses the Python reference check.
- **P1** rejects 16/17. The one it misses is **R03**, where `"3"` is converted to 3.
- **C01:** ten people try to enrol the same student at the same moment → M0 saves all 10, the others save exactly 1.
- **T01:** crash between the two writes → M0 keeps half the data, the others keep nothing.
- **S02–S03:** the reporter can read personal fields in M0 and M1 but not in M2 or P1.

---

## Part 11: Run the speed experiments (E1, E2, E6, about 40–60 minutes)

From the kit folder, start everything and leave the laptop plugged in (don't use it heavily while it runs, or the timings get noisy):

**Mac:** `./run_experiments.sh`    **Windows:** `.\run_experiments.ps1`

What happens:

1. **E1:** 100k data, all five workloads, all four configurations, **5 repetitions** of 5,000 operations each
   (W4: 1,000), after 1,000 warm-up operations. The configuration order rotates each repetition so none is always first.

2. **E2:** the same for W1 and W5 on the 10k data, to see the effect of size.
3. **E6:** W2, W3 and W5 on the skewed r100k data.
4. **analyse.py** builds all the tables (`results/tables/`) and charts (`figs/fig6_e1.png` …).
5. **evidence.py** makes the console screenshot (`figs/fig_console.png`).

**Your numbers will differ from the report's**, because your laptop isn't the machine I used. That's expected. Check
that the **patterns** match `reference_results/tables/`:

- M1 is slower than M0 on W1 (creates)
- M2 is clearly slower than M1 on W5 (reports)
- P1 is the fastest on every workload

If you use your own numbers, update Tables V and IX–XIII, the figures and every number in the text.

---

## Part 12: The replication experiment (E5, about 15 minutes)

Keep the main containers running and start the three-member replica set:

**Mac**
```bash
docker compose -f docker-compose.e5.yml up -d
sleep 15
./init_e5_replica_set.sh
cd src && python e5_replication.py --requests 10000 --reps 5 && python analyse.py
```
**Windows**
```powershell
docker compose -f docker-compose.e5.yml up -d
Start-Sleep -Seconds 15
.\init_e5_replica_set.ps1
cd src; python e5_replication.py --requests 10000 --reps 5; python analyse.py
```
The init script should end with one `PRIMARY` and two `SECONDARY` members. E5 compares four set-ups: one member with
majority writes, three members with `w:1`, three members with `w:"majority"`, and three members reading reports from a
secondary. It also measures how long a new write takes to appear on a secondary (the "visibility delay").

---

## Part 12b: Extra experiments from the assignment tips (E3 and E7, about 25–35 minutes)

Your lecturer's tips ask for **concurrency scalability**, **resource use (CPU, RAM)** and an **ablation study**.
One script runs all three. Keep the main containers running (`docker compose up -d`), plug in the laptop, close other
apps, then from the `src` folder:

```bash
caffeinate -i python3 extra_experiments.py
python3 analyse_extra.py
```

- **E7, ablation:** builds six versions of M1, each with one part removed (validator, unique indexes, reference check,
  transaction, or everything). It measures W1 create latency for each and checks which protection is lost.
- **E3, concurrency:** runs W1 and W5 with 1, 2, 4 and 8 clients on M0, M1, M2 and P1, and samples `docker stats` to
  record the CPU and memory of the database containers.

Results: `results/tables/e7_agg.csv`, `e7_probes.csv`, `e3_agg.csv`, and the charts `figs/fig11_e3.png` and `figs/fig12_e7.png`.

---

## Part 13: Screenshots for your report

Take these while you work. They're good evidence for III-D and IV-B:

| # | Screenshot | From |
|---|---|---|
| 1 | `docker ps` showing `seg_mongo` and `seg_postgres` running | Part 2 |
| 2 | Validator rejection, **code=121** | Part 5 (step4) |
| 3 | Duplicate rejection, **code=11000** | Part 5 (step4) |
| 4 | Rollback: T3 shows `enrolments=0, audits=0` | Part 6 (step5) |
| 5 | Reporter denied, **code=13 not authorized** | Part 7 (step6) |
| 6 | PostgreSQL **ForeignKeyViolation** | Part 8 (step7) |
| 7 | E4 finishing, or `e4_results.csv` open in Excel | Part 10 |

---

## Part 14: What to write in III-D (Implementation of the Solutions)

Write each part in your own words, from what you did above:

| Subsection | What to explain | Based on |
|---|---|---|
| 1) Data model | Four collections/tables; enrolments **reference** students and courses rather than embedding them, and why (bounded documents, course queries stay indexable, same model as P1) | Fig. 1 (ER diagram), Part 3 |
| 2) Integrity rules and configurations | The eight rules and which mechanism each configuration uses | Rules table above (Table VII), Parts 4–5 |
| 3) Architecture and trust boundary | Python operation layer with one adapter per DBMS; registrar and reporter accounts; the direct-write bypass path | Fig. 2, Part 9 file table |
| 4) Create-enrolment workflow | The transaction steps, abort on any failure, retry ≤ 3 | Fig. 3, Part 6 |
| 5) Access control and reporting view | View with 5 fields, reporter role with find on the view only; P1 view + GRANT | Table VIII, Parts 7–8 |
| 6) Indexes, query plans and replica set | Same speed indexes everywhere; extra unique indexes in M1/M2; one-member replica set because transactions need it; three members for E5 | Fig. 4, Parts 2 and 12 |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `docker: command not found` | Docker Desktop isn't installed or isn't running. Open it and wait until it says "running". |
| `port is already allocated` | Something else uses 27017 or 5433. Stop it, or change the left-hand port in `docker-compose.yml` and in `src/common.py`. |
| `rs.initiate` says *already initialized* | That's fine: it was already done. Continue. |
| `Authentication failed` in step 1 | The init script didn't finish. Run `docker compose down -v`, then repeat Part 2. |
| `not primary` / `ServerSelectionTimeoutError` | Wait 20 seconds after the init script and try again. |
| `ModuleNotFoundError: pymongo` | Run `pip install -r requirements.txt` again (or `pip3`). |
| `python` not found on Mac | Use `python3`. |
| Experiments are very slow | Close other programs; give Docker more CPU and memory (Part 1). |
| Want to start completely fresh | `docker compose down -v` (also `-f docker-compose.e5.yml down -v`), then Part 2. |

If something else goes wrong, copy the **whole error message** and ask.
