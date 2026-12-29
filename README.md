# Evaluating Data Integrity, Access Control, and Performance in MongoDB and PostgreSQL for University Enrolment

SEG2102 Database Management Systems, final assessment (Sunway University).
Implementation, datasets, raw results and analysis scripts for the report in `report/TanXinYing_23030265_FinalReport.docx`.

The same university enrolment database is built four times and compared:

| Config | DBMS | Controls |
|---|---|---|
| M0 | MongoDB 8.0 | Authentication and workload indexes only (baseline) |
| M1 | MongoDB 8.0 | + `$jsonSchema` validators, unique indexes, transactional reference check, atomic audit write |
| M2 | MongoDB 8.0 | + restricted `enrolment_report` view and a reporter role that can read only the view |
| P1 | PostgreSQL 16 | Primary/foreign keys, CHECK, UNIQUE, owner-rights view, SELECT granted on the view only |

## Jupyter notebooks

The `notebooks/` folder runs the implementation and reproduces the results step by step. Open it with `jupyter notebook` (or VS Code) from the repository folder, with Docker Desktop running for notebooks 01–03.

| Notebook | What it runs | Report | Time |
|---|---|---|---|
| [`00_results_tables_and_figures.ipynb`](notebooks/00_results_tables_and_figures.ipynb) | Rebuilds every result table and figure from the saved raw logs and checks they are identical to the tables used in the report (no database needed) | Tables IX–XV, Figs. 7–12 | ~1 min |
| [`01_setup_and_E4_enforcement.ipynb`](notebooks/01_setup_and_E4_enforcement.ipynb) | Starts the databases, checks the connection, builds M0/M1/M2/P1 and runs the 36 E4 test cases | Table X | ~5 min |
| [`02_base_paper_TLC.ipynb`](notebooks/02_base_paper_TLC.ipynb) | Re-runs the base paper's three TLA+ model checks with TLC | Table IX | ~6 min |
| [`03_benchmark_demo.ipynb`](notebooks/03_benchmark_demo.ipynb) | Live W1–W5 benchmark on all four configurations, shown next to the report's E1 results | Table XI, Fig. 7 | ~5 min |

The notebooks are saved with their outputs. The full-length experiments (E1–E7, 5 repetitions each) take several hours and are run with `run_experiments.sh` (see *Reproduce*).

## Experiments

| ID | Question | Script | Output |
|---|---|---|---|
| Base paper | Re-run the isolation model checks of Schultz & Demirbas (PVLDB 2025) | `run_base_paper.sh` | `results/base_paper/` |
| E4 | What does each configuration enforce? (36 test cases) | `src/e4_tests.py` | `results/e4_results.csv` |
| E1 | Cost of integrity and restricted reporting (W1–W5, 100k) | `src/bench.py --tag e1` | `results/raw/e1/` |
| E2 | Growth: 10k vs 100k | `src/bench.py --tag e2_10k` | `results/raw/e2_10k/` |
| E6 | Skewed data (r100k) | `src/bench.py --tag e6` | `results/raw/e6/` |
| E5 | Three-member replica set: write concern, read routing, visibility delay | `src/e5_replication.py` | `results/raw/e5/` |
| E7 | Ablation: M1 with one mechanism removed at a time | `src/extra_experiments.py --only e7` | `results/raw/e7/` |
| E3 | Concurrency: 1, 2, 4, 8 clients, with CPU and memory | `src/extra_experiments.py --only e3 --e3-reps 5` | `results/raw/e3/` |
| Diagnostics | W3 order effect and per-step create timing | `src/diagnose.py` | `results/raw/diag/` |

## Execution evidence

All results in the report were produced by running this code on the environment below. The screenshots and logs here
show the code executing and the outputs matching the report. Full terminal outputs are in `evidence/logs/`.

| # | What it shows | Report |
|---|---|---|
| 1 | Docker containers running; MongoDB replica set PRIMARY, MongoDB 8.0.38, PostgreSQL 16.16 | Table V |
| 2 | E4: all 36 test cases executed on M0, M1, M2 and P1 | Table X |
| 3 | Live benchmark run of W1–W5 on all four configurations (short demo run) | Section IV-D |
| 4 | Report tables recomputed from the raw latency logs (420,000 recorded requests for E1) | Tables IX–XV |
| 5 | All charts regenerated from the raw logs | Figs. 7–12 |
| 6 | Base-paper TLC model checks: snapshot isolation holds over 8,454,961 states | Table IX |

**1. Environment and connection** (replica set PRIMARY, MongoDB 8.0.38, PostgreSQL 16.16)
![Connection check](evidence/screenshots/01_connection.png)

**2. E4 correctness and access-control tests** (36 cases on M0, M1, M2 and P1)
![E4 tests part 1](evidence/screenshots/02_e4_tests_1.png)
![E4 tests part 2](evidence/screenshots/02_e4_tests_2.png)
![E4 tests part 3](evidence/screenshots/02_e4_tests_3.png)

**3. Live benchmark run** (W1–W5 on all four configurations, short demo run)
![Benchmark demo](evidence/screenshots/03_benchmark_demo.png)

**4. Report tables recomputed from the raw results** (Tables IX–XV and diagnostics)
![Report tables part 1](evidence/screenshots/04_report_tables_1.png)
![Report tables part 2](evidence/screenshots/04_report_tables_2.png)
![Report tables part 3](evidence/screenshots/04_report_tables_3.png)

**5. Charts regenerated from the raw logs**
![Chart regeneration](evidence/screenshots/05_charts.png)

**6. Base-paper reproduction** (TLC: snapshot isolation holds over 8,454,961 states)
The full model-check output is in `results/base_paper/*.log` (screenshot 4, part 1, shows the summary).

### Graphs produced by the code (as used in the report)

| | |
|---|---|
| ![E1](figs/fig6_e1.png) E1 latency and throughput (Fig. 7) | ![E7](figs/fig12_e7.png) E7 ablation (Fig. 8) |
| ![E2](figs/fig7_e2.png) E2 growth (Fig. 9) | ![E6](figs/fig8_e6.png) E6 skew (Fig. 10) |
| ![E3](figs/fig11_e3.png) E3 concurrency (Fig. 11) | ![E5](figs/fig9_e5.png) E5 replication (Fig. 12) |

To produce this evidence yourself: open Docker Desktop and run `sh run_evidence.sh` from the repository folder
(about 15 minutes). The benchmark demo in step 3 uses short runs, so its timings vary slightly; the reported numbers come
from the full runs stored in `results/raw/` and are reproduced exactly by `python3 src/show_results.py`.

## Repository layout

```
src/common.py            builds M0/M1/M2 (setup_mongo) and P1 (setup_pg): validators, indexes, roles, users, views, loaders
src/ops.py               shared operation layer: create_enrolment, get_student_enrolments,
                         get_course_semester_enrolments, update_status, report_enrolments (one adapter per DBMS)
src/e4_tests.py          E4: 36-case correctness and access-control catalogue
src/bench.py             E1 / E2 / E6 latency and throughput benchmarks (raw per-request logs)
src/e5_replication.py    E5: three-member replica set, write concern and read routing
src/extra_experiments.py E3 concurrency sweep and E7 ablation
src/diagnose.py          follow-up diagnostics for W3 and the A4 ablation variant
src/analyse.py           analysis script for E1, E2, E4, E5, E6 tables and charts
src/analyse_extra.py     tables and charts for E3 and E7
src/evidence.py          console evidence figure (validator rejection, denied query, rollback)
src/show_results.py      prints every report table from the saved results (E1 recomputed from raw latency arrays)
run_evidence.sh          runs the evidence steps and saves terminal logs to evidence/logs/
run_base_paper.sh        downloads the base-paper artifact and runs its three TLC model checks in Docker
run_base_paper_large.sh  optional bounded check with three transactions (60-minute limit)
practice/step1..step8    hands-on scripts that demonstrate each mechanism (see IMPLEMENTATION_GUIDE)
datasets/                synthetic datasets 10k, 100k, r100k (seed 2102) + generator + validator
results/                 raw logs, aggregated tables, query plans, base-paper logs, diagnostics (from the reported runs)
figs/                    charts used in the report and diagram sources (.dot)
report/                  the final report (PDF)
IMPLEMENTATION_GUIDE.*   step-by-step guide from installation to results
evidence/                execution screenshots and terminal logs
docker-compose.yml       MongoDB (replica set rs1) + PostgreSQL, each capped at 2 CPUs / 3 GB
docker-compose.e5.yml    three-member MongoDB replica set rs3 for E5
```

## Environment of the reported results

Apple MacBook Air (Apple M5, 24 GB unified memory), macOS, Docker Desktop (Docker 29.9.3);
MongoDB 8.0.38 and PostgreSQL 16.16 in containers capped at 2 CPUs and 3 GB; benchmark client in Python 3 (Anaconda) on
the host. Writes use `w:"majority"`, `j:true`; transactions use read concern `snapshot`.

## Reproduce

```bash
pip install -r requirements.txt
docker compose up -d && sleep 15 && bash init_replica_set.sh      # Windows: .\init_replica_set.ps1
sh run_base_paper.sh                                              # base-paper model checks (a few minutes)
cd src
python e4_tests.py 100k
python bench.py --profile 100k  --tag e1
python bench.py --profile 10k   --workloads W1,W5    --tag e2_10k
python bench.py --profile r100k --workloads W2,W3,W5 --tag e6
python extra_experiments.py --only e7
python extra_experiments.py --only e3 --e3-reps 5
python diagnose.py
cd .. && docker compose -f docker-compose.e5.yml up -d && sleep 15 && bash init_e5_replica_set.sh && cd src
python e5_replication.py --requests 10000 --reps 5
python analyse.py && python analyse_extra.py && python evidence.py
```

Timings depend on the machine; the enforcement results (E4), the query plans and the model-check outcomes do not.

## Data and credentials

All data is synthetic: e-mail addresses use the reserved `example.invalid` domain. The passwords in the scripts are local
test defaults for a loopback-only test setup; change them before running anywhere else.
