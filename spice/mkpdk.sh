#!/bin/bash
# packs the ngspice subset of the local SKY130A PDK (read-only) into $1
A=$(readlink -f ~/ttsetup/pdk/sky130A)
cd "$A" && tar czf "$1" libs.tech/ngspice libs.ref/sky130_fd_pr/spice libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice SOURCES
ls -la "$1"
F=libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice
for c in inv_1 einvp_1 einvn_1 lpflow_bleeder_1 ebufn_1 nand2_1 xor2_1; do awk "/^.subckt sky130_fd_sc_hd__$c /,/^.ends/" $F; done
