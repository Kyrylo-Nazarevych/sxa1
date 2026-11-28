#!/bin/bash
# Writes the v7 layout result file into results/ of the Windows project folder from a finished run (as collect_v6.sh:
# flow digest, slews, leaky-node driver slews, structural check with the v7 signature (side-channel target: cells,
# S-box functions, key against the commitment, loads of every target net), placement with the target's distance to
# the delay line and its amplifier wires, steered-cell displacement, probe frequencies with this run's wiring, the
# gate-level cocotb test and the precheck).
#   bash scripts/collect_v7.sh <run-name> <results file tag, e.g. v7 or v7_fallback>
NAME=${1:-v7}
TAG=${2:-v7}
H=~/tile-sense-harden/$NAME
R="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip/results"
W=~/tile-sense-work
{
  echo "# Layout run $NAME (LibreLane $(grep -o '"librelane_version": "[^"]*"' $H/runs/wokwi/resolved.json | cut -d'"' -f4) via tt-support-tools), $(date)"
  grep -E '"(VERILOG_DEFINES|PL_TARGET_DENSITY_PCT|ERROR_ON_SYNTH_CHECKS|DESIGN_REPAIR_MAX_SLEW_PCT|GRT_DESIGN_REPAIR_MAX_SLEW_PCT|RUN_POST_GRT_DESIGN_REPAIR|RUN_POST_GRT_RESIZER_TIMING)"' $H/src/config.json
  echo "ageing rings built (SP_NAGE default of the top): $(grep -oE '`define SP_NAGE [0-9]' $H/src/tt_um_kyrylo_nazarevych_sense.v | awk '{print $3}')"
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
