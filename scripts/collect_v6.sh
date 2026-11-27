#!/bin/bash
# Writes the v6 layout result file into results/ of the Windows project folder from a finished run (as collect_v4.sh,
# plus the steered-placement displacement (place_check.py), the leaky-node driver slews (leak_slew.tcl through the
# flow's own OpenROAD) and the counter-limit probe frequency estimate with this run's wiring (probe_freq.py)).
#   bash scripts/collect_v6.sh <run-name> <results file tag, e.g. v6 or v6_fallback>
NAME=${1:-v6}
TAG=${2:-v6}
H=~/tile-sense-harden/$NAME
R="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip/results"
W=~/tile-sense-work
{
  echo "# Layout run $NAME (LibreLane $(grep -o '"librelane_version": "[^"]*"' $H/runs/wokwi/resolved.json | cut -d'"' -f4) via tt-support-tools), $(date)"
  grep -E '"(VERILOG_DEFINES|PL_TARGET_DENSITY_PCT|ERROR_ON_SYNTH_CHECKS|PL_RESIZER_HOLD_SLACK_MARGIN|GRT_RESIZER_HOLD_SLACK_MARGIN|DESIGN_REPAIR_MAX_SLEW_PCT|GRT_DESIGN_REPAIR_MAX_SLEW_PCT|RUN_POST_GRT_DESIGN_REPAIR|RUN_POST_GRT_RESIZER_TIMING)"' $H/src/config.json
  grep "harden rc" $H/../$NAME.out 2>/dev/null
  echo; echo "## Flow digest (scripts/flow_report.py)"; cat $H/flow_report.txt
  echo; echo "## Max-slew digest (scripts/slew_nets.py)"; cat $H/slew_report.txt
  if [ -f $H/leak_slew.txt ]; then echo; echo "## Leaky-node write-enable and data driver nets: slew at the writer pins (scripts/leak_slew.tcl)"; cat $H/leak_slew.txt; fi
  echo; echo "## Structural netlist check (scripts/netcheck.py)"; cat $H/netcheck.txt
  echo; echo "## Placement (scripts/placement.py)"; cat $H/placement.txt
  echo; echo "## Steered cells: displacement from their targets (scripts/place_check.py, final DEF)"
  python3 $W/scripts/place_check.py $H/runs/wokwi $H/src/config.json
  echo; echo "## Counter-limit probe: expected frequencies with this run's wiring (scripts/probe_freq.py)"
  python3 "/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip/scripts/probe_freq.py" $H/runs/wokwi   # needs spice/results
  echo; echo "## cocotb gate-level test, as the CI gl_test runs it (powered netlist)"; cat $H/cocotb_gl.txt
  if [ -f $H/precheck.log ]; then echo; echo "## Tiny Tapeout precheck"; grep -E "INFO|ERROR|FAIL|passed|failed" $H/precheck.log | tail -30; fi
} > "$R/layout_${TAG}.txt"
echo "wrote $R/layout_${TAG}.txt"
