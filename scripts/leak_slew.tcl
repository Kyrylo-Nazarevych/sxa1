# Slew at the leaky-node writer pins (einvp_1 TE and A) of the final netlist with the extracted parasitics, at one
# corner: the write-enable (pk_we) and data (pk_dn) nets are protected, so the flow may not repair them; v6 sizes
# their drivers per group of 8 nodes (src/sp_cells.v sp_leak).  Run through the flow's own OpenROAD
# (scripts/leak_slew.sh).  Environment: LIB (liberty), NL (final netlist), SPEF, SDC.
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design tt_um_kyrylo_nazarevych_sense
read_spef $::env(SPEF)
read_sdc $::env(SDC)
set worst 0.0
set n 0
foreach net [get_nets -hierarchical *u_leak*pk_*] {
  set nn [get_full_name $net]
  if {![regexp {pk_(we|dn)\[} $nn]} { continue }
  set w 0.0
  set np 0
  foreach pin [get_pins -of_objects $net] {
    if {[get_property $pin direction] != "input"} { continue }
    set s [get_property $pin slew_max]
    if {$s > $w} { set w $s }
    incr np
  }
  if {$w > $worst} { set worst $w }
  incr n
  puts [format "%-50s %2d writer pins  worst slew %.3f ns" $nn $np $w]
}
puts [format "%d nets, worst slew %.3f ns (limit 0.75 ns)" $n $worst]
