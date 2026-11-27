#!/usr/bin/env python3
"""Expected ring frequencies of the version-4 ring set from the circuit-simulation stage delays
(spice/results/ring_N.json: d_ps per stage and dnand_ps of the head, typical corner, 25 C, 1.8 V, no layout).
f = 1 / (2 (N d + d_head)).  Fast corner = 1.45 x typical (ARCHITECTURE.md section 13: 0.65 to 1.45 x across
corners).  Checks: typical below 600 MHz; the smallest divided output (counter bit 4, / 32) below the 33 MHz pad
limit at the fast corner.
   python3 ring_freq.py [spice/results/ring_N.json]"""
import json, os, sys

p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "spice", "results", "ring_N.json")
d = json.load(open(p))
FAST, DIV_MIN, PIN = 1.45, 32, 33.0
# (name, stage type in ring_N.json, stages after the head, note)
RINGS = [("ring 0 ref A", "inv_1", 28, ""), ("ring 1 ref B", "inv_1", 28, ""), ("ring 2 nand4", "nand4_1", 10, ""),
         ("ring 3 self-timed", None, 8, "not in the table"), ("ring 4 nand2", "nand2_1", 20, ""),
         ("ring 5 nor2", "nor2_1", 14, ""), ("ring 6 nor4", "nor4_1", 4, ""), ("ring 7 dlygate4sd3", "dlygate4sd3_1", 3, ""),
         ("ring 8 clkdlybuf4s50", "clkdlybuf4s50_1", 3, ""), ("ring 9 einvp", "einvp_1", 16, ""),
         ("ring 10 xor2", "xor2_1", 8, ""), ("ring 11 inv_1 + 20 fF (inv_8 load)", "inv_1_w20f", 10, "inv_8 input ~ 20 fF"),
         ("ring 12 starved nand4", "nand4_1_drvA", 10, ""), ("ring 13 starved nor4", "nor4_1_drvA", 4, ""),
         ("ring 14 inv_1", "inv_1", 28, ""), ("ring 15 inv_1 spare", "inv_1", 20, ""),
         ("ageing rings 0-3", "inv_1", 18, ""), ("long-wire victim", "inv_1", 24, "plus wire load: slower"),
         ("coupled ring X / Y", "inv_1", 24, "plus coupling load: slower")]
print(f"{'ring':38s} {'f typ MHz':>9s} {'f fast MHz':>10s} {'fast / 32 MHz':>13s}  check")
worst = 0
for name, typ, n, note in RINGS:
    if typ is None:
        print(f"{name:38s} {'-':>9s} {'-':>10s} {'-':>13s}  ({note})")
        continue
    f = 1e6 / (2 * (n * d[typ]["d_ps"] + d[typ]["dnand_ps"]))
    ok = f < 600 and f * FAST / DIV_MIN < PIN
    worst = max(worst, f)
    print(f"{name:38s} {f:9.0f} {f * FAST:10.0f} {f * FAST / DIV_MIN:13.1f}  {'ok' if ok else 'EXCEEDS'} {note}")
x = (4 * d["xor2_1"]["d_ps"] + 6 * d["inv_1"]["d_ps"] + d["inv_1"]["dnand_ps"])
print(f"{'Galois ring (4 xnor + 6 inv, as a ring)':38s} {1e6 / (2 * x):9.0f}  (estimate: its period is irregular)")
print("chaotic network: no fixed frequency (autonomous Boolean network); its edges can be far faster than any ring")
print(f"fastest ring {worst:.0f} MHz typical: / 32 at the fast corner = {worst * FAST / DIV_MIN:.1f} MHz (pad limit {PIN})")
