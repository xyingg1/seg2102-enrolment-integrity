"""STEP 2 - Look at the dataset files before loading anything."""
import csv
import json
import os

from _helpers import DATA_ROOT, title

title("STEP 2: what is in the datasets?")
for profile in ("10k", "100k", "r100k"):
    m = json.load(open(os.path.join(DATA_ROOT, profile, "manifest.json")))
    counts = {k: v for k, v in m.items() if isinstance(v, (int, str)) and k in ("profile", "seed", "generator_version")}
    print(f"\nProfile {profile}:", counts)
    for f in ("students", "courses", "enrolments", "w1_trace"):
        with open(os.path.join(DATA_ROOT, profile, f + ".csv"), encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"  {f:<11} {n:>7,} rows")

p = os.path.join(DATA_ROOT, "100k")
print("\nOne row from each 100k file:")
for f in ("students", "courses", "enrolments", "w1_trace"):
    with open(os.path.join(p, f + ".csv"), encoding="utf-8") as fh:
        print(f"  {f}: {next(csv.DictReader(fh))}")
keys = json.load(open(os.path.join(p, "workload_keys.json")))
print("\nworkload_keys.json holds:", {k: (len(v) if hasattr(v, '__len__') else v) for k, v in keys.items()})
cases = list(csv.DictReader(open(os.path.join(p, "test_cases.csv"), encoding="utf-8")))
print(f"test_cases.csv holds {len(cases)} test cases, e.g. {cases[0]['test_id']}: {cases[0]['rule']}")
