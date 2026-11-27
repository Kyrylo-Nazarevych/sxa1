#!/bin/bash
# Local Tiny Tapeout 1x1 hardening (LibreLane 3.0.14 through tt-support-tools), then the flow digest, the
# structural netlist check, the placement report and the gate-level simulation.  One build at a time.
#   bash ~/tile-sense-work/scripts/harden.sh <phase> <run-name> [density] [probe 0/1] [extra config json]
# Project folder: ~/tile-sense-harden/<run-name> (own copy of tt-support-tools in tt/).
# The extra config (e.g. MANUAL_GLOBAL_PLACEMENTS from scripts/manual_place.py) is merged into src/config.json.
PH=${1:-1}
NAME=${2:-p1}
DENS=${3:-}
PROBE=${4:-0}      # 1: add SP_PROBE (every Class C structure)
EXTRA=${5:-}
source ~/ttsetup/env.sh
W=~/tile-sense-work
H=~/tile-sense-harden/$NAME
mkdir -p $H/src
cd $H || exit 1
[ -d tt ] || cp -r ~/tile-sense-harden/tt-support-tools tt
cp $W/src/*.v $W/src/config.json $W/src/sense.sdc $W/src/*.cells src/
cp $W/info.yaml .
sed -i "s/\"SP_PHASE=[0-9]\"/\"SP_PHASE=$PH\"/" src/config.json
[ "$PROBE" = 1 ] && sed -i "s/\"SP_PHASE=$PH\"/\"SP_PHASE=$PH\", \"SP_PROBE\"/" src/config.json
[ -n "$DENS" ] && sed -i "s/\"PL_TARGET_DENSITY_PCT\": [0-9]*/\"PL_TARGET_DENSITY_PCT\": $DENS/" src/config.json
if [ -n "$EXTRA" ]; then
  python3 - "$EXTRA" src/config.json <<'PY'
import json, re, sys
extra = json.load(open(sys.argv[1]))
txt = open(sys.argv[2]).read()
# config.json repeats the "//" comment key: keep the text, insert the extra keys before the last brace
add = ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in extra.items())
txt = txt.rstrip().rstrip("}").rstrip() + ",\n\n" + add + "\n}\n"
open(sys.argv[2], "w").write(txt)
PY
fi
grep -E "SP_PHASE|DENSITY|MANUAL" src/config.json | cut -c1-120
[ -d .git ] || { git init -q; git add -A >/dev/null; git -c user.email=x@y -c user.name=tile-sense commit -qm init; }
./tt/tt_tool.py --pdk $PDK --create-user-config > create.log 2>&1 || { echo "create-user-config FAILED"; tail -20 create.log; exit 1; }
START=$(date +%s)
./tt/tt_tool.py --pdk $PDK --harden > harden.log 2>&1
RC=$?
echo "harden rc=$RC in $(( $(date +%s) - START )) s"
grep -E "ERROR|\[ERROR" harden.log | head -10
[ $RC -eq 0 ] || exit $RC
./tt/tt_tool.py --pdk $PDK --print-stats 2>&1 | tail -8
python3 $W/scripts/flow_report.py runs/wokwi | tee flow_report.txt
NET=runs/wokwi/final/pnl/tt_um_sense_playbench.pnl.v
python3 $W/scripts/netcheck.py $W/src $NET runs/wokwi | tee netcheck.txt
python3 $W/scripts/placement.py runs/wokwi | tee placement.txt
SD=""; [ "$PROBE" = 1 ] && SD=-DSP_PROBE
cd $W && SIMDEFS=$SD SIMTAG=_$NAME bash scripts/sim.sh gl $PH $H/runs/wokwi/final/nl/tt_um_sense_playbench.nl.v
cp out/sim_gl_p${PH}_$NAME.log $H/
