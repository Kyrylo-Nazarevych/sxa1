#!/usr/bin/env python3
"""Fault-injection run: the reviewer's 24 planted faults (~/review-sense/mut.py), adapted to the v4 source where the
code moved, each applied to a copy of src/ and run through the cocotb test in RTL (behavioural cells) and with the
PDK cell models (CELLS=yes, which behaves as the gate level).  A fault is caught when a test fails or the run hangs.
   python3 scripts/mutate.py [M01 M02 ...]      -> out/mut/<id>/{rtl,cells}.log, summary on stdout
Needs PDK_ROOT (source ~/ttsetup/env.sh).  JOBS (default 3; use 1 for cell-model runs), WALL (s), MEM_KB caps.
M19 (fighting drivers) does not apply to v5: the oddities are not built in."""
import os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "out", "mut")
M = [
    ("M00", "no fault (baseline: must pass)", []),
    ("M01", "osc mux: sources 23/24 (coupled X/Y) swapped (v4 source; in v5 the pair is not built in)", [("sp_core.v", "osc_y, osc_x, osc_lw", "osc_x, osc_y, osc_lw")]),
    ("M01b", "v5 adaptation of M01: sources 25/26 (chaotic, Galois) swapped", [("sp_core.v", "osc_garo, osc_ch,", "osc_ch, osc_garo,")]),
    ("M02", "SEL_A and SEL_B chain fields swapped", [("sp_core.v", "sel_a    = cfg[5:1]", "sel_a    = cfg[10:6]"),
                                                     ("sp_core.v", "sel_b    = cfg[10:6]", "sel_b    = cfg[5:1]")]),
    ("M03", "quiet-heater field off by one (cfg[42:40])", [("sp_core.v", "cfg[41:39]", "cfg[42:40]")]),
    ("M04", "counter bit 15 never toggles", [("sp_core.v", "        else c[i] <= nc[i];", "        else c[i] <= (i == 15) ? c[i] : nc[i];")]),
    ("M05", "ring enable polarity inverted", [("sp_core.v", "cfg[34:19] & RMASK", "~cfg[34:19] & RMASK")]),
    ("M06", "quiet heater enable polarity inverted", [("sp_cells.v", ".TE(pk_en), .Z(pk_h));", ".TE(pk_enb), .Z(pk_h));"),
                                                      ("sp_cells.v", ".TE_B(pk_enb), .Z(pk_h));", ".TE_B(pk_en), .Z(pk_h));")]),
    ("M07", "quiet heater groups rotated", [("sp_core.v", "sp_qheat u_qh (.en(grp[u / 4]));", "sp_qheat u_qh (.en(grp[(u / 4 + 1) % 3]));")]),
    ("M08", "DIV_A top select bit not connected", [("sp_core.v", "cnt_a[4'd4 + {1'b0, div_a}]", "cnt_a[4'd4 + {2'b00, div_a[1:0]}]")]),
    ("M09", "gate synchroniser removed", [("sp_core.v", "else if (s2) c[0] <= nc[0];", "else if (gate) c[0] <= nc[0];")]),
    ("M10", "raw-pin bit select reversed", [("sp_core.v", "assign bit_o  = byte_o[bsel];", "assign bit_o  = byte_o[{bsel[0], bsel[1], bsel[2]}];")]),
    ("M11", "statistics counts 1-to-0 transitions", [("sp_core.v", "(sa_q & ~sa_p)", "(~sa_q & sa_p)")]),
    ("M12", "beat flop not retimed on the raw pin", [("sp_core.v", "(raw_sel[0] ? beat_r : rd_bit)", "(raw_sel[0] ? beat_q : rd_bit)")]),
    ("M13", "chain one flop longer (64)", [("sp_core.v", "sp_chain #(.CL(CL), .ARST(CFG_ARST))", "sp_chain #(.CL(CL + 1), .ARST(CFG_ARST))")]),
    ("M14", "noisy heaters not stopped by BYP", [("sp_core.v", "(.grp(nh_grp & {2{~byp}}))", "(.grp(nh_grp))")]),
    ("M15", "leaky variants 1 and 2 readers swapped", [("sp_cells.v", "if (VAR == 1) begin : g_v", "if (VAR == 77) begin : g_v"),
                                                       ("sp_cells.v", "end else if (VAR == 2) begin : g_v", "end else if (VAR == 1) begin : g_v"),
                                                       ("sp_cells.v", "if (VAR == 77) begin : g_v", "if (VAR == 2) begin : g_v")]),
    ("M16", "reset does not open the chain clock gate", [("sp_core.v", ".gate(shift | rst)", ".gate(shift)")]),
    ("M17", "ring bypass not forced while shifting / in reset", [("sp_core.v", "byp      = cfg[0] | cfg_sh | rst;", "byp      = cfg[0];")]),
    ("M18", "Galois ring tap moved (stage 2 -> 3)", [("sp_cells.v", "TAPS = 10'b00_1011_0100", "TAPS = 10'b00_1011_1000")]),
    ("M19", "fighting driver B data from driver A's bit", [("sp_core.v", ".fb(odd[2])", ".fb(odd[1])")]),
    ("M20", "glitch flag trip parity wrong", [("sp_cells.v", "(((TRIP + 1) % 2) == 1)", "(((TRIP) % 2) == 1)")]),
    ("M21", "latch force value inverted (force inputs swapped)", [("sp_core.v", "sp_latarr u_lat (.rel(rel), .fs(fs), .fr(fr)", "sp_latarr u_lat (.rel(rel), .fs(fr), .fr(fs)")]),
    ("M22", "counter A/B bytes visible while GATE = 1", [("sp_core.v", "wire        ab_vis = ~gate_pin;", "wire        ab_vis = 1'b1;")]),
    ("M23", "AG_MODE bits swapped", [("sp_core.v", "ag_mode[1] ? (tog ^ ag_mode[0]) : ag_mode[0]", "ag_mode[0] ? (tog ^ ag_mode[1]) : ag_mode[1]")]),
    ("M24", "delay-line pre-delay select inverted", [("sp_cells.v", ".S(sel_hi), .X(pk_t[0]));", ".S(~sel_hi), .X(pk_t[0]));"),
                                                     ("sp_cells.v", "assign pk_t[0] = sel_hi ? pk_p[PRE] : pk_p[PRE_LO];", "assign pk_t[0] = sel_hi ? pk_p[PRE_LO] : pk_p[PRE];")]),
]


def prep(mid, edits):
    d = os.path.join(OUT, mid)
    shutil.rmtree(d, ignore_errors=True)
    for sub in ("src", "test"):
        shutil.copytree(os.path.join(ROOT, sub), os.path.join(d, sub), ignore=shutil.ignore_patterns("sim_build", "results.xml", "*.fst"))
    for f, old, new in edits:
        p = os.path.join(d, "src", f)
        t = open(p).read()
        if old not in t:
            raise SystemExit(f"{mid}: pattern not found in {f}: {old}")
        open(p, "w").write(t.replace(old, new))
    return d


def run(mid, d, mode):
    env = dict(os.environ)
    wall = int(os.environ.get("WALL", "1500"))
    if mode == "cells":
        env["CELLS"] = "yes"
        env["SKIP_WRAP"] = "1"    # the 65,500-clock wrap is checked in the RTL run
        lim_default = "3000000"
    log = os.path.join(d, f"{mode}.log")
    tdir = os.path.join(d, "test")
    env["PWD"] = tdir        # the Makefile finds src/ through $(PWD)
    subprocess.run(["make", "clean"], cwd=tdir, capture_output=True)
    try:
        # memory cap per run: a fault that closes a zero-delay loop makes the simulator grow without bound (one such
        # run froze the WSL machine); the cap turns it into a crash, which counts as caught like a hang
        lim = int(os.environ.get("MEM_KB", "3000000"))
        pr = subprocess.Popen(["bash", "-c", f"ulimit -v {lim}; make"], cwd=tdir, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, start_new_session=True)
        out, _ = pr.communicate(timeout=wall)
    except subprocess.TimeoutExpired:
        import signal
        os.killpg(pr.pid, signal.SIGKILL)       # the whole group: the simulator too, not only make
        pr.communicate()
        open(log, "w").write("TIMEOUT\n")
        return mid, mode, "HANG (wall-clock limit): caught", []
    open(log, "w").write(out)
    out = re.sub(r"\x1b\[[0-9;]*m", "", out)
    fails = re.findall(r"\*\* test\.(\w+)\s+FAIL", out)
    first = re.findall(r"FAIL ([^\n]{0,110})", out)
    if "TESTS=" not in out:
        if "results.xml" in out and ("Error" in out or "Killed" in out or "memory" in out.lower()):
            return mid, mode, "simulator crashed (memory cap, runaway loop): caught", [out[-200:]]
        return mid, mode, "ERROR: the test did not run", [out[-300:]]
    return mid, mode, ("caught by " + ", ".join(fails)) if fails else "MISSED", first[:2]


if __name__ == "__main__":
    sel = sys.argv[1:] or [m[0] for m in M]
    desc = {m[0]: m[1] for m in M}
    jobs = [(mid, prep(mid, e)) for mid, _, e in M if mid in sel]
    with ThreadPoolExecutor(max_workers=int(os.environ.get('JOBS', '3'))) as ex:
        res = list(ex.map(lambda a: run(*a), [(mid, d, mode) for mid, d in jobs for mode in os.environ.get("MODES", "rtl cells").split()]))
    for mid, mode, head, first in res:
        print(f"{mid} {mode:5s} | {desc[mid]} | {head}")
        for f in first:
            print("        " + f)
    # structural signature of the elaborated mutated source (scripts/netcheck.py --signature, also run on every
    # layout): catches what logic simulation cannot see
    for mid, d in jobs:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "netcheck.py"), os.path.join(d, "src"),
                            "--signature"], capture_output=True, text=True)
        f = [l.strip() for l in r.stdout.splitlines() if "SIGNATURE " in l and "STRUCTURE" not in l]
        print(f"{mid} netcheck | {desc[mid]} | " + ("caught: " + f[0] if r.returncode else "MISSED"))
