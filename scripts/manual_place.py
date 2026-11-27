#!/usr/bin/env python3
"""MANUAL_GLOBAL_PLACEMENTS for the thermometer pairs and the heater groups (LibreLane step
Odb.ManualGlobalPlacement: the given cells are moved after global placement, then detailed placement legalises them
to the nearest free sites).
 - Thermometer block: the cells of ring 0 (inverter), ring 2 (NAND4) and ring 6 (NOR4) interleaved in proportion
   (v5) on a grid of 10 cells per row, so each pair shares rows and rail segments and the centroids coincide.
 - Quiet heater group 0 right above the block (near), group 1 in the middle of the tile (mid), group 2 in the far
   corner (far); noisy group 0 right of the block (near), group 1 at the far right of the bottom edge.
   python3 manual_place.py <phase> [noqh] > extra.json      (noqh: fallback build without quiet heaters)"""
import json, sys

phase = int(sys.argv[1]) if len(sys.argv) > 1 else 4
NR = 16 if phase >= 2 else 4
NQH = 0 if "noqh" in sys.argv[2:] else (12 if phase >= 2 else 2)
NNH = 8 if phase >= 2 else 2
LENS = {0: 28, 2: 10, 6: 4}   # stages after the head (sp_core RLENS)
DEPTH = {0: 0, 2: 3, 6: 4}    # cell TYPE 0 / 3 / 4: position in the else-if chain of sp_ring = nested genblk1 levels
X0, Y0, PX, PY, PER_ROW = 14.0, 8.0, 3.2, 2.72, 10   # thermometer block origin and grid (um)


def ring_cells(r):
    p = f"u_core.u_rings.g_r[{r}].g_on.u_ring.g_conv"
    return [f"{p}.pk_hd"] + [f"{p}.g_st[{i}]." + "genblk1." * DEPTH[r] + "t.pk_c" for i in range(LENS[r])]


rings = [ring_cells(r) for r in (0, 2, 6) if r < NR]
# v5: proportional interleave (each ring's cells spread evenly over the whole block, by their fractional position
# in the ring), so the rings' centroids coincide; v3/v4 took them one by one, which left the last rows to ring 0 alone
seq = [name for _, name in sorted(((k + 0.5) / len(lst), name) for lst in rings for k, name in enumerate(lst))]
pl = {}
for k, name in enumerate(seq):
    pl[name] = {"location": [round(X0 + PX * (k % PER_ROW), 2), round(Y0 + PY * (k // PER_ROW), 2)],
                "orientation": "N"}
top_y = Y0 + PY * ((len(seq) - 1) // PER_ROW + 1)


def group(cells, x, y, per_row=4, px=8.0):
    for k, name in enumerate(cells):
        pl[name] = {"location": [round(x + px * (k % per_row), 2), round(y + PY * (k // per_row), 2)],
                    "orientation": "N"}


qsite = {0: (X0, top_y + 2 * PY), 1: (70.0, 50.0), 2: (118.0, 92.0)}
for g in range(3):
    cells = []
    for u in range(4 * g, min(4 * g + 4, NQH)):
        cells += [f"u_core.g_qh.u_qheat.g_u[{u}].u_qh.pk_hp", f"u_core.g_qh.u_qheat.g_u[{u}].u_qh.pk_hn"]
    if cells:
        group(cells, *qsite[g], per_row=4, px=8.0)
nsite = {0: (X0 + PX * PER_ROW + 4.0, Y0), 1: (125.0, 8.0)}
for g in range(2):
    cells = []
    for u in range(4 * g, min(4 * g + 4, NNH)):
        cells += [f"u_core.g_nh.u_nheat.g_u[{u}].u_nh.pk_{c}" for c in ("ne", "n1", "n2")]
    if cells:
        group(cells, *nsite[g], per_row=3, px=6.0)
json.dump({"MANUAL_GLOBAL_PLACEMENTS": pl}, sys.stdout, indent=1)
