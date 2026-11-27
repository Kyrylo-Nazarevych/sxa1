#!/bin/bash
# Writes the v4 result files into results/ of the Windows project folder from a finished run.
#   bash scripts/collect_v4.sh <run-name> <results file tag, e.g. v4 or v4_fallback>
NAME=${1:-v4}
TAG=${2:-v4}
H=~/tile-sense-harden/$NAME
R="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip/results"
W=~/tile-sense-work
{
  echo "# Layout run $NAME (LibreLane $(grep -o '"librelane_version": "[^"]*"' $H/runs/wokwi/resolved.json | cut -d'"' -f4) via tt-support-tools), $(date)"
  grep -E '"(VERILOG_DEFINES|PL_TARGET_DENSITY_PCT|ERROR_ON_SYNTH_CHECKS|PL_RESIZER_HOLD_SLACK_MARGIN|GRT_RESIZER_HOLD_SLACK_MARGIN|DESIGN_REPAIR_MAX_SLEW_PCT|GRT_DESIGN_REPAIR_MAX_SLEW_PCT|RUN_POST_GRT_DESIGN_REPAIR|RUN_POST_GRT_RESIZER_TIMING)"' $H/src/config.json
  grep "harden rc" $H/../$NAME.out 2>/dev/null
  echo; echo "## Flow digest (scripts/flow_report.py)"; cat $H/flow_report.txt
  echo; echo "## Max-slew digest (scripts/slew_nets.py)"; cat $H/slew_report.txt
  echo; echo "## Structural netlist check (scripts/netcheck.py)"; cat $H/netcheck.txt
  echo; echo "## Placement (scripts/placement.py)"; cat $H/placement.txt
  echo; echo "## cocotb gate-level test, as the CI gl_test runs it (powered netlist)"; cat $H/cocotb_gl.txt
  if [ -f $H/precheck.log ]; then echo; echo "## Tiny Tapeout precheck"; grep -E "INFO|ERROR|FAIL|passed|failed" $H/precheck.log | tail -30; fi
} > "$R/layout_${TAG}.txt"
echo "wrote $R/layout_${TAG}.txt"
