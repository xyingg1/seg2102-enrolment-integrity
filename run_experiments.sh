#!/usr/bin/env bash
# Runs E4, E1, E2, E6 and the analysis (about 40-60 minutes). Run from the kit folder.
set -e
cd "$(dirname "$0")/src"
python e4_tests.py 100k
python bench.py --profile 100k  --tag e1
python bench.py --profile 10k   --workloads W1,W5    --tag e2_10k
python bench.py --profile r100k --workloads W2,W3,W5 --tag e6
python analyse.py
python evidence.py
echo "Done. Tables: results/tables   Charts: figs   Raw logs: results/raw"
