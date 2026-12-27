#!/bin/sh
# Reproduce the isolation checks of the base paper:
#   W. Schultz and M. Demirbas, "Design and Modular Verification of Distributed
#   Transactions in MongoDB", PVLDB 18(12), 2025. Artifact:
#   https://github.com/mongodb-labs/vldb25-dist-txns
#
# Runs the paper's three published TLA+ model checks with the TLC model checker
# inside a Java Docker container (no Java install needed). Results go to
# results/base_paper/. Run from the repository folder:   sh run_base_paper.sh

set -e
OUT="$(pwd)/results/base_paper"
mkdir -p "$OUT"

# 1. Download the artifact once (about 30 MB).
if [ ! -d vldb25-dist-txns-main ]; then
  echo "Downloading the base-paper artifact..."
  curl -L -o vldb25.zip https://github.com/mongodb-labs/vldb25-dist-txns/archive/refs/heads/main.zip
  unzip -q vldb25.zip
fi
cd vldb25-dist-txns-main

# 2. Run each model check. -workers auto uses all CPUs Docker gives it.
run() {
  name="$1"; cfg="$2"
  echo ""
  echo "=== $name  (started $(date '+%H:%M:%S')) ==="
  docker run --rm -v "$(pwd)":/w -w /w eclipse-temurin:21-jre \
    java -XX:MaxRAMPercentage=75 -cp lib/tla2tools-v1.8.jar tlc2.TLC \
    -workers auto -deadlock -config "models/$cfg" MCMultiShardTxn \
    > "$OUT/$name.log" 2>&1 || true
  # Print only the lines that matter.
  grep -E "No error has been found|is violated|states generated|distinct states found|Finished in" "$OUT/$name.log" || tail -5 "$OUT/$name.log"
}

run snapshot_SI          MCMultiShardTxn_snapshot.cfg
run local_RC_prepare     MCMultiShardTxn_local_with_prepare_block.cfg
run local_RC_noprepare   MCMultiShardTxn_local_no_prepare_block.cfg

echo ""
echo "Done. Logs are in results/base_paper/"
