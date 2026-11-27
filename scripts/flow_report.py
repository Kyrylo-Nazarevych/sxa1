#!/usr/bin/env python3
"""Digest of a LibreLane run: utilisation, area, routing, DRC, LVS, antenna, setup/hold per corner.
   python3 flow_report.py <run dir (runs/wokwi)>"""
import json, os, re, sys

run = sys.argv[1]
m = json.load(open(os.path.join(run, "final", "metrics.json")))
KEYS = [
    "design__die__area", "design__core__area", "design__instance__area", "design__instance__area__stdcell",
    "design__instance__utilization", "design__instance__count", "design__instance__count__stdcell",
    "design__instance__area__class:timing_repair_buffer", "design__instance__count__class:timing_repair_buffer",
    "design__instance__count__class:clock_buffer", "design__instance__count__class:antenna_cell",
    "design__instance__count__class:tie_cell", "design__instance__count__class:inverter",
    "route__wirelength", "route__drc_errors", "route__antenna_violation__count",
    "magic__drc_error__count", "klayout__drc_error__count", "design__lvs_error__count",
    "design__lvs_unmatched_device__count", "design__lvs_unmatched_net__count", "design__lvs_unmatched_pin__count",
    "antenna__violating__nets", "antenna__violating__pins",
    "design__max_slew_violation__count", "design__max_cap_violation__count", "design__max_fanout_violation__count",
    "timing__setup_vio__count", "timing__hold_vio__count", "power__total",
]
for k in KEYS:
    if k in m:
        print(f"{k} = {m[k]}")
print("-- per corner (setup ws / hold ws / setup vio / hold vio)")
corners = sorted({k.split("corner:")[1] for k in m if "corner:" in k and k.startswith("timing__setup__ws")})
for c in corners:
    vals = [m.get(f"timing__setup__ws__corner:{c}"), m.get(f"timing__hold__ws__corner:{c}"),
            m.get(f"timing__setup_vio__count__corner:{c}"), m.get(f"timing__hold_vio__count__corner:{c}")]
    print(f"{c:24s} setup {vals[0]}  hold {vals[1]}  setup_vio {vals[2]}  hold_vio {vals[3]}")
