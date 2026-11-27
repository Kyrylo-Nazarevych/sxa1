#!/bin/bash
# The platform's cocotb test, run locally the way the CI runs it (test.yaml: "make" in test/; gds.yaml gl_test:
# the powered netlist copied to test/gate_level_netlist.v, then "GATES=yes make"), in a clean copy of the repository.
#   bash scripts/cocotb.sh rtl [tag]
#   bash scripts/cocotb.sh gl <powered netlist (runs/wokwi/final/pnl/*.pnl.v)> [tag]
#   FALLBACK=1 ...: as if src/config_fallback.json had been copied over src/config.json
#   CELLS=yes ... rtl: RTL with the PDK's cell models instead of the behavioural stand-ins (local, for mutation runs)
# Every run has a memory cap (MEM_KB, default 3 GB) and a wall-clock limit (WALL s, default 2400): a runaway
# simulation fails instead of freezing the machine.
# Output: out/cocotb_<mode><tag>/ (results.xml, log); prints the per-test summary.
MODE=${1:-rtl}
source ~/ttsetup/env.sh
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$MODE" = gl ]; then NET=$2; TAG=${3:-}; else TAG=${2:-}; fi
W=$ROOT/out/cocotb_${MODE}${TAG}
rm -rf $W; mkdir -p $W
cp -r $ROOT/src $ROOT/test $W/
[ "${FALLBACK:-0}" = 1 ] && cp $W/src/config_fallback.json $W/src/config.json   # the prepared fallback build
cd $W/test
make clean > /dev/null 2>&1
START=$(date +%s)
if [ "$MODE" = gl ]; then
  cp "$NET" gate_level_netlist.v
  ( ulimit -v ${MEM_KB:-3000000}; exec setsid timeout -s KILL ${WALL:-2400} env GATES=yes make ) > ../make.log 2>&1; RC=$?
  [ $RC -eq 124 -o $RC -eq 137 ] && echo "TIMEOUT: wall-clock limit ${WALL:-2400} s reached (counted as a failure)" | tee -a ../make.log
else
  ( ulimit -v ${MEM_KB:-3000000}; exec setsid timeout -s KILL ${WALL:-2400} make ) > ../make.log 2>&1; RC=$?
  [ $RC -eq 124 -o $RC -eq 137 ] && echo "TIMEOUT: wall-clock limit ${WALL:-2400} s reached (counted as a failure)" | tee -a ../make.log
fi
echo "cocotb $MODE: make rc=$RC in $(( $(date +%s) - START )) s"
python3 -m cocotb_tools.check_results results.xml > ../check.log 2>&1; echo "check_results rc=$?"
grep -E "PASS|FAIL|SKIP|TESTS=|SKIPPED at gate level|ERROR" ../make.log | grep -vE "^\s*$" | sed 's/\x1b\[[0-9;]*m//g' | tail -45
