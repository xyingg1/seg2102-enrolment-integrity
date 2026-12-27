# SEG2102 Enrolment Datasets (generator version 1.1, seed 2102)

Seed data, operation traces and test cases for the SEG2102 project, built to the dataset specification in the Detailed Project Brief (Sections 5–7 and 13). All records are synthetic. Emails use the reserved `example.invalid` domain, so none can belong to a real mailbox.

## Contents

```
SEG2102_Datasets/
  generate_datasets.py     generator (Python 3.9+, standard library only)
  validate_datasets.py     dataset validator; writes validation_report.json
  validation_report.json   result for the supplied profiles (10k and 100k: 51/51; r100k: 53/53)
  data/10k/   data/100k/   controlled profiles (main experiments)
  data/r100k/              realistic profile (robustness experiment E6)
```

Each profile folder contains:

| File | Rows (10k / 100k) | Use |
|---|---:|---|
| `students.csv` / `.jsonl` | 1,000 / 10,000 | Seed parents |
| `courses.csv` / `.jsonl` | 100 / 300 | Seed parents |
| `enrolments.csv` / `.jsonl` | 10,000 / 100,000 | Seed enrolments, semester 2026S1 |
| `w1_trace.csv` / `.jsonl` | 10,000 / 100,000 | W1 create trace, semester 2026S2, with stable enrolment and audit IDs |
| `workload_keys.json` | | Fixed keys for W2, W3/W5 (with the number of enrolments in each course-semester pair) and W4 (five disjoint sets of 1,000 ACTIVE enrolments, one per repetition) |
| `test_cases.csv` | 36 cases | E4 catalogue with concrete IDs for this profile and expected outcomes for M0, M1, M2, P1 |
| `manifest.json` | | Counts, seed, realised percentages and SHA-256 of every file |

The 1m profile (100,000 students, 1,000 courses, 1,000,000 enrolments) isn't included because it's about 490 MB. Generate it after the feasibility pilot; it takes about 20 seconds:

```bash
python generate_datasets.py --profiles 1m --output data
python validate_datasets.py data/1m
```

Rerunning the generator with the same seed reproduces every file byte for byte. Compare against the SHA-256 values in `manifest.json`.

## Specification

| Item | Value |
|---|---|
| Students | `S0000001`, name `Student 0000001`, email `student0000001@example.invalid`, programme cycling BIS, BCS, BIT, BSE |
| Courses | `C00001`, title `Course 00001`, credits cycling 1, 2, 3, 4 |
| Enrolments | `E000000001`; exactly 10 distinct courses per student in 2026S1, chosen uniformly without replacement |
| Status | Weighted ACTIVE 70%, COMPLETED 20%, DROPPED 10% (100k realised: 70.08 / 19.93 / 9.99) |
| Enrolment dates | From 2026-01-01T00:00:01Z, one second apart (benchmark timestamps, not an academic calendar) |
| Audit events | Empty in all seed data. Seed enrolments are historical, so having no audit event is correct |
| W1 trace | 10 further courses per student in 2026S2, none overlapping that student's 2026S1 courses; shuffled; IDs continue after the seed (`E000010001…` at 10k) with audit IDs `A000000001…`; dates from 2026-07-01T00:00:01Z |
| Test keys | Semester 2027S1 and IDs `E9xxxxxxxx` / `A9xxxxxxxx`, which appear in neither the seed data nor the W1 trace |

## Realistic profile (r100k)

Same parent counts as 100k (10,000 students, 300 courses) and the same file layout, but with real-world variation. Use it for experiment E6 to check whether conclusions from the controlled data still hold.

| Feature | Controlled 100k | Realistic r100k |
|---|---|---|
| Enrolments | 100,000 | 100,165 |
| Courses per student | Exactly 10 | 6–14 (mean 10.02) |
| Course popularity | Even | Zipf-like (exponent 1.0): busiest course 8,342, median 126, quietest 43 |
| Seed semesters | 2026S1 | 2025S1, 2025S2, 2026S1 (about a third each) |
| Status | 70 / 20 / 10 ACTIVE / COMPLETED / DROPPED | Current semester as controlled; past semesters 85% COMPLETED, 15% DROPPED, never ACTIVE (overall 23.29 / 63.41 / 13.30) |
| Credits | Cycle 1–4 evenly | Weighted 10 / 20 / 40 / 30% |
| Programmes | Cycle evenly | Weighted 35 / 30 / 20 / 15% (BIS / BCS / BIT / BSE) |
| Enrolment dates | One second apart | Random within the 21 days before each semester starts; IDs follow date order |
| W1 trace, test cases | 2026S2 / 2027S1 | Same design |

W2 now returns 6–14 rows depending on the student, and W3/W5 hit both very busy and very quiet courses. `workload_keys.json` records each course-semester pair's size, so you can report results for busy and quiet courses separately.

```bash
python generate_datasets.py --profiles r100k --output data
python validate_datasets.py data/r100k
```

## Loading

Load **one format per entity**: CSV for PostgreSQL, JSONL for MongoDB.

- **Dates:** `enrolment_date` is an ISO 8601 UTC string in both formats. Parse it into a BSON date (MongoDB) or `TIMESTAMPTZ` (PostgreSQL) in your loader. Don't load the raw string into a collection whose validator requires a date.
- **Credits:** an integer in JSONL. Parse it as an integer when reading CSV.
- **Order:** load students and courses before enrolments.
- **W1 trace:** not seed data. Your benchmark reads it outside the timed phase and sends one create per row. At 100k it supports 100,000 fresh creates per reset.

Example PostgreSQL load (after creating tables and constraints):

```sql
\copy students   FROM 'data/100k/students.csv'   CSV HEADER
\copy courses    FROM 'data/100k/courses.csv'    CSV HEADER
\copy enrolments FROM 'data/100k/enrolments.csv' CSV HEADER
```

Example MongoDB load in Python (converts dates before inserting):

```python
import json
from datetime import datetime
def load(coll, path):
    docs = []
    for line in open(path, encoding="utf-8"):
        d = json.loads(line)
        if "enrolment_date" in d:
            d["enrolment_date"] = datetime.fromisoformat(d["enrolment_date"].replace("Z", "+00:00"))
        docs.append(d)
    coll.insert_many(docs, ordered=False)
```

## Test cases (`test_cases.csv`)

These are **specifications of tests to run, not results**. Columns: test ID, group, rule (I1–I8 or Access), actor, path (`adapter` = through the create/update workflow; `direct` = the account writing straight to the database), action, target, input (JSON), expected outcome per configuration, post-state assertion, notes.

| Group | IDs | Count |
|---|---|---:|
| Valid writes (incl. credits 1 and 4) | V01–V04 | 4 |
| Required fields and types | R01–R05 | 5 |
| Value rules | D01–D05 | 5 |
| Uniqueness | U01–U04 | 4 |
| References (incl. direct-write bypass) | F01–F03 | 3 |
| Concurrency (10 synchronised attempts) | C01 | 1 |
| Atomicity (injected failure; successful pair) | T01–T02 | 2 |
| Reporting security | S01–S09 | 9 |
| Privilege boundary | P01–P03 | 3 |

Expected-outcome codes: `ACCEPT`, `REJECT`, `ALLOW`, `DENY`, `ONE_COMMITS`, `PARTIAL`, `NEITHER_PERSISTS`, `BOTH_PERSIST`, `BYPASS_ACCEPTS` (a known limitation, not a block), `MEASURE` (no fixed expectation; record what happens), `N/A`.

How to run them:

- Run each case **in isolation** on a clean fixture, then reset or roll back. Every enrolment case uses its own student and a 2027S1 key, so it can only fail for the rule it targets.
- Add columns for actual outcome, error code, rejection layer (adapter, driver, validator, index, constraint, permission) and verdict when you record results.
- `R03` sends credits as the string `"3"`. Send it unconverted. In PostgreSQL, record whether the driver or the column rejects it.
- `S02`/`S03`: M0 and M1 use the ordinary reporting account against source data, so `ALLOW` there is the weakness being measured.
- `F03` is the intentional bypass: M1/M2 are expected to accept a dangling reference written directly by the registrar account. Report it as a boundary of the guarantee.

## Limitations to state in the report

The data is deliberately uniform: exactly 10 courses per student, a single seed semester, cycling credits and programmes, sequential IDs and one-second timestamps. This controls the workload but doesn't represent real registration patterns, skewed course popularity or production key distributions. Growing from 10k to 100k to 1m increases students and courses as well as enrolments, so the size experiment tests growth of the whole workload. The r100k profile exists to test whether the findings survive these simplifications; state its own limits too (Zipf exponent chosen, not fitted to real data).

`validation_report.json` checks the data files only. It isn't evidence that database constraints, transactions or permissions work. That's what experiment E4 tests.
