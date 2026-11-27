# tile-sense timing constraints: the flow's own (LibreLane base.sdc) plus two exceptions.
# 1. Tri-state enable arcs TE -> Z of einvp_1 are disabled (as on BPX-1): the leaky-node writers are enabled by a
#    register for many cycles and the node is read only after the write; the ring and coupling einvp_1 have TE tied.
# 2. The delay-line sampler's capture flops (u_cap) sample a deliberately unknown edge position: false paths.
# The oscillator-clocked counters A and B have no clock definition (their clocks are ring outputs): unconstrained.
source $::env(FALLBACK_SDC)
set_disable_timing [get_lib_cells */sky130_fd_sc_hd__einvp_1] -from TE -to Z
set caps [get_pins -quiet *u_cap/D]
if {[llength $caps] > 0} {
  set_false_path -to $caps
}
