#!/bin/sh
# Execution evidence: runs the implementation step by step and saves every terminal output to
# evidence/logs/. Take a screenshot of the terminal after each step (see README, "Execution evidence").
# Run from the repository folder with Docker Desktop open:   sh run_evidence.sh
# Takes about 15 minutes (most of it the base-paper model checks in step 6).

set -e
LOG="$(pwd)/evidence/logs"
mkdir -p "$LOG" evidence/screenshots
pause() { printf "\n>>> Take screenshot %s now, then press Enter to continue... " "$1"; read dummy; }

echo "=== Step 0: start the databases ==="
docker compose up -d
sleep 10
docker compose ps | tee "$LOG/00_docker_ps.txt"
cd src

printf "\n=== Step 1: connection check (replica set PRIMARY, versions) ===\n"
python3 ../practice/step1_check_connection.py 2>&1 | tee "$LOG/01_connection.txt"
pause 01_connection

printf "\n=== Step 2: E4 correctness and access-control tests (36 cases x 4 configurations) ===\n"
python3 e4_tests.py 100k 2>&1 | tee "$LOG/02_e4_tests.txt"
pause 02_e4_tests

printf "\n=== Step 3: live benchmark demo (short run, all 4 configurations, W1-W5) ===\n"
echo "    Timings differ slightly from run to run; the report uses the full 5 x 5,000-operation runs in results/raw/e1."
python3 bench.py --profile 100k --tag demo --ops 1000 --warmup 200 --reps 1 2>&1 | tee "$LOG/03_benchmark_demo.txt"
pause 03_benchmark_demo

printf "\n=== Step 4: report tables recomputed from the saved raw results ===\n"
python3 show_results.py 2>&1 | tee "$LOG/04_report_tables.txt"
pause "04_report_tables (scroll up and take 2-3 screenshots to cover all tables)"

printf "\n=== Step 5: regenerate all charts from the raw logs ===\n"
python3 analyse.py 2>&1 | tail -20 | tee "$LOG/05_analyse.txt"
python3 analyse_extra.py 2>&1 | tail -20 | tee -a "$LOG/05_analyse.txt"
ls -la ../figs/*.png | tee -a "$LOG/05_analyse.txt"
open ../figs 2>/dev/null || true
pause "05_charts (screenshot the figs folder / open charts)"

cd ..
printf "\n=== Step 6: base-paper reproduction (TLC model checks, about 6 minutes) ===\n"
sh run_base_paper.sh 2>&1 | tee "$LOG/06_base_paper.txt"
pause 06_base_paper

printf "\nDone. Logs saved in evidence/logs/. Save your screenshots in evidence/screenshots/ with the names shown.\n"
