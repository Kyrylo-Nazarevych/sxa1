# cocotb test of tt_um_kyrylo_nazarevych_sense (SXA-1, Standard-cell Sensor eXploration Array), through its pins, in RTL and at gate
# level, as the platform's CI runs it (test/Makefile; GATES=yes for the gate-level run).  It covers what the
# self-checking Verilog testbench test/tb_selfcheck.v covers, plus the reset state (test_reset_state) and, at gate
# level, that every flop is known after the reset (test_flops_known).  Pin and chain map: docs/REGISTERS.md.
#
# RTL: the special cells are behavioural stand-ins (SP_BEHAV in src/sp_cells.v): rings oscillate with a fixed period
# per type, leaky nodes keep their charge and decay after a set time, latches resolve with a set bias.
# Gate level: the PDK's functional cell models with a unit delay per cell.  They cannot hold charge (a floating node
# reads unknown), a released cross-coupled latch has no outcome, fighting drivers read unknown, and a running ring
# toggles every few unit delays (counting it means nothing).  As in the BPX-1 project, those structures are not
# measured at gate level: the rings are counted in bypass (their loop opened, driven by the board clock / 2) and only
# switched on for a few clocks to see their enable, leaky nodes are read while their writers still drive them,
# latches only in their forced states, fighting drivers agree or must read unknown.  Every check that is skipped at
# gate level is named in the log ("SKIPPED at gate level: ...") and the tests that need running structures are
# reported as skipped in results.xml.  CELLS=yes (local only) runs the RTL with the same cell models: it behaves as
# the gate level and is used for the fault-injection runs.
# v6 (ARCHITECTURE.md section 18): counter C and the bit-statistics mode are gone (their tests replaced by
# test_status_gate and the counter tests on A and B), 64 leaky nodes in the new read map (test_leaky_nodes reads each
# with a distinct value), and the GHz counter-limit probe (test_probe_bypass, test_probe_sources,
# test_probe_dividers, probe entries in the enable map and the reset tests).
# v7 (ARCHITECTURE.md section 19): rings 14 and 15 removed (codes 16 and 17 count 0); the side-channel target
# (test_target_sbox, test_target_hold, test_target_amplifier, test_target_no_leak; target and amplifier entries in the
# enable map and the reset tests) and DL_HOLD (test_dl_hold).  The target's key is read from src/sp_secret.vh at run
# time and checked against the published commitment; neither the key nor R nor anything computed from them is ever
# printed or logged (failures report counts only), and R is not in tb.fst (tb.v: u_peek).
import hashlib
import os
import random
import re

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time

GATES = os.environ.get("GATES", "") == "yes"
CELLS = os.environ.get("CELLS", "") == "yes"
STRUCT = GATES or CELLS   # the special cells are the PDK's cell models (no charge, no running rings measured)
CLK_NS = 40           # 25 MHz in the test (the design is timed for 33 ns); the delay-line expectations assume 40 ns

# chain fields (bit index in the 63-bit configuration word)
F_BYP, F_SELA, F_SELB, F_DIVA, F_DIVB, F_RAW, F_RING, F_AGE = 0, 1, 6, 11, 14, 17, 19, 35
F_QH, F_NH, F_LVAL, F_LFLP, F_LFRC, F_LATV, F_DLEN, F_DLHI = 39, 42, 44, 45, 46, 47, 48, 49
F_DLFALL, F_LW, F_AG, F_CH, F_GARO, F_ODD = 50, 51, 52, 54, 55, 56
F_PRB = 56            # v6: probe k (3 + 2k stages) enable = bit 56 + k (the oddities' bits; SP_CHAOS_ODD builds no probe)
F_AMP, F_TGT, F_HOLD = 54, 60, 61   # v7: leak amplifier, side-channel target, DL_HOLD (2 bits); not with SP_CHAOS_ODD
HOLD_MASK = 3 << F_HOLD
# read addresses (v6 map, unchanged in v7)
R_ID, R_VER, R_ST, R_A, R_B, R_DL, R_LEAK, R_LAT, R_ODD = 0, 1, 2, 3, 5, 7, 10, 18, 23
S_PRB = 27            # counter sources 27-30: probes 0-3 (/ 16); 31: none
PHASE = 4             # the submitted design (src/config.json); the self-checking testbench covers phases 1-3
VER_BASE = 0x70       # v7 (v6: 0x60, v5: 0x30)
NLEAK = 16
PRB_PER = [300 + 200 * k for k in range(4)]   # behavioural ring periods of the probes (ps), sp_probes
SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
# v7: ageing rings built = the top module's SP_NAGE default (4: both pairs as in v6; 2: pair 0/1 only)
with open(os.path.join(SRC_DIR, "tt_um_kyrylo_nazarevych_sense.v")) as _f:
    _top = _f.read()
NAGE = int(re.search(r"`define\s+SP_NAGE\s+(\d+)", _top).group(1))
HOLD = int(re.search(r"`define\s+SP_HOLD\s+(\d+)", _top).group(1))   # v7: DL_HOLD built (default 0: area)
NR = 14               # v7: rings 0-13 (14 and 15 removed)
# counter codes of structures that are not built (count 0): rings 14 / 15 (16, 17), ageing rings >= NAGE
GONE_SRC = {16, 17} | {18 + r for r in range(NAGE, 4)}
# side-channel target (v7): the published commitment of its key (docs/REGISTERS.md section 8)
KEY_COMMIT = "eb8805df4707798d214571102c3410598a47f1a1c0e488f8c8cb050f04c52145"
PRESENT = [0xC, 0x5, 0x6, 0xB, 0x9, 0x0, 0xA, 0xD, 0x3, 0xE, 0xF, 0x8, 0x4, 0x7, 0x1, 0x2]


def secret_key():
    """The target's key, read from src/sp_secret.vh at run time.  Never printed, logged or put in a message."""
    with open(os.path.join(SRC_DIR, "sp_secret.vh")) as f:
        m = re.search(r"SP_TGT_KEY\s*=\s*8'h([0-9a-fA-F]{2})", f.read())
    return int(m.group(1), 16)


def key_matches_commitment(k):
    return hashlib.sha256(f"sxa1-key:{k:02x}".encode()).hexdigest() == KEY_COMMIT


def target_r(x, k):
    """Expected R after a rising edge with ui_in = x: {S(x[7:4] ^ k[7:4]), S(x[3:0] ^ k[3:0])} (never printed)."""
    return (PRESENT[(x >> 4) ^ (k >> 4)] << 4) | PRESENT[(x & 15) ^ (k & 15)]


def fld(w, pos, width, v):
    m = (1 << width) - 1
    return (w & ~(m << pos)) | ((v & m) << pos)


def rises16(c0, c1, bitn):
    """Rising edges of counter bit bitn while the counter went from c0 to c1 (forward, modulo 2^16)."""
    n, c = 0, c0
    for _ in range((c1 - c0) & 0xFFFF):
        if not (c >> bitn) & 1 and ((c + 1) >> bitn) & 1:
            n += 1
        c = (c + 1) & 0xFFFF
    return n


class Chk:
    """Collects checks like the Verilog testbench: every failure is logged, the test fails at the end."""

    def __init__(self, dut, what):
        self.dut, self.what, self.n, self.fail = dut, what, 0, []

    def eq(self, name, got, exp):
        self.n += 1
        if got != exp:
            self.fail.append(f"{name}: got {got!r} expected {exp!r}")
            self.dut._log.error(f"FAIL {name}: got {got!r} expected {exp!r}")

    def true(self, name, cond, info=""):
        self.eq(name + (f" ({info})" if info else ""), bool(cond), True)

    def secret(self, name, cond):
        """A check on the side-channel target whose values must not be shown (they would give the key away): only
        the name and pass / fail are logged."""
        self.n += 1
        if not cond:
            self.fail.append(name)
            self.dut._log.error(f"FAIL {name} (values not shown)")

    def skip(self, name, why):
        self.dut._log.warning(f"SKIPPED at gate level: {name} ({why})")

    def done(self):
        self.dut._log.info(f"{self.what}: {self.n - len(self.fail)} of {self.n} checks passed")
        assert not self.fail, f"{len(self.fail)} of {self.n} checks failed, first: {self.fail[0]}"


def v(sig):
    """Integer value of a signal; None if any bit is unknown or floating."""
    x = sig.value
    return int(x) if x.is_resolvable else None


class Host:
    """The host's side of the pins (docs/REGISTERS.md), with the timing of test/tb_selfcheck.v."""

    def __init__(self, dut):
        self.dut = dut
        self.uio = 0
        self.rb = 0

    def set_uio(self, bit, val):
        self.uio = (self.uio & ~(1 << bit)) | ((val & 1) << bit)
        self.dut.uio_in.value = self.uio

    async def edge(self, n=1):
        for _ in range(n):
            await RisingEdge(self.dut.clk)

    async def shift_cfg(self, w, keep_shift=False):
        """Shift w in (cfg[62] first); returns the word shifted out.  CFG_SHIFT changes while clk is high."""
        self.dut.ui_in.value = R_ST
        rb, known = 0, True
        for k in range(62, -1, -1):
            await RisingEdge(self.dut.clk)
            await Timer(5, unit="ns")
            self.uio = (self.uio & ~0x3) | ((w >> k) & 1) | 0x2
            self.dut.uio_in.value = self.uio
            await Timer(10, unit="ns")
            b = str(self.dut.uo_out.value)[-1]    # only bit 0 (chain output) of the status byte
            if b not in "01":
                known = False
            else:
                rb |= int(b) << k
        await RisingEdge(self.dut.clk)       # the last bit is taken on this edge
        await Timer(5, unit="ns")
        if keep_shift:                       # CFG_SHIFT stays 1, clk high, 5 ns after the edge
            return rb if known else None
        self.uio &= ~0x3
        self.dut.uio_in.value = self.uio
        await self.edge(2)
        return rb if known else None

    async def rd(self, a):
        self.dut.ui_in.value = a & 0xFF
        await Timer(15, unit="ns")
        return v(self.dut.uo_out)

    async def rd16(self, a):
        lo = await self.rd(a)
        hi = await self.rd(a + 1)
        return None if lo is None or hi is None else lo | (hi << 8)

    async def rdall(self):
        """Counters A and B (v6: no counter C; the host times the gate itself)."""
        return await self.rd16(R_A), await self.rd16(R_B)

    async def gate_cycles(self, n, settle=8):
        """Gate of n clocks, then settle clocks: each counter stops two edges of its own source after the gate
        falls, so a slow source needs more (a probe in bypass, one edge per 32 clocks: 80)."""
        await RisingEdge(self.dut.clk)
        await Timer(10, unit="ns")
        self.set_uio(2, 1)
        await Timer(n * CLK_NS, unit="ns")   # n clock edges later, at the same phase (no Python work per edge)
        self.set_uio(2, 0)
        await ClockCycles(self.dut.clk, settle)

    async def leak_write(self):
        """Leaky-node write from the pin.  At gate level the cell models hold no charge (a released node is
        unknown), so there the write pin stays high until the bytes have been read."""
        await RisingEdge(self.dut.clk)
        await Timer(5, unit="ns")
        self.set_uio(3, 1)
        await ClockCycles(self.dut.clk, 3)
        if not STRUCT:
            await Timer(5, unit="ns")
            self.set_uio(3, 0)
        await ClockCycles(self.dut.clk, 2)

    async def arm_pulse(self):
        await RisingEdge(self.dut.clk)
        await Timer(5, unit="ns")
        self.set_uio(4, 1)
        await ClockCycles(self.dut.clk, 2)
        await Timer(5, unit="ns")
        self.set_uio(4, 0)
        await ClockCycles(self.dut.clk, 2)


async def start(dut, reset_cycles=70):
    """Clock on, all inputs low, reset held for reset_cycles clocks (at least 63 flush the chain), released."""
    clock = Clock(dut.clk, CLK_NS, unit="ns", impl="gpi")
    clock.start(start_high=False)
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, reset_cycles)
    await Timer(5, unit="ns")
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 3)
    return Host(dut), clock


async def co_present(h):
    """Chaotic network and oddities built in (define SP_CHAOS_ODD; off in v5)?  The threshold-biased inverter reads 1
    at address 23 bit 1 while it is off (as after the reset); an absent block reads 0."""
    b = await h.rd(R_ODD)
    return b is not None and bool(b & 2)


async def md_present(h):
    """Version byte bit 3 = 1: fallback build without the two-driver nets (quiet heaters, fighting drivers,
    ring-pair coupling)."""
    ver = await h.rd(R_VER)
    return ver is not None and not (ver & 0x08)


# ======================================================================================================== tests
@cocotb.test()
async def test_identity(dut):
    """Identity and version bytes, unused addresses, fixed pins, status and counters after the reset."""
    h, _ = await start(dut)
    c = Chk(dut, "identity")
    md = await md_present(h)
    c.eq("ID", await h.rd(R_ID), 0x53)
    c.eq("VERSION (v7: 0x70 + phase)", await h.rd(R_VER), VER_BASE | PHASE | (0 if md else 0x08))
    for k in range(24, 32):
        c.eq(f"unused address {k} reads 0", await h.rd(k), 0)
    c.eq("uio_oe", v(dut.uio_oe), 0xE0)
    uo = v(dut.uio_out)
    c.eq("uio_out unused low", None if uo is None else uo & 0x1F, 0)
    c.eq("status after reset", await h.rd(R_ST), 0)
    a, b = await h.rdall()
    c.eq("counter A 0 after reset", a, 0)
    c.eq("counter B 0 after reset", b, 0)
    dut._log.info(f"identity 0x53, version {VER_BASE | PHASE | (0 if md else 8):#04x} "
                  f"({'full build' if md else 'fallback build without two-driver nets'})")
    c.done()


@cocotb.test()
async def test_chain(dut):
    """Configuration chain: reset state, patterns shifted in and read back."""
    h, _ = await start(dut)
    c = Chk(dut, "chain")
    c.eq("chain after reset (shifted out)", await h.shift_cfg(0), 0)
    pats = [0x5555_5555_5555_5555 & ((1 << 63) - 1), 0x2AAA_AAAA_AAAA_AAAB, 0x0123_4567_89AB_CDEF,
            (1 << 63) - 1, 1, 0]
    prev = 0
    for p in pats:
        rb = await h.shift_cfg(p)
        if p != pats[0]:
            c.eq(f"chain read-back of {prev:#018x}", rb, prev)
        prev = p
    c.done()


@cocotb.test()
async def test_counters(dut):
    """Counters A and B on the board clock / 2, gate from the pin; divided outputs; status bit 1 (the gate as counter
    A sees it) while the gate is open and after it closed."""
    h, _ = await start(dut)
    c = Chk(dut, "counters")
    w = fld(0, F_BYP, 1, 1)
    w = fld(w, F_SELA, 5, 1)
    w = fld(w, F_SELB, 5, 1)
    w = fld(w, F_DIVA, 3, 0)
    w = fld(w, F_DIVB, 3, 1)       # DIV_A pin = bit 4 (/32), DIV_B pin = bit 5 (/64)
    await h.shift_cfg(w)
    a0, b0 = await h.rdall()
    rises = [0, 0]

    async def count_rises(i, sig):
        while True:
            await RisingEdge(sig)
            rises[i] += 1

    mons = [cocotb.start_soon(count_rises(0, dut.div_a)), cocotb.start_soon(count_rises(1, dut.div_b))]
    await RisingEdge(dut.clk)
    await Timer(10, unit="ns")
    h.set_uio(2, 1)
    await ClockCycles(dut.clk, 150)
    c.eq("A byte reads 0 while the gate is open", await h.rd(R_A), 0)
    c.eq("B byte reads 0 while the gate is open", await h.rd(R_B + 1), 0)
    st = await h.rd(R_ST)
    c.eq("status: gate seen", None if st is None else (st >> 1) & 1, 1)
    await ClockCycles(dut.clk, 149)   # the three reads took 45 ns: one clock edge passed during them
    await Timer(10, unit="ns")
    h.set_uio(2, 0)
    await ClockCycles(dut.clk, 8)
    for m in mons:
        m.cancel()
    a1, b1 = await h.rdall()
    c.eq("A = 150 (board clock / 2, gate 300 clocks)", (a1 - a0) & 0xFFFF, 150)
    c.eq("B = 150 (board clock / 2, gate 300 clocks)", (b1 - b0) & 0xFFFF, 150)
    c.eq("DIV_A rises (bit 4)", rises[0], rises16(a0, a1, 4))
    c.eq("DIV_B rises (bit 5)", rises[1], rises16(b0, b1, 5))
    st = await h.rd(R_ST)
    c.eq("status: gate closed", None if st is None else (st >> 1) & 1, 0)
    a0, b0 = await h.rdall()
    await h.gate_cycles(37)
    a1, b1 = await h.rdall()
    c.true("A = 18 or 19 (odd gate of 37 clocks on clk/2)", ((a1 - a0) & 0xFFFF) in (18, 19))
    c.eq("A and B counts equal", (a1 - a0) & 0xFFFF, (b1 - b0) & 0xFFFF)
    dut._log.info(f"gate 300 clocks: A {(a1 - a0) & 0xFFFF} B {(b1 - b0) & 0xFFFF}; DIV rises {rises}")
    c.done()


@cocotb.test(skip=os.environ.get("SKIP_WRAP", "") == "1")     # SKIP_WRAP: local fault-injection runs only
async def test_counter_wrap(dut):
    """A count past 2^16: counters A and B on the board clock / 2 wrap, differences modulo 65,536 (v6: on A and B;
    v5 used counter C)."""
    h, _ = await start(dut)
    c = Chk(dut, "wrap")
    w = fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 1), F_SELB, 5, 1)
    await h.shift_cfg(w)
    await h.gate_cycles(70000)               # A and B to 35,000 first, so that the next gate wraps them
    a0, b0 = await h.rdall()
    await h.gate_cycles(65500)
    a1, b1 = await h.rdall()
    c.true("A wrapped (after < before)", None not in (a0, a1) and a1 < a0, f"A {a0} -> {a1}")
    c.true("B wrapped (after < before)", None not in (b0, b1) and b1 < b0, f"B {b0} -> {b1}")
    c.eq("A = 32750 modulo 65536", None if None in (a0, a1) else (a1 - a0) & 0xFFFF, 32750)
    c.eq("B = 32750 modulo 65536", None if None in (b0, b1) else (b1 - b0) & 0xFFFF, 32750)
    c.done()


@cocotb.test()
async def test_ring_bypass(dut):
    """Every oscillator source in bypass is a path of known count (board clock / 2 through the opened ring)."""
    h, _ = await start(dut)
    c = Chk(dut, "ring bypass")
    co = await co_present(h)
    w = fld(0, F_BYP, 1, 1)
    w = fld(w, F_RING, 16, 0xFFFF)
    w = fld(w, F_AGE, 4, 0xF)
    w = fld(w, F_LW, 1, 1)
    w = fld(w, F_ODD, 7, 0x30) if co else fld(w, F_PRB, 4, 0xF)   # coupled rings X and Y / the four probes
    w = fld(w, F_GARO, 1, 1)
    for n in range(2, 31):
        w = fld(fld(w, F_SELA, 5, n), F_SELB, 5, n)
        await h.shift_cfg(w)
        a0, b0 = await h.rdall()
        await h.gate_cycles(256, settle=80 if n >= S_PRB else 8)
        a1, b1 = await h.rdall()
        # 25: chaos (no bypass); 23, 24: coupled pair (absent in v5 to v7); 27-30: probes (/ 16: 256 / 2 / 16 = 8;
        # absent with SP_CHAOS_ODD); v7: 16, 17 (rings 14, 15) and ageing rings not built count 0
        if n == 25 or (n in (23, 24) and not co) or (n >= S_PRB and co) or n in GONE_SRC:
            nb = 0
        elif n >= S_PRB:
            nb = 8
        else:
            nb = 128
        c.eq(f"A source {n} in bypass", (a1 - a0) & 0xFFFF, nb)
        c.eq(f"B source {n} in bypass", (b1 - b0) & 0xFFFF, nb)
    w = fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 0), F_SELB, 5, 31)
    await h.shift_cfg(w)
    a0, b0 = await h.rdall()
    await h.gate_cycles(100)
    a1, b1 = await h.rdall()
    c.eq("A source 0 counts 0", (a1 - a0) & 0xFFFF, 0)
    c.eq("B source 31 counts 0 (v6: none; v5 statistics mode)", (b1 - b0) & 0xFFFF, 0)
    c.done()


async def leak_read_all(dut):
    """The 64 leaky nodes through the read map (v6: node k of variant v = bit n % 8 of byte 10 + n / 8, n = 16 v + k),
    as a 64-bit word; None if a byte is unknown."""
    word = 0
    for k in range(8):
        dut.ui_in.value = R_LEAK + k
        await Timer(15, unit="ns")
        b = v(dut.uo_out)
        if b is None:
            return None
        word |= b << (8 * k)
    return word


@cocotb.test()
async def test_leaky_nodes(dut):
    """Leaky nodes (v6: 64, 16 per variant): write 1 and 0 from the pin, read every node through the bytes and the
    raw pin; then every node with a distinct value (each node's 6-bit index, one bit per pattern, set on the nodes by
    the testbench) through the new read map, so a swapped, duplicated or missing node shows; in RTL also the two
    post-write modes (FLIP 0 holds, FLIP 1 drifts to a flip after the decay time)."""
    h, _ = await start(dut)
    c = Chk(dut, "leaky nodes")
    w = fld(fld(0, F_BYP, 1, 1), F_LVAL, 1, 1)
    await h.shift_cfg(w)
    await h.leak_write()
    for var in range(4):
        for k in range(NLEAK):
            n = NLEAK * var + k
            dut.ui_in.value = ((n % 8) << 5) | (R_LEAK + n // 8)
            await Timer(15, unit="ns")
            b = v(dut.uo_out)
            c.eq(f"leaky node {var}/{k} = 1 (byte)", None if b is None else (b >> (n % 8)) & 1, 1)
            r = v(dut.uio_out)
            c.eq(f"leaky node {var}/{k} = 1 (raw pin)", None if r is None else r >> 7, 1)
    w = fld(w, F_LVAL, 1, 0)
    await h.shift_cfg(w)
    await h.leak_write()
    for k in range(8):
        c.eq(f"leaky byte {k} (address {R_LEAK + k}) = 0", await h.rd(R_LEAK + k), 0)
    await Timer(5, unit="ns")
    h.set_uio(3, 0)
    # distinct values: pattern j puts bit j of each node's index n on node n (and its complement), so the six
    # patterns together give every node its own 6-bit code; the code read at each position must be that position
    await ClockCycles(dut.clk, 2)
    codes = [0] * 64
    for j in range(6):
        for inv in (0, 1):
            pat = sum((((n >> j) & 1) ^ inv) << n for n in range(64))
            dut.leak_pat.value = pat
            dut.leak_frc.value = 1
            await Timer(20, unit="ns")
            got = await leak_read_all(dut)
            c.eq(f"leaky read map, pattern {j}{' inverted' if inv else ''}", None if got is None else hex(got), hex(pat))
            if got is not None and not inv:
                for n in range(64):
                    codes[n] |= ((got >> n) & 1) << j
            if j == 0 and not inv:   # the raw pin too, for every node
                bad = []
                for n in range(64):
                    dut.ui_in.value = ((n % 8) << 5) | (R_LEAK + n // 8)
                    await Timer(15, unit="ns")
                    r = v(dut.uio_out)
                    if r is None or (r >> 7) != (n & 1):
                        bad.append(n)
                c.eq("leaky read map through the raw pin (pattern 0): nodes wrong", bad, [])
            dut.leak_frc.value = 0
            await Timer(20, unit="ns")
    c.eq("leaky read map: node at position n carries code n (all 64 distinct)", codes, list(range(64)))
    if STRUCT:
        c.skip("leaky nodes hold their value after the write", "the cell models hold no charge")
        c.skip("FLIP 0: node holds 1 / FLIP 1: node flips after the decay time", "no leakage in the cell models")
        c.done()
        return
    dut.knob_decay_ns.value = 2000                  # behavioural decay: 2 us (variant v: + 100 ns * v)
    w = fld(fld(w, F_LVAL, 1, 1), F_LFLP, 1, 0)
    await h.shift_cfg(w)
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")
    h.set_uio(3, 1)
    await ClockCycles(dut.clk, 3)
    await Timer(5, unit="ns")
    h.set_uio(3, 0)
    await ClockCycles(dut.clk, 100)
    b = await h.rd(R_LEAK)
    c.eq("FLIP 0: node holds 1 after 4 us", b & 1, 1)
    w = fld(fld(w, F_LVAL, 1, 0), F_LFLP, 1, 1)
    await h.shift_cfg(w)
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")
    h.set_uio(3, 1)
    await ClockCycles(dut.clk, 3)
    await Timer(5, unit="ns")
    h.set_uio(3, 0)
    dut.ui_in.value = R_LEAK
    await Timer(1, unit="ns")
    c.eq("FLIP 1: writers' data still at the value just after the write", int(dut.user_project.u_core.u_leak.dat.value), 0)
    await Timer(14, unit="ns")
    c.eq("FLIP 1: node 0 right after the write", v(dut.uo_out) & 1, 0)
    n, ndat = 0, None
    while (v(dut.uio_out) >> 7) == 0 and n < 200:
        await RisingEdge(dut.clk)
        n += 1
        await Timer(1, unit="ns")
        if ndat is None and int(dut.user_project.u_core.u_leak.dat.value) == 1:
            ndat = n
    c.true("FLIP 1: data flips 2 clocks after the write ends (synchronised write-enable)", ndat == 2, f"clock {ndat}")
    c.true("FLIP 1: node flips 2 clocks + 2.0 us after the write (52 +- 1 cycles)", 51 <= n <= 53, f"{n} cycles")
    dut._log.info(f"leaky flip seen on the raw pin after {n} cycles")
    await ClockCycles(dut.clk, 10)
    c.eq("FLIP 1: variant 0 nodes 1", (await h.rd(R_LEAK)) & 3, 3)
    c.done()


@cocotb.test()
async def test_latches(dut):
    """Latch arrays from the arm pin: forced 0 and 1, untouched by chain shifts; in RTL also release and resolve."""
    h, _ = await start(dut)
    c = Chk(dut, "latches")
    w = fld(fld(fld(0, F_BYP, 1, 1), F_LFRC, 1, 1), F_LATV, 1, 0)
    await h.shift_cfg(w)
    await h.arm_pulse()
    for k in range(5):
        c.eq(f"latch byte {k} forced 0", await h.rd(R_LAT + k), 0)
    w = fld(w, F_LATV, 1, 1)
    await h.shift_cfg(w)
    for k in range(5):
        c.eq(f"latch byte {k} untouched by a chain shift", await h.rd(R_LAT + k), 0)
    await h.arm_pulse()
    for k in range(5):
        c.eq(f"latch byte {k} forced 1", await h.rd(R_LAT + k), 0xFF)
    w = fld(fld(w, F_LFRC, 1, 0), F_LATV, 1, 0)
    await h.shift_cfg(w)
    c.eq("latches hold 1 after the force and a shift", await h.rd(R_LAT + 2), 0xFF)
    if STRUCT:
        c.skip("latch release from the armed state and resolution", "a released cross-coupled pair has no "
               "defined outcome in the cell models (it stays unknown)")
        c.done()
        return
    dut.knob_bias_st.value = 1000
    dut.knob_bias_os.value = 0
    await h.arm_pulse()                     # LAT_FRC = 0: arm (both outputs 1), release on the falling edge
    c.eq("static latches released, bias 1", await h.rd(R_LAT), 0xFF)
    c.eq("static latches 24-31 released, bias 1", await h.rd(R_LAT + 3), 0xFF)
    c.eq("oscillating latches released, bias 0", await h.rd(R_LAT + 4), 0x00)
    dut.knob_bias_st.value = 0
    dut.knob_bias_os.value = 1000
    await h.arm_pulse()
    c.eq("static latches released, bias 0", await h.rd(R_LAT + 1), 0x00)
    r8 = await h.rd(R_LAT + 4)
    c.eq("oscillating latches released, bias 1", r8, 0xFF)
    dut.ui_in.value = (5 << 5) | (R_LAT + 4)
    await Timer(15, unit="ns")
    c.eq("raw pin = oscillating latch 5", v(dut.uio_out) >> 7, (r8 >> 5) & 1)
    c.done()


@cocotb.test()
async def test_oddities(dut):
    """Fighting drivers that agree give a known answer; the threshold-biased inverter reads 1 when off."""
    h, _ = await start(dut)
    c = Chk(dut, "oddities")
    if not await co_present(h):
        c.eq("oddities absent (v5 build): address 23 reads 0", await h.rd(R_ODD), 0)
        dut._log.warning("oddities not built in (SP_CHAOS_ODD off): only the absent byte is checked")
        c.done()
        return
    if not await md_present(h):
        dut._log.warning("fallback build: no fighting drivers, nothing to check")
        c.done()
        return
    w = fld(fld(0, F_BYP, 1, 1), F_ODD, 7, 0b0000111)
    await h.shift_cfg(w)
    b = await h.rd(R_ODD)
    c.eq("fighting drivers agree on 1", None if b is None else b & 1, 1)
    w = fld(w, F_ODD, 7, 0b0000001)
    await h.shift_cfg(w)
    b = await h.rd(R_ODD)
    c.eq("fighting drivers agree on 0", None if b is None else b & 1, 0)
    c.eq("threshold inverter off reads 1", None if b is None else (b >> 1) & 1, 1)
    # disagreeing drivers (A = 1, B = 0, and A = 0, B = 1): the net sits between the rails, the models read unknown;
    # a wiring fault that feeds both drivers the same data would read a clean level here
    for fa, fb in ((1, 0), (0, 1)):
        w = fld(w, F_ODD, 7, 0b0000001 | (fa << 1) | (fb << 2))
        await h.shift_cfg(w)
        dut.ui_in.value = R_ODD
        await Timer(15, unit="ns")
        bit0 = str(dut.uo_out.value)[-1]
        c.true(f"fighting drivers A = {fa}, B = {fb} read unknown (they fight)", bit0 in "xXzZ", f"read {bit0}")
    if STRUCT:
        c.skip("threshold inverter on (its level)", "a one-gate loop sits between the rails: unknown")
    c.done()


@cocotb.test()
async def test_delay_line(dut):
    """Delay-line sampler: raw taps, pre-delay select, capture edge, glitch flag, stream mode (RTL); the stream
    property only at gate level (the cell models' unit delays are not the cells' delays)."""
    h, _ = await start(dut)
    c = Chk(dut, "delay line")
    if STRUCT:
        w = fld(fld(fld(0, F_BYP, 1, 1), F_DLEN, 1, 1), F_DLHI, 1, 0)
        await h.shift_cfg(w)
        await ClockCycles(dut.clk, 4)
        await RisingEdge(dut.clk)
        await Timer(15, unit="ns")
        dut.ui_in.value = R_DL
        await Timer(10, unit="ns")
        r8 = v(dut.uo_out)
        await RisingEdge(dut.clk)
        await Timer(25, unit="ns")
        c.eq("stream: next sample is the inverse", v(dut.uo_out), None if r8 is None else r8 ^ 0xFF)
        await RisingEdge(dut.clk)
        await Timer(25, unit="ns")
        c.eq("stream: the sample after that", v(dut.uo_out), r8)
        c.skip("tap positions, pre-delay select, falling-edge capture, glitch flag",
               "they depend on the real cell delays")
        c.done()
        return
    # behavioural line: pre-delay 1.8 ns per cell, 0.5 ns per tap, 40 ns clock.
    #   tap 18 pre-delay (32.4 ns): taps 0..14 reached; tap 12: all 24 reached; falling edge + tap 12: none
    w = fld(fld(fld(fld(0, F_BYP, 1, 1), F_DLEN, 1, 1), F_DLHI, 1, 1), F_RAW, 2, 2)
    await h.shift_cfg(w)
    await ClockCycles(dut.clk, 4)
    for k in range(3):
        await RisingEdge(dut.clk)
        await Timer(5, unit="ns")
        dut.ui_in.value = R_ST
        await Timer(10, unit="ns")
        cqv = (v(dut.uo_out) >> 4) & 1
        await ClockCycles(dut.clk, 2)
        await Timer(5, unit="ns")
        dut.ui_in.value = R_DL + k
        await Timer(10, unit="ns")
        r8 = v(dut.uo_out)
        exp = 0
        for i in range(8):
            t = 8 * k + i
            bit = (cqv ^ ((t + 1) & 1)) if t <= 14 else (1 - cqv) ^ ((t + 1) & 1)
            exp |= bit << i
        c.eq(f"raw taps byte {k}, pre-delay 18", r8, exp)
        await RisingEdge(dut.clk)
        await Timer(15, unit="ns")
        c.eq(f"stream byte {k}: next clock's sample is the inverse", v(dut.uo_out), exp ^ 0xFF)
    st = await h.rd(R_ST)
    c.eq("no glitch (tap 12 reached)", (st >> 2) & 1, 0)
    c.eq("raw pin = glitch flag 0", v(dut.uio_out) >> 7, 0)
    w = fld(w, F_DLHI, 1, 0)
    await h.shift_cfg(w)
    await ClockCycles(dut.clk, 3)
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")
    dut.ui_in.value = R_ST
    await Timer(10, unit="ns")
    cqv = (v(dut.uo_out) >> 4) & 1
    await ClockCycles(dut.clk, 2)
    await Timer(5, unit="ns")
    dut.ui_in.value = R_DL + 2
    await Timer(10, unit="ns")
    c.eq("raw taps 16-23, pre-delay 12: all reached", v(dut.uo_out), 0xAA if cqv else 0x55)
    w = fld(w, F_DLFALL, 1, 1)
    await h.shift_cfg(w)
    await ClockCycles(dut.clk, 3)
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")
    dut.ui_in.value = R_ST
    await Timer(10, unit="ns")
    cqv = (v(dut.uo_out) >> 4) & 1
    await ClockCycles(dut.clk, 2)
    await Timer(5, unit="ns")
    dut.ui_in.value = R_DL
    await Timer(10, unit="ns")
    c.eq("raw taps 0-7, falling edge: none reached", v(dut.uo_out), 0x55 if cqv else 0xAA)
    st = await h.rd(R_ST)
    c.eq("glitch flag set (tap 12 missed)", (st >> 2) & 1, 1)
    c.eq("raw pin = glitch flag 1", v(dut.uio_out) >> 7, 1)
    w = fld(w, F_DLEN, 1, 0)
    await h.shift_cfg(w)
    st = await h.rd(R_ST)
    c.eq("glitch flag cleared with the launch off", (st >> 2) & 1, 0)
    c.done()


@cocotb.test(skip=STRUCT)
async def test_stopped_clock(dut):
    """RTL only (needs running rings): two rings counted with the board clock stopped (quiet mode)."""
    h, clock = await start(dut)
    c = Chk(dut, "stopped clock")
    w = fld(fld(fld(0, F_RING, 16, 0x0003), F_SELA, 5, 2), F_SELB, 5, 3)
    await h.shift_cfg(w)
    a0, b0 = await h.rdall()
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    clock.stop()
    dut.clk.value = 0                      # board clock stopped, low
    oa0, ob0 = int(dut.osc_a_n.value), int(dut.osc_b_n.value)
    await Timer(113, unit="ns")
    h.set_uio(2, 1)
    await Timer(1500, unit="ns")
    dut.ui_in.value = R_ST
    await Timer(15, unit="ns")
    st = v(dut.uo_out)
    c.eq("clock stopped, gate open: status bit 1 = 1 (counter A's synchroniser runs on its ring)",
         None if st is None else (st >> 1) & 1, 1)
    await Timer(1485, unit="ns")
    h.set_uio(2, 0)
    await Timer(200, unit="ns")
    st = v(dut.uo_out)
    c.eq("clock stopped, gate closed: status bit 1 = 0 (counter A has stopped)", None if st is None else (st >> 1) & 1, 0)
    na, nb = int(dut.osc_a_n.value) - oa0, int(dut.osc_b_n.value) - ob0
    clock2 = Clock(dut.clk, CLK_NS, unit="ns", impl="gpi")
    clock2.start(start_high=False)
    await ClockCycles(dut.clk, 10)
    a1, b1 = await h.rdall()
    c.eq("A with the clock stopped = ring edges in the gate", (a1 - a0) & 0xFFFF, na)
    c.eq("B with the clock stopped = ring edges in the gate", (b1 - b0) & 0xFFFF, nb)
    dut._log.info(f"stopped clock: A {(a1 - a0) & 0xFFFF} B {(b1 - b0) & 0xFFFF} (ring periods 4.000 / 4.010 ns, gate 3 us)")
    c.done()


@cocotb.test(skip=STRUCT)
async def test_beat(dut):
    """RTL only (needs running rings): beat flop of two rings 4.000 / 4.010 ns on the raw pin."""
    h, _ = await start(dut)
    c = Chk(dut, "beat")
    w = fld(fld(fld(fld(0, F_RING, 16, 0x0003), F_SELA, 5, 2), F_SELB, 5, 3), F_RAW, 2, 1)
    await h.shift_cfg(w)
    await ClockCycles(dut.clk, 40)
    t = []

    async def watch():
        while True:
            await RisingEdge(dut.raw_pin)
            t.append(get_sim_time(unit="ns"))

    mon = cocotb.start_soon(watch())
    await ClockCycles(dut.clk, 300)        # 12 us
    mon.cancel()
    c.true("beat: 7 or 8 rises in 12 us", len(t) in (7, 8), f"{len(t)} rises")
    if len(t) >= 3:
        per = (t[-1] - t[1]) / (len(t) - 2)
        c.true("beat: mean period 1604 +- 10 ns", 1594 < per < 1614, f"{per:.1f} ns")
        for k in range(2, len(t)):
            c.true("beat: each period 1604 +- 44 ns (sampling at 4 ns, retiming at 40 ns)",
                   1560 < t[k] - t[k - 1] < 1648, f"{t[k] - t[k - 1]:.0f} ns")
        dut._log.info(f"beat: {len(t)} rises, mean period {per:.1f} ns")
    c.done()


PROBES = (["quiet heater %d" % u for u in range(12)] + ["noisy heater %d" % u for u in range(8)]
          + ["fighting drivers", "ring-pair coupling", "threshold-biased inverter", "chaotic network"]
          + ["ring %d" % r for r in range(16)] + ["ageing ring %d" % r for r in range(4)]
          + ["long-wire victim ring", "coupled ring X", "coupled ring Y", "Galois ring"]
          + ["probe %d (%d stages)" % (k, 3 + 2 * k) for k in range(4)]
          + ["side-channel target", "leak amplifier"])
# enabled straight from the chain, not stopped by BYP nor while shifting (v7: + the leak amplifier; the target is
# stopped while the chain shifts, not by BYP)
P_CHAIN = set(range(12)) | {20, 21, 53}
P_BYP_FREE = P_CHAIN | {52}                   # on with BYP = 1 when enabled (not shifting)
# v6: the four probe rings; v7: the target and its amplifier (all absent with SP_CHAOS_ODD) in tb.v p_on / p_en
PRB_BITS = (48, 49, 50, 51, 52, 53)
# v7: probe bits of structures not built (rings 14, 15; ageing rings >= NAGE): always 0
GONE_BITS = {38, 39} | {40 + r for r in range(NAGE, 4)}


def on_list(x):
    return [PROBES[i] for i in range(len(PROBES)) if (x >> i) & 1]


@cocotb.test()
async def test_reset_state(dut):
    """While rst_n is low every heater, fighting driver and free-running loop is off whatever the configuration
    chain holds (the chain itself is cleared only by shifting zeros in during the reset).  The chain is filled with
    ones (every enable on, BYP = 0), the reset is asserted before the shift ends, the structure probes of tb.v
    (p_on) are checked at once (the chain still full) and at every clock of a 70-clock reset."""
    h, _ = await start(dut)
    c = Chk(dut, "reset state")
    md = await md_present(h)
    co = await co_present(h)
    full = ((1 << 63) - 1) & ~1                    # every bit 1 except BYP
    if not STRUCT:
        # positive control (RTL): with the word in place and no reset every probe reads on
        await h.shift_cfg(full)
        await ClockCycles(dut.clk, 2)
        x = v(dut.p_on)
        exp = probe_mask(list(range(len(PROBES))), md, co)
        c.eq("positive control: every structure on with the full word and no reset", x, exp)
        await h.shift_cfg(full, keep_shift=True)   # reshift (the rings stop while shifting) and keep CFG_SHIFT
    else:
        c.skip("positive control of the ring probes (rings running)", "a running ring is an endless loop of "
               "unit delays in the cell models")
        await h.shift_cfg(full, keep_shift=True)
    # still shifting: BYP is forced, so only the chain-driven heaters, fighting drivers and coupling are on (v7: and
    # the leak amplifier; the target is stopped while the chain shifts)
    x = v(dut.p_on)
    exp_sh = probe_mask(sorted(P_CHAIN), md, co)
    c.eq("while shifting: only quiet heaters, fighting drivers, coupling and the leak amplifier on", x, exp_sh)
    # 5 ns after the last shift edge (clock high): reset asserted, 5 ns later CFG_SHIFT released (the clock gate
    # stays open through the reset); checked 34 ns after the edge, before the next rising edge moves the chain
    await Timer(5, unit="ns")
    dut.rst_n.value = 0
    await Timer(5, unit="ns")
    h.uio &= ~0x3
    dut.uio_in.value = h.uio
    await Timer(19, unit="ns")
    st = str(dut.uo_out.value)
    c.eq(f"reset asserted: chain output (bit 62, an asynchronously reset bit) reads 0 (status byte {st})", st[-1], "0")
    x = v(dut.p_on)
    c.eq("reset asserted, chain still full: every structure off", x, 0)
    c.eq("reset asserted, chain still full: the four probe rings off", None if x is None else (x >> 48) & 0xF, 0)
    c.eq("reset asserted, chain still full: target and leak amplifier off", None if x is None else (x >> 52) & 3, 0)
    if x:
        dut._log.error(f"on during reset: {on_list(x)}")
    bad = 0
    prb_q = []
    for k in range(70):
        await FallingEdge(dut.clk)
        await Timer(8, unit="ns")
        x = v(dut.p_on)
        if x != 0:
            bad += 1
            dut._log.error(f"clock {k} of the reset: on {on_list(x) if x is not None else 'unknown'}")
        x = v(dut.p_en)
        if x != 0:
            bad += 1
            dut._log.error(f"clock {k} of the reset: enabled {on_list(x) if x is not None else 'unknown'}")
        if v(dut.p_bsrc) != 0:
            bad += 1
            dut._log.error(f"clock {k} of the reset: ring bypass source not static")
        if not STRUCT and not co:
            prb_q.append(tuple(int(dut.user_project.u_core.g_prb.u_prb.g_p[p].u_p.dq.value) for p in range(4)))
    c.eq("every clock of a 70-clock reset: every structure off and the bypass source static", bad, 0)
    if not STRUCT and not co:
        c.eq("RTL: the probe dividers held at 0 during the reset", sorted(set(prb_q)), [(0, 0, 0, 0)])
    elif GATES and not co:
        # p_handq: clock gate, 24 delay-line capture flops, then the 16 probe divider flops in the low bits
        c.eq("gate level: the 16 probe divider flops read 0 during the reset (tb.p_handq)", str(dut.p_handq.value)[-16:],
             "0" * 16)
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 3)
    c.eq("after the reset: every structure off", v(dut.p_on), 0)
    c.eq("after the reset: the chain reads back all zeros", await h.shift_cfg(0), 0)
    c.done()


@cocotb.test(skip=not GATES)
async def test_flops_known(dut):
    """Gate level only: after the documented reset (70 clocks, at least 63) every flip-flop and the clock gate of the
    powered netlist hold a known value, although every flop starts unknown in the cell models."""
    h, _ = await start(dut)
    await ClockCycles(dut.clk, 2)
    c = Chk(dut, "flops known")
    unknown, n = [], 0
    for inst in dut.user_project:
        dn = getattr(inst, "_def_name", "") or ""
        if not dn.startswith("sky130_fd_sc_hd__"):
            continue
        cell = dn[len("sky130_fd_sc_hd__"):]
        if re.match(r"(df|dlx|dlr|dlclkp|sdf|edf)", cell):     # flops, latches, clock gate (not dlygate)
            pin = "GCLK" if cell.startswith("dlclkp") else "Q"
            n += 1
            if inst._name.startswith("\\") or "." in inst._name:
                continue                      # hand cells with escaped names: checked through tb.p_handq below
            q = getattr(inst, pin)
            if not q.value.is_resolvable:
                unknown.append(f"{inst._name} ({cell}) = {q.value}")
    hq = dut.p_handq.value
    c.eq("delay-line capture flops, probe dividers and the chain's and target's clock gates known (tb.p_handq)",
         hq.is_resolvable, True)
    c.secret("v7: the target's R flops known (tb.u_peek)", dut.u_peek.r.value.is_resolvable)
    dut._log.info(f"{n} flip-flops and clock gates found in the netlist; hand cells {hq}")
    c.true("flops found in the netlist", n > 100, f"{n}")
    c.eq("flops still unknown after the reset", unknown[:20], [])
    c.done()


# ======================================================================================== review hardening tests
# behavioural ring periods (ps) per oscillator source (sp_core RPER, sp_ageset, sp_lwire, sp_odd): all distinct, so
# a swapped multiplexer input or chain field gives a wrong count
SRC_PER = {2 + r: p for r, p in enumerate([4000, 4010, 5000, 3800, 4200, 4800, 5500, 6000, 7000, 4100, 4500, 4300,
                                           8000, 9000, 3300, 2500])}
SRC_PER.update({18: 4600, 19: 4610, 20: 4620, 21: 4630, 22: 3100, 23: 2900, 24: 3000})
SRC_PER.update({S_PRB + k: 16 * PRB_PER[k] for k in range(4)})   # v6: probes, ring period x 16 (divider)
SRC_EN = {2 + r: F_RING + r for r in range(16)}
SRC_EN.update({18 + r: F_AGE + r for r in range(4)})
SRC_EN.update({22: F_LW, 23: F_ODD + 4, 24: F_ODD + 5, 25: F_CH, 26: F_GARO})
SRC_EN.update({S_PRB + k: F_PRB + k for k in range(4)})
ALL_EN = 0
for _b in SRC_EN.values():
    ALL_EN |= 1 << _b


@cocotb.test(skip=STRUCT)
async def test_ring_sources(dut):
    """RTL only (running rings): every oscillator source counted with all structures enabled; each ring has its own
    behavioural period, so the count identifies the source (multiplexer inputs and enable fields); then each source
    with its own enable off must count 0 (a ring that never runs, or an inverted enable, fails here)."""
    h, _ = await start(dut)
    c = Chk(dut, "ring sources")
    co = await co_present(h)
    T = 400 * CLK_NS
    allen = ALL_EN if co else ALL_EN & ~HOLD_MASK   # v7: bits 61, 62 are DL_HOLD (would hold the read byte)
    for n in range(2, 31):
        for on in (1, 0):
            w = allen if on else allen & ~(1 << SRC_EN[n])
            w = fld(fld(w, F_SELA, 5, n), F_SELB, 5, n)
            await h.shift_cfg(w)
            a0, b0 = await h.rdall()
            await h.gate_cycles(400)
            a1, b1 = await h.rdall()
            na, nb = (a1 - a0) & 0xFFFF, (b1 - b0) & 0xFFFF
            if (n in (23, 24, 25) and not co) or (n >= S_PRB and co) or n in GONE_SRC:
                c.eq(f"source {n} (block not built in) counts 0", (na, nb), (0, 0))
            elif not on:
                c.eq(f"source {n} with its enable off counts 0 (A)", na, 0)
                c.eq(f"source {n} with its enable off counts 0 (B)", nb, 0)
            elif n in SRC_PER:
                e = round(T * 1000 / SRC_PER[n])
                c.true(f"source {n} count on A identifies its ring", abs(na - e) <= 2, f"{na}, expected {e}")
                c.true(f"source {n} count on B identifies its ring", abs(nb - e) <= 2, f"{nb}, expected {e}")
            else:
                c.true(f"source {n} (chaotic / Galois) runs when enabled", na > 100 and nb > 100, f"A {na} B {nb}")
    await h.shift_cfg(0)
    c.done()


# probe bit of each enable bit of the chain (tb.v p_on)
EN_PROBE = {F_RING + r: 24 + r for r in range(16)}
EN_PROBE.update({F_AGE + r: 40 + r for r in range(4)})
EN_PROBE.update({F_QH + g: [4 * g + u for u in range(4)] for g in range(3)})
EN_PROBE.update({F_NH + g: [12 + 4 * g + u for u in range(4)] for g in range(2)})
EN_PROBE.update({F_LW: 44, F_GARO: 47})
# bits 54 and 56-62: with SP_CHAOS_ODD the chaotic network (54) and the oddities (fen 56, ten 59, rings X / Y 60 / 61,
# coupling 62); otherwise v6 probe enables 56-59 (probe rings 48-51) and v7 leak amplifier 54 (53), target 60 (52),
# DL_HOLD 61 / 62 (no structure)
EN_PROBE_CO = {F_ODD: 20, F_ODD + 3: 22, F_CH: 23, F_ODD + 4: 45, F_ODD + 5: 46, F_ODD + 6: 21}
EN_PROBE_PRB = {F_PRB + k: 48 + k for k in range(4)}
EN_PROBE_PRB.update({F_AMP: 53, F_TGT: 52, F_HOLD: [], F_HOLD + 1: []})


CO_BITS = (20, 21, 22, 23, 45, 46)            # fighting drivers, coupling, threshold inverter, chaos, rings X / Y


def probe_mask(bits, md=True, co=True):
    m = 0
    for b in (bits if isinstance(bits, list) else [bits]):
        if (md or not (b < 12 or b in (20, 21))) and (co or b not in CO_BITS) and (not co or b not in PRB_BITS) \
                and b not in GONE_BITS:
            m |= 1 << b
    return m


@cocotb.test()
async def test_enable_map(dut):
    """Every enable bit of the chain switches on exactly its own structures, seen at the cells' enable and select
    pins (heater groups near / mid / far, heater polarity, ring loops).  Then all enables with BYP = 1: only the
    chain-driven heaters, fighting drivers and coupling stay on; rings, noisy heaters, chaotic network and threshold
    inverter are stopped by the bypass.  At gate level each structure runs only for a few clocks (until the next
    shift forces the bypass)."""
    h, _ = await start(dut)
    c = Chk(dut, "enable map")
    md = await md_present(h)
    co = await co_present(h)
    BYPG = (12, 13, 14, 15, 16, 17, 18, 19, 22, 23)   # noisy heaters, threshold inverter, chaos: gated by the bypass
    if STRUCT:
        # with the cell models a closed loop has zero delay and never settles: BYP stays 1 and the enables are seen
        # where they reach the cells (p_en); the bypass-gated ones are only checked in RTL
        c.skip("noisy heater, chaotic network and threshold inverter enable map",
               "their enable is gated by the bypass, and without it their loop would run with zero delay")
    emap = dict(EN_PROBE)
    emap.update(EN_PROBE_CO if co else EN_PROBE_PRB)   # bits 56-59: probe enables (v6) or oddities (SP_CHAOS_ODD)
    for bit in sorted(emap):
        if STRUCT:
            await h.shift_cfg((1 << bit) | 1)    # BYP = 1, only this enable
            await Timer(20, unit="ns")
            exp = probe_mask(emap[bit], md, co) & ~sum(1 << b for b in BYPG)
            x = v(dut.p_en)
        else:
            await h.shift_cfg(1 << bit)          # BYP = 0, only this enable: the structure runs
            await Timer(20, unit="ns")
            exp = probe_mask(emap[bit], md, co)
            x = v(dut.p_on)
        c.eq(f"chain bit {bit} alone: structures on", None if x is None else on_list(x), on_list(exp))
    allw = (ALL_EN | sum(1 << (F_QH + g) for g in range(3)) | sum(1 << (F_NH + g) for g in range(2))
            | (1 << (F_ODD + 3)) | (1 << (F_ODD + 6)) | (1 << F_ODD) | (1 << F_AMP) | (1 << F_TGT) | 1)
    await h.shift_cfg(allw)
    await Timer(20, unit="ns")
    exp = probe_mask(sorted(P_BYP_FREE), md, co)
    x = v(dut.p_on)
    c.eq("all enables with BYP = 1: only quiet heaters, fighting drivers, coupling, target and amplifier on",
         None if x is None else on_list(x), on_list(exp))
    await h.shift_cfg(0)
    c.eq("all off after shifting zeros", v(dut.p_on), 0)
    c.done()


@cocotb.test()
async def test_dividers(dut):
    """Every DIV_A and DIV_B setting: the pin is counter bit 4 + setting (divide by 32 to 4096), checked against a
    counter value with an irregular pattern in bits 4-11 (0x0D20), so any wrong select bit shows."""
    h, _ = await start(dut)
    c = Chk(dut, "dividers")
    w = fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 1), F_SELB, 5, 1)
    await h.shift_cfg(w)
    await h.gate_cycles(2 * 0x0D20)
    a, b = await h.rdall()
    c.eq("A = 0x0D20", a, 0x0D20)
    c.eq("B = 0x0D20", b, 0x0D20)
    for d in range(8):
        await h.shift_cfg(fld(fld(w, F_DIVA, 3, d), F_DIVB, 3, 7 - d))
        x = v(dut.uio_out)
        c.eq(f"DIV_A setting {d} = counter bit {4 + d}", None if x is None else (x >> 5) & 1, (0x0D20 >> (4 + d)) & 1)
        c.eq(f"DIV_B setting {7 - d} = counter bit {11 - d}", None if x is None else (x >> 6) & 1,
             (0x0D20 >> (11 - d)) & 1)
    c.done()


async def gate_count(h, n, sel_a, sel_b, w):
    """Shift w with the two sources set, gate n clocks; the counts of A and B (None if unknown).  80 clocks after the
    gate: a probe in bypass has one edge per 32 clocks, and a counter stops two of its source edges after the gate."""
    await h.shift_cfg(fld(fld(w, F_SELA, 5, sel_a), F_SELB, 5, sel_b))
    a0, b0 = await h.rdall()
    await h.gate_cycles(n, settle=80)
    a1, b1 = await h.rdall()
    return (None if None in (a0, a1) else (a1 - a0) & 0xFFFF), (None if None in (b0, b1) else (b1 - b0) & 0xFFFF)


async def probe_counts(h, n, w):
    """Counts of the four probe sources 27-30 over gates of n clocks (two gates: 27 / 28 on A / B, then 29 / 30)."""
    out = []
    for sa, sb in ((S_PRB, S_PRB + 1), (S_PRB + 2, S_PRB + 3)):
        out += list(await gate_count(h, n, sa, sb, w))
    return out


@cocotb.test()
async def test_probe_bypass(dut):
    """Counter-limit probe in bypass, every level: with BYP = 1 a probe's ring is a delay line driven by the board
    clock / 2 only while its own enable is on, so with probe k alone enabled only source 27 + k counts (gate / 32:
    board clock / 2, divider / 16) and the other three probe sources count 0.  Each probe is so identified by its
    enable bit, its multiplexer code and its divider length; then all four together and none."""
    h, _ = await start(dut)
    c = Chk(dut, "probe bypass")
    co = await co_present(h)
    G = 512
    for k in range(4):
        got = await probe_counts(h, G, fld(fld(0, F_BYP, 1, 1), F_PRB, 4, 1 << k))
        exp = [0] * 4 if co else [G // 32 if j == k else 0 for j in range(4)]
        c.eq(f"probe {k} ({3 + 2 * k} stages) alone enabled, bypass: counts of sources 27-30", got, exp)
    got = await probe_counts(h, G, fld(fld(0, F_BYP, 1, 1), F_PRB, 4, 0xF))
    c.eq("all four probes enabled, bypass: counts of sources 27-30", got, [0 if co else G // 32] * 4)
    got = await probe_counts(h, G, fld(0, F_BYP, 1, 1))
    c.eq("no probe enabled, bypass: counts of sources 27-30", got, [0] * 4)
    c.done()


@cocotb.test(skip=STRUCT)
async def test_probe_sources(dut):
    """RTL only (running rings): each probe running alone (BYP = 0) gives its own count on its own code (behavioural
    ring periods 300 / 500 / 700 / 900 ps, divided by 16) while the other probe codes count 0; with all four running,
    counter B on the board clock / 2 still counts exactly (the rest of the read-out does not depend on them)."""
    h, _ = await start(dut)
    c = Chk(dut, "probe sources")
    co = await co_present(h)
    T = 400
    e = [round(T * CLK_NS * 1000 / (16 * PRB_PER[k])) for k in range(4)]
    for k in range(4):
        got = await probe_counts(h, T, fld(0, F_PRB, 4, 1 << k))
        if co:
            c.eq(f"probe {k}: absent with SP_CHAOS_ODD, counts 0", got, [0] * 4)
            continue
        ok = all((abs(got[j] - e[k]) <= 2) if j == k else got[j] == 0 for j in range(4))
        c.true(f"probe {k} running alone: its code counts about {e[k]}, the other probe codes 0", ok, f"{got}")
    for k in range(4):
        na, nb = await gate_count(h, T, S_PRB + k, 1, fld(0, F_PRB, 4, 0xF))
        if not co:
            c.true(f"all four running: probe {k} on A counts about {e[k]}", abs(na - e[k]) <= 2, f"{na}")
        c.eq(f"all four running: B on the board clock / 2 counts exactly {T // 2}", nb, T // 2)
    await h.shift_cfg(0)
    c.done()


@cocotb.test()
async def test_probe_dividers(dut):
    """Divider settings on the probe sources: the DIV_A / DIV_B pin is counter bit 4 + setting while counters A and
    B count probe sources (RTL: probes 0 and 3 running; cell models and gate level: probes 0 and 1 in bypass): for
    every setting the pin's rising edges during a gate equal those of that counter bit, and after the gate the pin
    equals the bit."""
    h, _ = await start(dut)
    c = Chk(dut, "probe dividers")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no counter-limit probe, nothing to check")
        c.done()
        return
    if STRUCT:
        w, sa, sb, G = fld(fld(0, F_BYP, 1, 1), F_PRB, 4, 0x3), S_PRB, S_PRB + 1, 4096
    else:
        w, sa, sb, G = fld(0, F_PRB, 4, 0x9), S_PRB, S_PRB + 3, 2000
    rises = [0, 0]

    async def count_rises(i, sig):
        while True:
            await RisingEdge(sig)
            rises[i] += 1

    for d in range(8):
        await h.shift_cfg(fld(fld(fld(fld(w, F_SELA, 5, sa), F_SELB, 5, sb), F_DIVA, 3, d), F_DIVB, 3, 7 - d))
        a0, b0 = await h.rdall()
        rises[0] = rises[1] = 0
        mons = [cocotb.start_soon(count_rises(0, dut.div_a)), cocotb.start_soon(count_rises(1, dut.div_b))]
        await h.gate_cycles(G, settle=80)
        for m in mons:
            m.cancel()
        a1, b1 = await h.rdall()
        if None in (a0, a1, b0, b1):
            c.eq(f"setting {d}: counters known", (a0, a1, b0, b1), "known")
            continue
        c.true(f"setting {d}: counter A moved on probe source {sa}", a1 != a0, f"{a0} -> {a1}")
        c.eq(f"DIV_A setting {d}: pin rises = rises of counter A bit {4 + d}", rises[0], rises16(a0, a1, 4 + d))
        c.eq(f"DIV_B setting {7 - d}: pin rises = rises of counter B bit {11 - d}", rises[1], rises16(b0, b1, 11 - d))
        x = v(dut.uio_out)
        c.eq(f"DIV_A setting {d}: pin = counter A bit {4 + d} after the gate", None if x is None else (x >> 5) & 1,
             (a1 >> (4 + d)) & 1)
        c.eq(f"DIV_B setting {7 - d}: pin = counter B bit {11 - d} after the gate", None if x is None else (x >> 6) & 1,
             (b1 >> (11 - d)) & 1)
    await h.shift_cfg(0)
    c.done()


@cocotb.test()
async def test_status_gate(dut):
    """v6 status bit 1 = the gate as counter A's synchroniser sees it (replaces v5's counter C): it rises and falls
    two edges of counter A's source after the gate pin (here the board clock / 2, an edge every second falling clock
    edge: seen at the 2nd or 3rd sample after the gate rises, 30 ns after each rising edge, and at the 3rd or 4th
    after it falls 25 ns after a rising edge, depending on that phase); with no source on A it stays 0 even while
    counter B counts (so it is A's, not B's, not a board-clock synchroniser and not the pin itself).  Counter A
    counts two more source edges after the gate falls (its synchroniser; v5 tested this on counter C)."""
    h, _ = await start(dut)
    c = Chk(dut, "status bit 1 and gate synchroniser")

    async def st1_seq(n):
        """status bit 1 at 30 ns after each of the next n rising clock edges"""
        out = []
        for _ in range(n):
            await RisingEdge(dut.clk)
            await Timer(15, unit="ns")
            dut.ui_in.value = R_ST
            await Timer(15, unit="ns")
            s = v(dut.uo_out)
            out.append(None if s is None else (s >> 1) & 1)
        return out

    await h.shift_cfg(fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 1), F_SELB, 5, 0))   # A: clk / 2, B: none
    c.eq("gate closed: status bit 1 = 0", (await st1_seq(1))[0], 0)
    await Timer(5, unit="ns")                  # 35 ns after the edge: past the falling edge
    await RisingEdge(dut.clk)
    await Timer(10, unit="ns")
    h.set_uio(2, 1)
    s = await st1_seq(8)
    first = s.index(1) if 1 in s else None
    c.true("gate rises: status bit 1 rises two source edges later (2nd or 3rd sample) and stays 1",
           first in (1, 2) and all(x == 0 for x in s[:first]) and all(x == 1 for x in s[first:]), f"{s}")
    # gate falls 25 ns after a rising edge (just after the falling edge that may move counter A's source), so the
    # low byte of counter A can be read before the next source edge
    await RisingEdge(dut.clk)
    await Timer(25, unit="ns")
    h.set_uio(2, 0)
    dut.ui_in.value = R_A
    await Timer(15, unit="ns")
    a_lo0 = v(dut.uo_out)
    s = await st1_seq(8)
    first = s.index(0) if 0 in s else None
    c.true("gate falls: status bit 1 falls two source edges later (3rd or 4th sample) and stays 0",
           first in (2, 3) and all(x == 1 for x in s[:first]) and all(x == 0 for x in s[first:]), f"{s}")
    dut.ui_in.value = R_A
    await Timer(15, unit="ns")
    a_lo1 = v(dut.uo_out)
    c.eq("counter A counts 2 more source edges after the gate falls (synchroniser)",
         None if None in (a_lo0, a_lo1) else (a_lo1 - a_lo0) & 0xFF, 2)
    # no source on A, counter B counting: status bit 1 must stay 0
    await h.shift_cfg(fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 0), F_SELB, 5, 1))
    a0, b0 = await h.rdall()
    await RisingEdge(dut.clk)
    await Timer(10, unit="ns")
    h.set_uio(2, 1)
    s = await st1_seq(10)
    c.eq("A without a source, B counting: status bit 1 stays 0 while the gate is open", s, [0] * 10)
    await RisingEdge(dut.clk)
    await Timer(10, unit="ns")
    h.set_uio(2, 0)
    await ClockCycles(dut.clk, 8)
    a1, b1 = await h.rdall()
    c.eq("A without a source counts 0", None if None in (a0, a1) else (a1 - a0) & 0xFFFF, 0)
    c.true("B counted meanwhile", None not in (b0, b1) and (b1 - b0) & 0xFFFF in (5, 6), f"{b0} -> {b1}")
    c.done()


@cocotb.test()
async def test_raw_bits(dut):
    """RAW pin with RAW_SEL = 0: every bit select RBIT of two bytes with distinct bit patterns (identity, version)."""
    h, _ = await start(dut)
    c = Chk(dut, "raw bit select")
    for a in (R_ID, R_VER):
        byte = await h.rd(a)
        for bsel in range(8):
            dut.ui_in.value = (bsel << 5) | a
            await Timer(15, unit="ns")
            x = v(dut.uio_out)
            c.eq(f"RAW = bit {bsel} of byte {a}", None if x is None else x >> 7, (byte >> bsel) & 1)
    c.done()


@cocotb.test()
async def test_aggressor(dut):
    """AG_MODE: 0 low, 1 high, 2 board clock / 2, 3 its inverse (seen at the aggressor buffers' outputs)."""
    h, _ = await start(dut)
    c = Chk(dut, "aggressor")
    seen = {}
    for mode in range(4):
        await h.shift_cfg(fld(fld(0, F_BYP, 1, 1), F_AG, 2, mode))
        s = []
        for _ in range(6):
            await RisingEdge(dut.clk)
            await Timer(15, unit="ns")
            s.append(v(dut.p_aggr))
        seen[mode] = s
    c.eq("mode 0: low", seen[0], [0] * 6)
    c.eq("mode 1: high", seen[1], [1] * 6)
    c.true("mode 2: toggles every clock", all(seen[2][k] != seen[2][k + 1] for k in range(5)), f"{seen[2]}")
    c.true("mode 3: toggles every clock", all(seen[3][k] != seen[3][k + 1] for k in range(5)), f"{seen[3]}")
    # modes 2 and 3 were sampled 63 + 3 + 6 = 72 clocks apart (even): the inverse means opposite values
    c.true("mode 3 is the inverse of mode 2", all(seen[2][k] != seen[3][k] for k in range(6)), f"{seen[2]} {seen[3]}")
    c.done()


@cocotb.test(skip=STRUCT)
async def test_beat_retiming(dut):
    """RTL only (running rings): the beat flop reaches the raw pin retimed to the board clock (every edge right after
    a rising clock edge).  (v5 also tested the statistics mode here; it is removed in v6.)"""
    h, _ = await start(dut)
    c = Chk(dut, "beat retiming")
    # beat retiming: rings 0 and 1 (4.000 / 4.010 ns), raw pin = beat flop
    w = fld(fld(fld(fld(0, F_RING, 16, 0x0003), F_SELA, 5, 2), F_SELB, 5, 3), F_RAW, 2, 1)
    await h.shift_cfg(w)
    await RisingEdge(dut.clk)
    t0 = get_sim_time(unit="ps")
    t = []

    async def watch():
        while True:
            await RisingEdge(dut.raw_pin)
            t.append(get_sim_time(unit="ps"))

    mon = cocotb.start_soon(watch())
    await ClockCycles(dut.clk, 300)
    mon.cancel()
    off = [((x - t0) % (CLK_NS * 1000)) for x in t]
    c.true("beat: raw-pin rises seen", len(t) >= 5, f"{len(t)}")
    c.true("beat: every raw-pin rise on a rising clock edge (retimed)", all(o <= 1000 for o in off), f"offsets ps {off[:8]}")
    await h.shift_cfg(0)
    c.done()


ARST_BITS = [b for b in range(63) if 39 <= b <= 43 or 54 <= b <= 62]
M63 = (1 << 63) - 1


def chain_after(w, shifts):
    """The chain after `shifts` clock edges in reset: zeros in at bit 0, the asynchronously reset bits held 0."""
    r = [(w >> k) & 1 for k in range(63)]
    for k in ARST_BITS:
        r[k] = 0
    for _ in range(shifts):
        r = [0] + r[:-1]
        for k in ARST_BITS:
            r[k] = 0
    return sum(b << k for k, b in enumerate(r))


async def reset_checks(dut, c, label, en=True):
    x = v(dut.p_on)
    c.eq(f"{label}: every structure off", None if x is None else on_list(x), [])
    c.eq(f"{label}: the four probe rings off", None if x is None else (x >> 48) & 0xF, 0)
    c.eq(f"{label}: target and leak amplifier off", None if x is None else (x >> 52) & 3, 0)
    if en:
        x = v(dut.p_en)
        c.eq(f"{label}: every enable off (not only bypassed)", None if x is None else on_list(x), [])
        c.eq(f"{label}: the four probe enables off", None if x is None else (x >> 48) & 0xF, 0)
        c.secret(f"{label}: target register R cleared", v(dut.u_peek.r) == 0)


@cocotb.test()
async def test_reset_short(dut):
    """A reset of 5 clocks (shorter than the 63 that flush the chain), with every enable in the chain: everything is
    off during the reset, and afterwards the asynchronously reset chain bits (heater groups, chaotic network, Galois
    ring, oddities) read 0 while the other bits have only moved by 5 places."""
    h, _ = await start(dut)
    c = Chk(dut, "short reset")
    full = ((1 << 63) - 1) & ~1
    await h.shift_cfg(full, keep_shift=True)      # CFG_SHIFT stays 1 throughout: BYP forced, no ring runs
    dut.rst_n.value = 0
    await Timer(25, unit="ns")
    await reset_checks(dut, c, "short reset, first clock")
    for k in range(5):
        await RisingEdge(dut.clk)
        await Timer(8, unit="ns")
        await reset_checks(dut, c, f"short reset, clock {k}")
    dut.rst_n.value = 1                           # 5 edges in reset; CFG_SHIFT still 1
    await Timer(1, unit="ns")
    rb = await h.shift_cfg(0)                     # read the chain out (CFG_SHIFT stays 1 until its end)
    # CFG_SHIFT was already 1, so the first edge of the read-out shifts once more (a 0) before the first bit is read
    c.eq("chain after a 5-clock reset", None if rb is None else hex(rb), hex((chain_after(full, 5) << 1) & M63))
    c.eq("after the short reset and a shift of zeros: every structure off", v(dut.p_on), 0)
    c.done()


@cocotb.test()
async def test_reset_clock_stopped(dut):
    """Reset with the board clock stopped (as at power-up without a clock): everything off at once, and the
    asynchronously reset chain bits cleared without any clock edge; the other bits keep their value."""
    h, clock = await start(dut)
    c = Chk(dut, "reset with the clock stopped")
    full = ((1 << 63) - 1) & ~1
    await h.shift_cfg(full, keep_shift=True)      # clock high, 5 ns after the last shift edge, CFG_SHIFT 1
    clock.stop()
    dut.clk.value = 1
    await Timer(10, unit="ns")
    dut.rst_n.value = 0
    await Timer(200, unit="ns")
    await reset_checks(dut, c, "clock stopped, in reset")
    dut.ui_in.value = R_ST
    await Timer(15, unit="ns")
    c.eq("clock stopped, in reset: chain output (bit 62, reset asynchronously) reads 0 (status byte)",
         str(dut.uo_out.value)[-1], "0")
    dut.rst_n.value = 1
    await Timer(200, unit="ns")
    await reset_checks(dut, c, "clock stopped, after the reset (CFG_SHIFT still 1: bypass)", en=False)
    clock2 = Clock(dut.clk, CLK_NS, unit="ns", impl="gpi")
    clock2.start(start_high=True)
    rb = await h.shift_cfg(0)
    c.eq("chain after the reset with the clock stopped (no edge in reset; one extra shift at the read-out)",
         None if rb is None else hex(rb), hex((chain_after(full, 0) << 1) & M63))
    c.done()


def _norm(n):
    return n.lstrip("\\").strip()


def cell_map(dut):
    """Instance path -> cell name of every sky130 cell below the design (flat at gate level, hierarchical in the
    cell-model RTL)."""
    out = {}

    def walk(hdl, prefix):
        for ch in hdl:
            dn = getattr(ch, "_def_name", None)
            if not dn:
                continue
            name = prefix + _norm(ch._name)
            if dn.startswith("sky130_fd_sc_hd__"):
                out[name] = dn[len("sky130_fd_sc_hd__"):]
            else:
                walk(ch, name + ".")
    walk(dut.user_project, "")
    return out


@cocotb.test(skip=not GATES)
async def test_structure(dut):
    """Gate level only (the simulator does not list every element of a generate array in the cell-model RTL; there
    scripts/netcheck.py --signature checks the same on the elaborated source): structural signature of the experiments that logic cannot tell apart - the
    leaky-node reader of each variant (inv_1, nand4_1, nor4_1, inv_1), the Galois ring's tap positions (xnor2_1 at
    stages 2, 4, 5, 7), the stage cells and counts of every ring, the latch cells."""
    import re
    await start(dut, reset_cycles=8)
    c = Chk(dut, "structure")
    cm = cell_map(dut)
    dut._log.info(f"{len(cm)} cells found")
    for var, exp in enumerate(["inv_1", "nand4_1", "nor4_1", "inv_1"]):
        rd = [t for n, t in cm.items() if re.search(rf"u_leak\.g_v\[{var}\]\.u_lk\.g_n\[\d+\]\..*pk_r$", n)]
        c.eq(f"leaky variant {var} readers (v6: 16)", (sorted(set(rd)), len(rd)), ([exp], NLEAK))
        wr = [t for n, t in cm.items() if re.search(rf"u_leak\.g_v\[{var}\]\.u_lk\.g_n\[\d+\]\.pk_w$", n)]
        c.eq(f"leaky variant {var} writers", (sorted(set(wr)), len(wr)), (["einvp_1"], NLEAK))
        # drivers: one write-enable buffer and one data inverter per 8 nodes (u_* cells: the flow may upsize them)
        dr = sorted(re.sub(r"_\d+$", "", t) for n, t in cm.items()
                    if re.search(rf"u_leak\.g_v\[{var}\]\.u_lk\.g_g\[\d+\]\.u_ib[wd]$", n))
        c.eq(f"leaky variant {var} drivers (a buffer and an inverter per 8 nodes)", dr, ["buf", "buf", "inv", "inv"])
    # v6 counter-limit probe: per probe the enable and bypass NANDs, N - 2 inverter stages, 4 divider flops and
    # their toggle inverters (connectivity, i.e. the tap and the divider chain: scripts/netcheck.py)
    for k in range(4):
        p = rf"u_prb\.g_p\[{k}\]\.u_p\."
        nn = 3 + 2 * k
        hb = sorted(t for n, t in cm.items() if re.search(p + r"pk_(hd|bs)$", n))
        c.eq(f"probe {k}: enable and bypass NAND", hb, ["nand2_2", "nand2_2"])
        st = [t for n, t in cm.items() if re.search(p + r"g_st\[\d+\]\.pk_c$", n)]
        c.eq(f"probe {k}: inverter stages ({nn} stages in all)", (sorted(set(st)), len(st)), (["inv_2"], nn - 2))
        ff = [t for n, t in cm.items() if re.search(p + r"(pk_f0|g_d\[\d+\]\.pk_f)$", n)]
        c.eq(f"probe {k}: divider flops", (sorted(set(ff)), len(ff)), (["dfrtp_2"], 4))
        iv = [t for n, t in cm.items() if re.search(p + r"(pk_i0|g_d\[\d+\]\.pk_i)$", n)]
        c.eq(f"probe {k}: divider toggle inverters", (sorted(set(iv)), len(iv)), (["inv_1"], 4))
    garo = {}
    for n, t in cm.items():
        m = re.search(r"u_garo\.g_st\[(\d+)\]\..*pk_c$", n)
        if m:
            garo[int(m.group(1))] = t
    c.eq("Galois ring stage cells", [garo.get(i) for i in range(10)],
         ["xnor2_1" if i in (2, 4, 5, 7) else "inv_1" for i in range(10)])
    types = {0: "inv_1", 1: "nand2_1", 2: "nor2_1", 3: "nand4_1", 4: "nor4_1", 5: "dlygate4sd3_1", 6: "clkdlybuf4s50_1",
             7: "einvp_1", 8: "xor2_1", 10: "nand4_1", 11: "nor4_1", 14: "inv_1"}
    rt = [0, 0, 3, 9, 1, 2, 4, 5, 6, 7, 8, 14, 10, 11, 0, 0]
    rl = [28, 28, 10, 8, 20, 14, 4, 3, 3, 16, 8, 10, 10, 4, 28, 20]
    for r in range(16):
        if r >= NR:   # v7: rings 14 and 15 are not built
            st = [t for n, t in cm.items() if re.search(rf"u_rings\.g_r\[{r}\]\.", n)]
            c.eq(f"ring {r}: not built in v7", len(st), 0)
        elif rt[r] == 9:
            st = [t for n, t in cm.items() if re.search(rf"u_rings\.g_r\[{r}\]\.g_on\.u_ring\.g_str\.g_st\[\d+\]\.pk_c$", n)]
            c.eq(f"ring {r} (self-timed): maj3 stages", (sorted(set(st)), len(st)), (["maj3_1"], rl[r]))
        else:
            st = [t for n, t in cm.items() if re.search(rf"u_rings\.g_r\[{r}\]\.g_on\.u_ring\.g_conv\.g_st\[\d+\]\..*pk_c$", n)]
            c.eq(f"ring {r}: stage cells", (sorted(set(st)), len(st)), ([types[rt[r]]], rl[r]))
    for r in range(4):
        st = [t for n, t in cm.items() if re.search(rf"u_age\.g_r\[{r}\]\.u_ring\.g_conv\.g_st\[\d+\]\..*pk_c$", n)]
        c.eq(f"ageing ring {r}", (sorted(set(st)), len(st)), (["inv_1"], 18) if r < NAGE else ([], 0))
    # v7 side-channel target: R (8 dfrtp_1), the key stage (8 xor2), two S-boxes of 13 cells, the amplifier
    # (8 and2_4 + 8 inv_2 loads) and the clock gate (function and loads of every net: scripts/netcheck.py)
    tp = r"u_tgt\."
    if any(re.search(tp, n) for n in cm):
        for what, pat, exp in (("R flops", r"g_r\[\d\]\.pk_r$", (["dfrtp_1"], 8)),
                               ("amplifier drivers", r"g_r\[\d\]\.pk_ad$", (["and2_4"], 8)),
                               ("amplifier dummy loads", r"g_r\[\d\]\.pk_al$", (["inv_2"], 8)),
                               ("key stage", r"g_k\[\d\]\.g_t\.u_kx$", (["xor2"], 8)),
                               ("clock gate", r"u_icg\.u_icg$", (["dlclkp_1"], 1))):
            got = [re.sub(r"_\d+$", "", t) if what == "key stage" else t for n, t in cm.items() if re.search(tp + pat, n)]
            c.eq(f"target {what}", (sorted(set(got)), len(got)), exp)
        for s in range(2):
            sb = sorted(t for n, t in cm.items() if re.search(tp + rf"g_s\[{s}\]\.u_sb\.pk_g\d+$", n))
            c.eq(f"target S-box {s}: 13 cells", sb, sorted(["xor2_1"] * 4 + ["xnor2_1"] * 5 + ["nand2_1"] * 2 + ["nor2_1"] * 2))
    else:
        c.true("target present (SP_CHAOS_ODD builds have none)", any(".u_odd." in k for k in cm))
    ld = [t for n, t in cm.items() if re.search(r"u_rings\.g_r\[11\]\..*pk_ld$", n)]
    c.eq("ring 11: one inv_8 load per stage", (sorted(set(ld)), len(ld)), (["inv_8"], 10))
    co = any(".u_odd." in k for k in cm)
    for name, pat, n in (("long-wire victim", r"u_lwire\.u_v\.g_conv\.g_st\[\d+\]\..*pk_c$", 24),
                         ("coupled ring X", r"u_odd\.g_st\[\d+\]\.pk_cx$", 24 if co else 0),
                         ("coupled ring Y", r"u_odd\.g_st\[\d+\]\.pk_cy$", 24 if co else 0)):
        c.eq(f"{name}: stages", len([1 for k in cm if re.search(pat, k)]), n)
    nl = [t for n, t in cm.items() if re.search(r"u_lat\.u_(st|os)\.g_c\[\d+\]\..*pk_[ab]$", n)]
    c.eq("latch cells: 80 nand3_1", (sorted(set(nl)), len(nl)), (["nand3_1"], 80))
    c.done()


# ======================================================================================== v7 side-channel target
# R and the amplifier wires are read through tb.u_peek (not dumped).  Never print R, the key or anything computed
# from them: the checks report counts, or use Chk.secret.
def peek_r(dut):
    return v(dut.u_peek.r)


async def target_step(dut, x):
    """ui_in = x while the clock is low (5 ns after the falling edge); returns after the next rising edge (+5 ns),
    when R has taken S(x ^ K) if the target runs."""
    await FallingEdge(dut.clk)
    await Timer(5, unit="ns")
    dut.ui_in.value = x
    await RisingEdge(dut.clk)
    await Timer(5, unit="ns")


@cocotb.test()
async def test_target_sbox(dut):
    """Side-channel target (v7): the key in src/sp_secret.vh matches the published commitment; with the target
    enabled (chain bit 60) R takes {S(in[7:4] ^ K[7:4]), S(in[3:0] ^ K[3:0])} at every rising clock edge, for all 256
    inputs and then random ones, and only at the rising edge (it does not follow ui_in in between).  Every level:
    RTL (behavioural table), cell models and gate level (the hand-instantiated S-box cells)."""
    h, _ = await start(dut)
    c = Chk(dut, "target S-boxes")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no side-channel target, nothing to check")
        c.done()
        return
    key = secret_key()
    c.secret("the key in src/sp_secret.vh matches the published commitment (docs/REGISTERS.md section 8)",
             key_matches_commitment(key))
    c.secret("R is 0 after the reset", peek_r(dut) == 0)
    await h.shift_cfg(fld(fld(0, F_BYP, 1, 1), F_TGT, 1, 1))
    rng = random.Random(1)
    seq = list(range(256))
    rng.shuffle(seq)
    seq += [rng.randrange(256) for _ in range(200)]
    wrong = unknown = early = 0
    prev = peek_r(dut)
    for x in seq:
        await FallingEdge(dut.clk)
        await Timer(5, unit="ns")
        dut.ui_in.value = x
        await Timer(10, unit="ns")
        early += peek_r(dut) != prev          # a register: no change until the rising edge
        await RisingEdge(dut.clk)
        await Timer(5, unit="ns")
        r = peek_r(dut)
        if r is None:
            unknown += 1
        elif r != target_r(x, key):
            wrong += 1
        prev = r
    c.eq(f"R unknown after a rising edge (of {len(seq)})", unknown, 0)
    c.eq(f"R different from S(in ^ K) after a rising edge (of {len(seq)} inputs, all 256 included)", wrong, 0)
    c.eq(f"R changed while ui_in changed between edges (of {len(seq)})", early, 0)
    await h.shift_cfg(0)
    c.done()


@cocotb.test()
async def test_target_hold(dut):
    """Side-channel target: with chain bit 60 = 0 the target's clock is gated off and R holds whatever ui_in does;
    while the chain shifts it also holds with bit 60 = 1 (the core stops it, so a reconfiguration is quiet); enabled
    again it follows S(in ^ K)."""
    h, _ = await start(dut)
    c = Chk(dut, "target hold")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no side-channel target, nothing to check")
        c.done()
        return
    key = secret_key()
    rng = random.Random(2)
    on = fld(fld(0, F_BYP, 1, 1), F_TGT, 1, 1)
    await h.shift_cfg(on)
    for _ in range(40):
        await target_step(dut, rng.randrange(256))
    await h.shift_cfg(fld(0, F_BYP, 1, 1))
    r0 = peek_r(dut)
    c.secret("R known after the target was disabled", r0 is not None)
    changed = 0
    for _ in range(150):
        await target_step(dut, rng.randrange(256))
        changed += peek_r(dut) != r0
    c.eq("R changed while the target was disabled (clocks of 150)", changed, 0)
    await h.shift_cfg(on, keep_shift=True)        # bit 60 = 1, CFG_SHIFT still 1: the chain keeps shifting
    r1 = peek_r(dut)
    changed = 0
    for _ in range(20):
        await target_step(dut, rng.randrange(256))
        changed += peek_r(dut) != r1
    c.eq("R changed while the chain shifted with bit 60 = 1 (clocks of 20)", changed, 0)
    h.uio &= ~0x3
    dut.uio_in.value = h.uio
    await h.shift_cfg(on)
    wrong = 0
    for _ in range(30):
        x = rng.randrange(256)
        await target_step(dut, x)
        wrong += peek_r(dut) != target_r(x, key)
    c.eq("enabled again: R different from S(in ^ K) (clocks of 30)", wrong, 0)
    await h.shift_cfg(0)
    c.done()


@cocotb.test()
async def test_target_amplifier(dut):
    """Leak amplifier (chain bit 54), seen at the eight and2_4 outputs: off, every wire stays 0 while R changes; on,
    wire i carries R bit i after every edge (a swapped, missing, stuck or inverted wire shows); on with the target
    stopped, the wires hold R; off again, 0.  Its enable alone is also in test_enable_map and the reset tests."""
    h, _ = await start(dut)
    c = Chk(dut, "leak amplifier")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no side-channel target, nothing to check")
        c.done()
        return
    rng = random.Random(4)
    base = fld(0, F_BYP, 1, 1)

    async def steps(word, n, ok):
        await h.shift_cfg(word)
        bad = changes = 0
        prev = peek_r(dut)
        for _ in range(n):
            await target_step(dut, rng.randrange(256))
            r, a = peek_r(dut), v(dut.u_peek.aw)
            bad += not ok(r, a)
            changes += r != prev
            prev = r
        return bad, changes
    bad, ch = await steps(base | (1 << F_TGT), 60, lambda r, a: a == 0)
    c.eq("target on, amplifier off: wires 0 (violations in 60 clocks)", bad, 0)
    c.true("target on, amplifier off: R changed meanwhile", ch >= 45, f"{ch} of 60 clocks")
    bad, ch = await steps(base | (1 << F_TGT) | (1 << F_AMP), 60, lambda r, a: r is not None and a == r)
    c.eq("target and amplifier on: wire i = R bit i (violations in 60 clocks)", bad, 0)
    c.true("target and amplifier on: R changed meanwhile", ch >= 45, f"{ch} of 60 clocks")
    bad, ch = await steps(base | (1 << F_AMP), 30, lambda r, a: r is not None and a == r)
    c.eq("amplifier on, target off: wires hold R (violations in 30 clocks)", bad, 0)
    c.eq("amplifier on, target off: R did not change (clocks of 30)", ch, 0)
    bad, _ = await steps(base, 20, lambda r, a: a == 0)
    c.eq("both off: wires 0 (violations in 20 clocks)", bad, 0)
    c.done()


@cocotb.test()
async def test_target_no_leak(dut):
    """No function of R reaches a pin.  The same input sequence (ui_in random every clock, so every read address and
    bit select; the gate pin toggling with counters A and B on the board clock / 2; the delay line running; RAW_SEL
    = 0) is run from a fresh reset with target and amplifier enabled and disabled, without and with DL_HOLD = 2.
    Every output pin (uo_out, uio_out, uio_oe), sampled three times per clock, must be identical between enabled and
    disabled, while R changed in nearly every clock of the enabled runs and never in the disabled ones.  This covers
    every logic path from R to the pins (RTL and gate level); the supply side channel, the experiment itself, is not
    modelled."""
    h, _ = await start(dut)
    c = Chk(dut, "target no leak")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no side-channel target, nothing to check")
        c.done()
        return
    rng = random.Random(3)
    seq = [rng.randrange(256) for _ in range(300)]
    base = fld(fld(fld(fld(0, F_BYP, 1, 1), F_SELA, 5, 1), F_SELB, 5, 1), F_DLEN, 1, 1)

    def pins():
        return str(dut.uo_out.value), str(dut.uio_out.value), str(dut.uio_oe.value)

    async def run(on, hold):
        await FallingEdge(dut.clk)
        dut.rst_n.value = 0
        dut.ui_in.value = 0
        h.uio = 0
        dut.uio_in.value = 0
        await ClockCycles(dut.clk, 70)
        await Timer(5, unit="ns")
        dut.rst_n.value = 1
        await ClockCycles(dut.clk, 3)
        await h.shift_cfg(base | (on << F_TGT) | (on << F_AMP) | (hold << F_HOLD))
        smp, nch, prev = [], 0, peek_r(dut)
        for k, x in enumerate(seq):
            await FallingEdge(dut.clk)
            await Timer(3, unit="ns")
            dut.ui_in.value = x
            h.set_uio(2, (k // 23) & 1)
            await Timer(4, unit="ns")
            smp.append(pins())
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")
            smp.append(pins())
            await Timer(11, unit="ns")
            smp.append(pins())
            r = peek_r(dut)
            nch += r != prev
            prev = r
        return smp, nch
    for hold in (0, 2):
        s_on, n_on = await run(1, hold)
        s_off, n_off = await run(0, hold)
        diff = sum(a != b for a, b in zip(s_on, s_off))
        c.eq(f"DL_HOLD {hold}: pin samples that differ between target enabled and disabled (of {len(s_on)})", diff, 0)
        c.true(f"DL_HOLD {hold}: R changed in the enabled run", n_on >= len(seq) * 3 // 4, f"{n_on} of {len(seq)} clocks")
        c.eq(f"DL_HOLD {hold}: R changed in the disabled run (clocks)", n_off, 0)
    h.set_uio(2, 0)
    await h.shift_cfg(0)
    c.done()


@cocotb.test()
async def test_dl_hold(dut):
    """DL_HOLD (v7, chain bits 62:61): 1, 2, 3 put delay-line tap byte 7, 8, 9 on uo_out whatever RADDR (ui_in[4:0])
    is, with the RAW pin (RAW_SEL = 0) carrying bit RBIT of that byte; 0 leaves the address to RADDR; while the chain
    shifts the address is RADDR again, so the read-back works.  RTL: with the 18-cell pre-delay the behavioural line
    reaches taps 0-14, so byte 8 differs from bytes 7 and 9 and the held byte is identified (bytes 7 and 9 carry the
    same two patterns, a clock apart).  Gate level and cell models: unit delays, every tap reached, the three bytes
    alike: only the hold itself is checked.  In a build without DL_HOLD (the top's SP_HOLD = 0, the submitted v7
    build) the test checks instead that chain bits 61 and 62 have no effect on the read address."""
    h, _ = await start(dut)
    c = Chk(dut, "DL_HOLD")
    if await co_present(h):
        dut._log.warning("SP_CHAOS_ODD build: no DL_HOLD, nothing to check")
        c.done()
        return
    if not HOLD:
        # not built (the top's SP_HOLD = 0): bits 61 and 62 must have no effect on the read address
        dut._log.warning("DL_HOLD not built (SP_HOLD = 0): checked that chain bits 61 and 62 have no effect")
        for hv in (1, 2, 3):
            await h.shift_cfg(fld(fld(0, F_BYP, 1, 1), F_HOLD, 2, hv))
            c.eq(f"bits 62:61 = {hv}: RADDR 0 still reads the identity", await h.rd(R_ID), 0x53)
            c.eq(f"bits 62:61 = {hv}: RADDR 1 still reads the version", (await h.rd(R_VER) or 0) & 0xF0, VER_BASE)
        await h.shift_cfg(0)
        c.done()
        return
    base = fld(fld(fld(0, F_BYP, 1, 1), F_DLEN, 1, 1), F_DLHI, 1, 1)
    await h.shift_cfg(base)
    await ClockCycles(dut.clk, 4)
    ref = {}
    for a in (7, 8, 9):                       # without the hold: each byte on two consecutive clocks
        vals = set()
        for _ in range(2):
            await RisingEdge(dut.clk)
            await Timer(15, unit="ns")
            dut.ui_in.value = a
            await Timer(5, unit="ns")
            vals.add(v(dut.uo_out))
        ref[a] = vals

    async def sweep():
        """within one clock: uo_out for all 32 RADDR (RBIT varied) and the RAW pin against bit RBIT"""
        await RisingEdge(dut.clk)
        await Timer(2, unit="ns")
        seen, rawbad = set(), 0
        for a in range(32):
            rb = (a * 5) % 8
            dut.ui_in.value = (rb << 5) | a
            await Timer(1, unit="ns")
            b, r = v(dut.uo_out), v(dut.uio_out)
            seen.add(b)
            rawbad += b is None or r is None or (r >> 7) != ((b >> rb) & 1)
        return seen, rawbad
    for hv in (1, 2, 3):
        await h.shift_cfg(fld(base, F_HOLD, 2, hv))
        await ClockCycles(dut.clk, 4)
        seen, rawbad = set(), 0
        for _ in range(2):
            s, rb = await sweep()
            c.eq(f"DL_HOLD {hv}: one value on uo_out for all 32 RADDR within a clock", len(s), 1)
            seen |= s
            rawbad += rb
        c.eq(f"DL_HOLD {hv}: RAW pin = bit RBIT of the held byte (mismatches)", rawbad, 0)
        if not STRUCT:
            c.eq(f"DL_HOLD {hv}: the held byte is delay-line byte {6 + hv}", seen, ref[6 + hv])
        else:
            c.true(f"DL_HOLD {hv}: the held byte is a delay-line tap byte", None not in seen
                   and seen <= (ref[7] | ref[8] | ref[9]), f"{seen}")
    rb = await h.shift_cfg(base)
    c.eq("chain read-back with DL_HOLD = 3 in the chain (the hold is off while shifting)", rb, fld(base, F_HOLD, 2, 3))
    c.eq("DL_HOLD 0: RADDR selects again (identity byte)", await h.rd(R_ID), 0x53)
    await h.shift_cfg(0)
    c.done()
