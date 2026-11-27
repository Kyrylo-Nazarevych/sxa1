#!/bin/bash
# Local Tiny Tapeout 1x1 hardening (LibreLane through tt-support-tools) of the repository as it is (src/config.json
# unedited, as the CI builds it), then the flow digest, slew digest, structural netlist check, placement report and
# the platform's cocotb gate-level test on the powered netlist.  One build at a time.
#   bash ~/tile-sense-work/scripts/harden.sh <run-name> [fallback]
#     fallback: src/config_fallback.json is copied over src/config.json first (the prepared fallback build)
# Project folder: ~/tile-sense-harden/<run-name> (own copy of tt-support-tools in tt/).
NAME=${1:-v4}
FB=${2:-}
source ~/ttsetup/env.sh
W=~/tile-sense-work
H=~/tile-sense-harden/$NAME
TOP=tt_um_kyrylo_nazarevych_sense
rm -rf $H/src $H/runs $H/docs $H/test
mkdir -p $H
cd $H || exit 1
[ -d tt ] || cp -r ~/tile-sense-harden/tt-support-tools tt
cp -r $W/src $W/docs $W/test .
cp $W/info.yaml .
[ "$FB" = fallback ] && cp src/config_fallback.json src/config.json
grep -E "SP_PHASE|DENSITY|ERROR_ON" src/config.json | cut -c1-120
[ -d .git ] || { git init -q; git -c user.email=x@y -c user.name=tile-sense commit -q --allow-empty -m init; }
./tt/tt_tool.py --pdk $PDK --create-user-config > create.log 2>&1 || { echo "create-user-config FAILED"; tail -20 create.log; exit 1; }
START=$(date +%s)
./tt/tt_tool.py --pdk $PDK --harden > harden.log 2>&1
RC=$?
echo "harden rc=$RC in $(( $(date +%s) - START )) s"
grep -E "ERROR|\[ERROR" harden.log | head -10
[ $RC -eq 0 ] || exit $RC
./tt/tt_tool.py --pdk $PDK --print-stats 2>&1 | tail -8
python3 $W/scripts/flow_report.py runs/wokwi | tee flow_report.txt
python3 $W/scripts/slew_nets.py runs/wokwi | tee slew_report.txt
python3 $W/scripts/netcheck.py src runs/wokwi/final/pnl/$TOP.pnl.v runs/wokwi | tee netcheck.txt
python3 $W/scripts/placement.py runs/wokwi | tee placement.txt
FBE=0; [ "$FB" = fallback ] && FBE=1
cd $W && FALLBACK=$FBE bash scripts/cocotb.sh gl $H/runs/wokwi/final/pnl/$TOP.pnl.v _$NAME | tee $H/cocotb_gl.txt
