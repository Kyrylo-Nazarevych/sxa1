#!/usr/bin/env python3
"""MANUAL_GLOBAL_PLACEMENTS for the thermometer pairs and the heater groups (LibreLane step
Odb.ManualGlobalPlacement: the given cells are moved after global placement, then detailed placement legalises them
to the nearest free sites).

v5 method (why v4 broke; the DEF is the legal placement after the post-placement repair, step
"repairdesignpostgpl", of a run of the same netlist and configuration up to that step): the steered cells reach their targets, but the fixed block at (14, 8) lay where global
placement had put other rings (3, 4, 7 ...); those cells stay, and detailed placement then pushed most of ring 0's
small inv_1 cells out of the block (scripts/place_check.py: ring 0 moved 13 um on average at legalisation and 28 um
after the hold / slew repair; ring 2 6 um).  So v5 starts from where global placement itself puts ring 0 (a compact
cluster; global placement runs before this step and does not depend on the steering): ring 0's cells are kept at
their global-placement positions, and the NAND4 (ring 2) and NOR4 (ring 6) cells are placed next to ring 0 cells
spread evenly along ring 0 (interleaved, same centroid).  The heater groups are placed near (beside the cluster),
mid and far from it; noisy group 0 near, group 1 far.
   python3 manual_place.py <phase> [noqh] [gpl=<DEF>] [spread=<factor, default 1.5>] [orient=keep] [rows=adjacent]
                          [tgt=<DEF>]
   Submitted v5: gpl = global placement (step 24) of run v5a, spread 1.5, NAND4 / NOR4 beside ring 0 in the same
   row, orientation N.  Measured alternatives (orientation kept, adjacent rows, legal positions of step 28 or 30)
   did not bring ring 0 and ring 2 closer than 8.5 um: see the report of the v5 round.
     without gpl=: the v3/v4 fixed block at (14, 8).
   v7, tgt=<DEF> (global placement of a v7 run without target steering): the side-channel target's R flops and leak
   amplifier drivers go beside the delay line's first pre-delay cells (where the launched edge is during the first
   nanoseconds after the rising edge, when R switches: ARCHITECTURE.md section 19), and the amplifier's eight dummy
   loads to the far side of the core, so that each amplifier wire is long (the leak amplifier's load)."""
import json, re, sys

phase = int(sys.argv[1]) if len(sys.argv) > 1 else 4
NR = 16 if phase >= 2 else 4
NQH = 0 if "noqh" in sys.argv[2:] else (12 if phase >= 2 else 2)
NNH = 8 if phase >= 2 else 2
GPL = next((a[4:] for a in sys.argv[2:] if a.startswith("gpl=")), None)
LENS = {0: 28, 2: 10, 6: 4}   # stages after the head (sp_core RLENS)
DEPTH = {0: 0, 2: 3, 6: 4}    # cell TYPE 0 / 3 / 4: position in the else-if chain of sp_ring = nested genblk1 levels
X0, Y0, PX, PY, PER_ROW = 14.0, 8.0, 3.2, 2.72, 10   # v3/v4 fixed thermometer block origin and grid (um)


def ring_cells(r):
    p = f"u_core.u_rings.g_r[{r}].g_on.u_ring.g_conv"
    return [f"{p}.pk_hd"] + [f"{p}.g_st[{i}]." + "genblk1." * DEPTH[r] + "t.pk_c" for i in range(LENS[r])]


pl = {}
loc = lambda x, y, o="N": {"location": [round(x, 2), round(y, 2)], "orientation": o}
if GPL:
    dt = open(GPL).read()
    u = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", dt).group(1))
    comp = re.search(r"COMPONENTS \d+ ;(.*?)END COMPONENTS", dt, re.S).group(1)
    # position and orientation: a cell in an FS row must keep FS, or legalisation has to move it to another row
    # (with orientation N for every cell, v5 trial runs lost ring 0 this way: 13 um average move)
    pos = {m.group(1).replace("\\", ""): (int(m.group(3)) / u, int(m.group(4)) / u, m.group(5)) for m in re.finditer(
        r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)", comp)}
    r0 = ring_cells(0)
    p0 = [pos[n][:2] for n in r0]
    KEEP_O = "orient=keep" in sys.argv[2:]
    o0 = [pos[n][2] if KEEP_O else "N" for n in r0]
    # spread ring 0's cluster by SPREAD about its centroid, so that the 15 interleaved NAND4 / NOR4 cells fit in
    # without legalisation pushing ring 0 out (run v5c, spread 1: ring 0 still moved 13 um on average)
    SPREAD = float(next((a[7:] for a in sys.argv[2:] if a.startswith("spread=")), "1.5"))
    gx = sum(p[0] for p in p0) / len(p0)
    gy = sum(p[1] for p in p0) / len(p0)
    p0 = [(max(3.0, gx + SPREAD * (x - gx)), max(3.0, gy + SPREAD * (y - gy))) for x, y in p0]
    for n, p, o in zip(r0, p0, o0):
        pl[n] = loc(*p, o)
    # the NAND4 / NOR4 cells go into the rows directly above (ring 2) and below (ring 6) a ring 0 cell, not on top of
    # it: there they displace ordinary logic; placed on top of ring 0 (trial runs), legalisation moved the small
    # inv_1 cells of ring 0 away instead (whole cluster 5 rows down)
    flip = {"N": "FS", "FS": "N", "S": "FN", "FN": "S"}
    ADJ = "rows=adjacent" in sys.argv[2:]
    for r, (dx, dy) in ((2, (1.4, 2.72)), (6, (-1.4, -2.72))):
        cells = ring_cells(r)
        for k, n in enumerate(cells):
            j = min(len(r0) - 1, int((k + 0.5) * len(r0) / len(cells)))
            if ADJ:
                pl[n] = loc(p0[j][0], max(2.72, p0[j][1] + dy), flip.get(o0[j], "N") if KEEP_O else "N")
            else:   # beside the ring 0 cell, same row (the submitted v5 setting)
                pl[n] = loc(max(3.0, p0[j][0] + dx), p0[j][1], o0[j])
    cx = sum(p[0] for p in p0) / len(p0)
    cy = sum(p[1] for p in p0) / len(p0)
    ymax = max(p[1] for p in p0)
    # near quiet group above the cluster with room between the units (einvp_8 / einvn_8 are about 10 um wide: at
    # the v4 pitch of 8 um they overlapped and their legalisation pushed ring 0 down by 15-20 um in run v5b)
    qsite = {0: (max(3.0, cx - 16.0), ymax + 8.0), 1: (70.0, 50.0), 2: (118.0, 92.0)}
    nsite = {0: (cx + 12.0, cy - 14.0), 1: (125.0, 8.0)}
else:
    rings = [ring_cells(r) for r in (0, 2, 6) if r < NR]
    seq = [name for _, name in sorted(((k + 0.5) / len(lst), name) for lst in rings for k, name in enumerate(lst))]
    for k, name in enumerate(seq):
        pl[name] = loc(X0 + PX * (k % PER_ROW), Y0 + PY * (k // PER_ROW))
    top_y = Y0 + PY * ((len(seq) - 1) // PER_ROW + 1)
    qsite = {0: (X0, top_y + 2 * PY), 1: (70.0, 50.0), 2: (118.0, 92.0)}
    nsite = {0: (X0 + PX * PER_ROW + 4.0, Y0), 1: (125.0, 8.0)}


def group(cells, x, y, per_row=4, px=8.0, py=PY):
    for k, name in enumerate(cells):
        pl[name] = loc(x + px * (k % per_row), y + py * (k // per_row))


for g in range(3):
    cells = []
    for un in range(4 * g, min(4 * g + 4, NQH)):
        cells += [f"u_core.g_qh.u_qheat.g_u[{un}].u_qh.pk_hp", f"u_core.g_qh.u_qheat.g_u[{un}].u_qh.pk_hn"]
    if cells:
        group(cells, *qsite[g], per_row=4, px=12.0 if GPL else 8.0, py=2 * PY if GPL else PY)
for g in range(2):
    cells = []
    for un in range(4 * g, min(4 * g + 4, NNH)):
        cells += [f"u_core.g_nh.u_nheat.g_u[{un}].u_nh.pk_{c}" for c in ("ne", "n1", "n2")]
    if cells:
        group(cells, *nsite[g], per_row=3, px=6.0)

TGT = next((a[4:] for a in sys.argv[2:] if a.startswith("tgt=")), None)
if TGT:
    # v7 side-channel target beside the delay line's start (self-listening), its dummy loads far away
    dt = open(TGT).read()
    u = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", dt).group(1))
    comp = re.search(r"COMPONENTS \d+ ;(.*?)END COMPONENTS", dt, re.S).group(1)
    tpos = {m.group(1).replace("\\", ""): (int(m.group(3)) / u, int(m.group(4)) / u) for m in re.finditer(
        r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", comp)}
    d0 = [tpos[f"u_core.g_dl.u_dl.g_p[{i}].pk_d"] for i in range(6)]     # first six pre-delay cells
    d1 = [tpos[f"u_core.g_dl.u_dl.g_p[{i}].pk_d"] for i in range(6, 12)]  # the next six
    dx = sum(p[0] for p in d0) / len(d0)
    dy = sum(p[1] for p in d0) / len(d0)
    XMIN, XMAX, YMIN, YMAX = 3.0, 150.0, 2.72, 103.0                    # inside the core (1x1 tile)
    clamp = lambda x, y: (min(XMAX, max(XMIN, x)), min(YMAX, max(YMIN, y)))
    T = "u_core.g_tgt.u_tgt."
    # The delay line starts inside the steered thermometer-pair area (rings 0, 2, 6) in this floorplan; the target
    # goes as close as it can without entering it: from 2 um right of the steered ring cells, in the two rows above
    # and the two below the row of pre-delay cells 6-11 (so two of its rows share that row's supply rails), 2 bits
    # per row (bit i in row i // 2), each R flop (about 9 um wide) with its amplifier driver beside it
    ring_x = [p["location"][0] for n, p in pl.items() if ".u_rings.g_r[" in n]
    xs = max([dx] + [x + 2.0 for x in ring_x])
    ry0 = round((sum(p[1] for p in d1) / len(d1)) / 2.72) * 2.72        # row of pre-delay cells 6-11
    rows = [-2 * 2.72, -2.72, 2.72, 2 * 2.72]
    for i in range(8):
        x0 = xs + 13.0 * (i % 2)
        pl[T + f"g_r[{i}].pk_r"] = loc(*clamp(x0, ry0 + rows[i // 2]))
        pl[T + f"g_r[{i}].pk_ad"] = loc(*clamp(x0 + 9.5, ry0 + rows[i // 2]))
    # dummy loads: on the far side of the core in x (mirror of the target about the core's middle), spread in y
    fx = XMAX - 6.0 if dx < (XMIN + XMAX) / 2 else XMIN + 6.0
    for i in range(8):
        pl[T + f"g_r[{i}].pk_al"] = loc(*clamp(fx, dy - 4 * 2.72 + i * 2.72))
json.dump({"MANUAL_GLOBAL_PLACEMENTS": pl}, sys.stdout, indent=1)
