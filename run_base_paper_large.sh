#!/bin/sh
# Larger check of the base paper's snapshot-isolation claim: 3 transactions instead of 2.
# The state space grows very fast, so TLC is stopped after 60 minutes; the log then
# shows how many states were explored without finding a violation (a bounded check).
# Run from the repository folder, after run_base_paper.sh:   sh run_base_paper_large.sh

OUT="$(pwd)/results/base_paper"
mkdir -p "$OUT"
cd vldb25-dist-txns-main || { echo "Run run_base_paper.sh first"; exit 1; }

# Same model as the published snapshot check, with a third transaction.
sed 's/TxId = {t1,t2}/TxId = {t1,t2,t3}/' models/MCMultiShardTxn_snapshot.cfg > models/MCMultiShardTxn_snapshot_3txn.cfg
grep "TxId" models/MCMultiShardTxn_snapshot_3txn.cfg

echo "=== snapshot_SI_3txn (started $(date '+%H:%M:%S'), stops after 60 min) ==="
docker run --rm -v "$(pwd)":/w -w /w eclipse-temurin:21-jre \
  timeout 3600 java -XX:+UseParallelGC -XX:MaxRAMPercentage=75 -cp lib/tla2tools-v1.8.jar tlc2.TLC \
  -workers auto -deadlock -config models/MCMultiShardTxn_snapshot_3txn.cfg MCMultiShardTxn \
  > "$OUT/snapshot_SI_3txn.log" 2>&1
echo "exit code $? (124 = stopped by the 60-minute limit)" >> "$OUT/snapshot_SI_3txn.log"
grep -E "No error has been found|is violated|Progress|Finished in|exit code" "$OUT/snapshot_SI_3txn.log" | tail -4
echo "Done."
