#!/usr/bin/env python3
"""Table of a fault-injection run (scripts/mutate.py output) as in results/mutation_v6.txt: per fault the RTL run, the
cell-model run and the structural signature, and whether at least one caught it.  The per-run detail lines (first
failing checks) are not copied for the v7 target faults (T*): the target's checks print counts only, but other tests
could print a byte that a fault made depend on R.
   python3 scripts/mutation_table.py <mutate output> [header lines file]  -> markdown table on stdout"""
import re, sys

rows, desc = {}, {}
for line in open(sys.argv[1]):
    m = re.match(r"^(\w+)\s+(rtl|cells|netcheck)\s*\|\s*(.*?)\s*\|\s*(.*)$", line.rstrip("\n"))
    if not m:
        continue
    mid, mode, d, head = m.groups()
    desc[mid] = d
    if mode == "netcheck":
        head = "caught" if head.startswith("caught") else "missed"
    elif head.startswith("caught by "):
        head = head[len("caught by "):]
    elif head == "MISSED":
        head = "missed"
    elif "HANG" in head or "crashed" in head:
        head = "hang (caught)"
    rows.setdefault(mid, {})[mode] = head
out = []
if len(sys.argv) > 2:
    out += [l.rstrip("\n") for l in open(sys.argv[2])]
out += ["", "| Fault | Description | RTL (behavioural cells) | Cell models (as gate level) | Structural signature | Caught |",
        "|---|---|---|---|---|---|"]
n_caught = n_all = 0
for mid in rows:
    r = rows[mid]
    if mid in ("M00", "T13"):      # controls without a fault: must pass everything
        cells = lambda k: "passes (as it must)" if r.get(k) == "missed" else f"FAILS: {r.get(k)}"
        out.append(f"| {mid} | {desc[mid]} | {cells('rtl')} | {cells('cells')} | "
                   f"{'passes' if r.get('netcheck') == 'missed' else 'FINDINGS'} | control |")
        continue
    caught = any(r.get(k, "missed") not in ("missed",) and not r.get(k, "").startswith("ERROR") for k in ("rtl", "cells", "netcheck"))
    n_all += 1
    n_caught += caught
    out.append(f"| {mid} | {desc[mid]} | {r.get('rtl', '-')} | {r.get('cells', '-')} | {r.get('netcheck', '-')} | "
               f"{'yes' if caught else '**no**'} |")
out.append("")
out.append(f"Caught by at least one of the three: {n_caught} of {n_all} faults.")
print("\n".join(out))
