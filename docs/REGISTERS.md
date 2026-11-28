# SXA-1: pin and configuration-chain map (architecture version 3, design version 7)

Version 3 has no registers in the version-1 sense: pins are the direct controls, one serial chain holds the
settings, and one read multiplexer, addressed straight from the input pins, puts any byte on `uo_out`.
Source: `src/sp_core.v`, top `tt_um_kyrylo_nazarevych_sense`. Section numbers refer to `ARCHITECTURE.md` (sections 15,
15a, 18 and 19). Changes against earlier builds are marked **v4** to **v7**.

**v7 (owner's decision, `ARCHITECTURE.md` section 19; DL_HOLD below is an option, not in the submitted build):**

- **Rings 14 and 15 are removed** (the third and fourth plain inverter rings; rings 0 and 1 stay the identical
  inverter twin). Counter codes 16 and 17 count 0; chain bits 33 and 34 have no effect. All other codes, chain bits
  and read addresses are where they were, so a v6 host program works for everything that remains.
- **Ageing pair 2/3 is removed** (one stressed ring and its resting twin stay: ageing rings 0 and 1, codes 18 and
  19, bits 35 and 36). The owner's first choice was to keep both pairs if the layout stayed at or below 84 %
  utilisation; with both pairs it reached 85.1 %, so the second pair went (`ARCHITECTURE.md` section 19). Codes 20 and
  21 count 0; chain bits 37 and 38 have no effect.
- **Side-channel target** for a key-recovery experiment (section 8): two PRESENT S-boxes into an 8-bit register R
  that is never observable; enable on chain bit 60, a switchable **leak amplifier** on bit 54.
- **DL_HOLD** (chain bits 62:61, section 8) is in the source but **not in the submitted build** (define `SP_HOLD`,
  default 0): it would hold the read byte at a delay-line tap byte so the host could stream the taps while `ui_in`
  carries the target's input, but with it the layout reached 84.65 % utilisation. In the submitted build bits 61 and
  62 have no effect.
- The version byte reads **0x74** (0x7C in the fallback build), so a host can tell v7 from v6 (0x64 / 0x6C).

**v6 (owner's decision, `ARCHITECTURE.md` section 18):**

- **Counter C and the bit-statistics mode are removed.** The host or FPGA knows the gate length and counts 1s and
  transitions from the RAW pin itself. Counters A and B, the board clock / 2 source, their gate synchronisers and
  the beat flop stay. Status bit 1 is now the gate as **counter A's** synchroniser sees it (section 3).
- **64 leaky nodes** (16 per variant, was 12), all written together from the one write pin as before.
- **GHz counter-limit probe:** four short rings of 3, 5, 7 and 9 stages, each with a divide-by-16 ripple divider,
  on counter sources 27-30; enables on chain bits 56-59 (section 7).
- **New read map** (section 3): delay-line taps at 7-9, leaky nodes at 10-17; latches and everything else unchanged.
  The version byte reads **0x64** (0x6C in the fallback build), so a host can tell the v6 map from v5 (0x34 / 0x3C).

**v5 (lead's decision): the chaotic network and the oddities (fighting drivers, threshold-biased inverter, coupled
ring pair X / Y) are not built in** (they come back only with the define `SP_CHAOS_ODD`, which in v6 also leaves the
counter-limit probe out, because the oddities' chain bits 56-62 include the probe enables). Counter sources 23-25
count 0 and read address 23 reads 0. The Galois ring stays. The only nets with two enabled drivers are the 12
quiet heaters.

## 1. Pins

| Pin | Dir | Name | Use |
|---|---|---|---|
| `ui_in[4:0]` | in | RADDR | Read byte address (table 3); the byte appears on `uo_out` combinationally |
| `ui_in[7:5]` | in | RBIT | Bit of the read byte that goes to the RAW pin when RAW_SEL = 0 |
| `ui_in[7:0]` | in | (v7) | Also the input byte of the side-channel target (section 8) |
| `uio[0]` | in | CFG_DIN | Chain data in |
| `uio[1]` | in | CFG_SHIFT | Chain shift enable: the chain shifts on every rising board-clock edge while it is 1 |
| `uio[2]` | in | GATE | Counters A and B count while it is 1 |
| `uio[3]` | in | LEAK_WE | Leaky-node write: all writers drive LEAK_VAL while it is 1; the nodes float when it falls |
| `uio[4]` | in | LAT_ARM | Latch control (section 6 below) |
| `uio[5]` | out | DIV_A | Counter A bit 4 + DIV_A (divide by 32 to 4096) |
| `uio[6]` | out | DIV_B | Counter B bit 4 + DIV_B |
| `uio[7]` | out | RAW | RAW_SEL: 0 read-byte bit RBIT, 1 beat flop (retimed to clk), 2 glitch flag, 3 low |
| `uo_out[7:0]` | out | DATA | Read byte |
| `clk`, `rst_n` | in | | Board clock; reset (see section 2) |

`uio_oe` = 0xE0 (uio[7:5] outputs, uio[4:0] inputs). Unused outputs: none left; `uio_out[4:0]` = 0.
No undivided oscillator reaches a pin: counter A and B bytes read 0 while GATE = 1 (their low bits toggle at the
oscillator rate), the divided outputs start at divide-by-32, and the beat flop is retimed to the board clock.
**v6:** a probe source is already divided by 16 before the counter, so on the DIV pins it is divided by 512 or more.

## 2. Configuration chain

63 plain flops, `cfg[0]` next to CFG_DIN, `cfg[62]` = chain output. The chain output is bit 0 of the status byte
(read address 2): with RADDR = 2 it is on `uo_out[0]`.

- **Shift:** set CFG_DIN, hold CFG_SHIFT = 1, give one rising clock edge per bit. The clock is gated by a
  library clock-gate cell, so CFG_SHIFT must be stable while `clk` is low before the edge (change it while
  `clk` is high, or with a stepped clock). Shift `cfg[62]` first and `cfg[0]` last: 63 edges.
- **Read-back:** before each shift edge `uo_out[0]` shows the bit that leaves the chain, so shifting a new word
  reads the old word out, `cfg[62]` first.
- **While shifting** every structure sees the bits passing by and may switch on and off (accepted, section 15
  rule 2); rings (v6: the probe rings too), noisy heaters, chaotic network and threshold inverter are stopped by the
  forced bypass, quiet heaters, fighting drivers and the ring-pair coupling are not.
- **v4 correction: shifting is not harmless for leaky nodes and latches.** The leaky-node value and flip bits
  (44, 45) pass by while shifting: during a hold measurement with LEAK_FLIP = 1 the writers' data input follows them,
  so a shift disturbs the measurement (the writers are off, but their data input is what the off-state leakage pulls
  towards). With the latch arm pin high, the force bits (46, 47) passing by force the latches. Safe order: shift the
  configuration first; then write the leaky nodes (LEAK_WE pulse) or arm and release the latches; do not shift again
  until the leaky-node measurement is finished and the latches are read; keep LAT_ARM low while shifting.
- **Reset:** while `rst_n` = 0 the clock gate is open and zeros are shifted in. Hold `rst_n` low for at least 63
  board-clock cycles (or shift 63 zeros) to clear the whole chain.
- **v4: what the reset guarantees without a clock.** While `rst_n` = 0 every enable is forced off whatever the
  chain holds: heaters, fighting drivers, rings, ageing rings, long-wire victim, coupled rings and coupling,
  threshold inverter, chaotic network, Galois ring, **v6:** the four probe rings (and the bypass is forced), **v7:**
  the side-channel target and its leak amplifier. The chain flops of everything that draws steady or large current -
  bits 39-43 (heater groups), 54 (**v7:** leak amplifier), 55 (Galois ring) and 56-62 (**v6:** probe enables 56-59;
  **v7:** target 60) - are reset-type flops cleared at once by `rst_n`, with or without a clock and
  however short the reset. The other chain bits are cleared only by shifting (63 clocks of reset), so after a short
  reset they still hold old values: shift a word in before relying on them.
- **v4: counters and flops.** Counters A and B, their gate synchronisers, the beat flop and its retiming flops,
  the leaky-node write synchroniser, (**v6**) the 16 probe divider flops and (**v7**) the target's register R are
  cleared asynchronously by `rst_n`.
- **v7:** the side-channel target is also stopped while CFG_SHIFT = 1 (R holds).

| cfg bits | Field | Meaning |
|---|---|---|
| 0 | BYP | 1: ring bypass. Every ring's loop is opened and driven by the board clock / 2; noisy heaters, chaotic network and threshold inverter stopped. For gate-level simulation and the path self-check. **v6:** a probe ring passes the board clock / 2 in bypass only while its own enable is on (section 7) |
| 5:1 | SEL_A | Counter A source (table 4) |
| 10:6 | SEL_B | Counter B source (table 4) |
| 13:11 | DIV_A | DIV_A pin = counter A bit 4 + DIV_A |
| 16:14 | DIV_B | DIV_B pin = counter B bit 4 + DIV_B |
| 18:17 | RAW_SEL | RAW pin source (table 1) |
| 34:19 | RING_EN | Ring r enable = bit 19 + r (ring list in `sp_core.v`). **v7:** rings 14 and 15 are removed: bits 33 and 34 have no effect |
| 38:35 | AGE_EN | Ageing rings 0-3 enable (pairs 0/1 and 2/3: stress one, rest its twin). **v7:** pair 2/3 is removed: bits 37 and 38 have no effect |
| 41:39 | QH_GRP | Quiet heater groups: bit 39 units 0-3 (near the thermometer rings), 40 units 4-7 (mid), 41 units 8-11 (far) |
| 43:42 | NH_GRP | Noisy heater groups: bit 42 units 0-3, 43 units 4-7 |
| 44 | LEAK_VAL | Value written into the leaky nodes |
| 45 | LEAK_FLIP | 0: after the write the writers' data input stays at LEAK_VAL (node should never flip); 1: it goes to the opposite value (node drifts to a flip). **v4:** the data changes 1 to 2 board clocks after LEAK_WE falls (the write-enable is synchronised to the clock by two flops), so it never changes while a writer may still be on; with the clock stopped it does not change until the clock runs again |
| 46 | LAT_FRC | Latch arm pin forces instead of arming |
| 47 | LAT_VAL | Forced latch value |
| 48 | DL_EN | Delay-line launch flop toggles every clock; 0 also clears the glitch flag |
| 49 | DL_HI | Pre-delay tap after 18 cells (1) or 12 cells (0) |
| 50 | DL_FALL | Capture on the falling clock edge |
| 51 | LW_EN | Long-wire victim ring enable |
| 53:52 | AG_MODE | Aggressor level for the long-wire pair and leaky variant 3: 0 low, 1 high, 2 clk/2, 3 inverted clk/2 |
| 54 | AMP_EN | **v7:** leak amplifier of the side-channel target (section 8). Asynchronously reset, forced off while `rst_n` = 0. (Chaotic network enable with `SP_CHAOS_ODD`) |
| 55 | GARO_EN | Galois ring enable |
| 59:56 | PRB_EN | **v6:** counter-limit probe k enable = bit 56 + k (k = 0, 1, 2, 3: rings of 3, 5, 7, 9 stages). Asynchronously reset, forced off while `rst_n` = 0 |
| 60 | TGT_EN | **v7:** side-channel target enable (section 8): R is clocked on every rising board-clock edge while it is 1; 0: R holds and nothing in the target switches. Asynchronously reset, forced off while `rst_n` = 0 and while CFG_SHIFT = 1 |
| 62:61 | - | No effect in the submitted build. (**v7** option DL_HOLD, built only with `SP_HOLD=1`: 1, 2, 3 hold the read byte at delay-line tap byte 7, 8, 9 whatever RADDR is, inactive while CFG_SHIFT = 1; section 8) |

With `SP_CHAOS_ODD` (not submitted) bits 54 and 56-62 are the chaotic network and the oddities of v4 (56 fighting-driver
enable, 57 driver A data, 58 driver B data, 59 threshold inverter enable, 60 coupled ring X, 61 ring Y, 62 coupling
on); that build has neither the probe nor the target.

The chain is the same 63 bits in every phase; bits of absent blocks have no effect.

## 3. Read addresses (RADDR = `ui_in[4:0]`), v6 map (unchanged in v7)

**v7:** nothing of the side-channel target is in this map.

| Addr | Byte |
|---|---|
| 0 | Identity 0x53 |
| 1 | Version 0x70 + phase (**0x74** for the submitted design; v6: 0x60 + phase, v5: 0x30 + phase); + 0x08 in the fallback build without two-driver nets (`SP_NO_MULTIDRIVE`; it removes only the 12 quiet heaters): 0x7C |
| 2 | Status: [0] chain output, [1] **v6:** the gate as counter A's synchroniser sees it (v5: counter C's), [2] glitch flag, [3] beat flop (retimed by two flops), [4] delay-line launch value of the last capture (cq) |
| 3, 4 | Counter A bits 7:0, 15:8 (0 while GATE = 1) |
| 5, 6 | Counter B (0 while GATE = 1) |
| 7, 8, 9 | Delay-line taps 0-7, 8-15, 16-23, raw (see below) (v5: 9-11) |
| 10-17 | Leaky nodes: node k of variant v is bit n % 8 of byte 10 + n / 8, n = 16 v + k, so variant v fills bytes 10 + 2v and 11 + 2v (variants: 0 plain, 1 high-threshold reader, 2 low-threshold reader, 3 beside the aggressor) (v5: 12-17, n = 12 v + k) |
| 18-21 | Static latches 0-31 |
| 22 | Oscillating-release latches 0-7 |
| 23 | [0] fighting-driver net as read, [1] threshold-biased inverter (not built in v5 / v6: reads 0) |
| 24-31 | 0 |

Absent blocks read 0. **Counters** are 16-bit and free-running, cleared to 0 by `rst_n`. Read before and after a
gate and take the difference modulo 65,536 (one short gate first for the coarse value if a long gate may exceed
65,535 counts). **v6:** there is no counter of the board clock any more; the host times the gate itself (its own
clock count, or a count of the board clock on counter A or B, source 1 = clock / 2).

Each counter takes GATE into its own clock domain with two flops; the count is that of a window shifted by two
source edges at both ends, so it is exact for the window. A counter stops two edges **of its own source** after GATE
falls: read it after that. **v6:** status bit 1 shows counter A's synchronised gate, so when it reads 0 after GATE
fell, counter A has stopped and can be read; this works with the board clock stopped too (quiet mode). It does not
move while counter A has no running source (source 0, or a ring that is off). For a slow source on counter B (for
example a probe in bypass, one edge per 32 clocks) wait at least two of its periods.

**Delay-line taps** are raw: tap i is inverted i + 1 times, so a reached tap reads cq XOR ((i + 1) AND 1) and an
unreached one the opposite; the edge is where the alternation breaks. In stream mode the host simply keeps RADDR
on 7, 8 or 9: a new sample every clock (it inverts from clock to clock as the
launch flop toggles). The edge lies in the taps only when the capture comes about 5 to 16 ns after the rising edge
(pre-delay plus taps; typical corner 6.7-11.2 ns; ESTIMATED from the liberty delays and the simulated corner spread):
in practice DL_FALL = 1 with the clock's high time set to that. The glitch
flag (sticky) is set when the edge misses tap 12 in some clock.

## 4. Counter sources (SEL_A, SEL_B)

| Code | Source |
|---|---|
| 0 | none (0) |
| 1 | board clock / 2 (a flop toggling on the falling clock edge): exact known count = gate cycles / 2 |
| 2-15 | rings 0-13 (2 = reference A, 3 = reference B, 4 = NAND4 ring, 5 = self-timed, ...; list in `sp_core.v`); ring 11 (code 13) is 10 stages of `inv_1`, each loaded by the input of one extra `inv_8` (about 20 fF) |
| 16, 17 | **v7:** none (rings 14 and 15 removed): count 0 |
| 18, 19 | ageing rings 0, 1 (the pair that stays) |
| 20, 21 | **v7:** none (ageing pair 2/3 removed): count 0 |
| 22 | long-wire victim ring (24 stages after the head) |
| 23, 24 | coupled ring pair X, Y (not built in v5 / v6: count 0) |
| 25 | chaotic network (not built in v5 / v6: counts 0) |
| 26 | Galois ring oscillator |
| 27-30 | **v6:** counter-limit probe 0-3 (rings of 3, 5, 7, 9 stages), each divided by 16 (section 7) |
| 31 | none (**v6**; v5: bit-statistics mode on SEL_B, board clock / 2 on SEL_A) |

**Beat flop:** samples channel A's source on rising edges of channel B's source; RAW_SEL = 1 shows it (retimed).
**v6:** the on-chip bit statistics are gone; with the beat flop on the RAW pin (RAW_SEL = 1) the host counts 1s and
0-to-1 transitions itself, one sample per board clock.

**Expected ring frequencies (v4)** from the circuit-simulation stage delays (`scripts/ring_freq.py`,
`results/ring_freq_v4.txt`; typical corner, no layout): 241 to 588 MHz, all below 600 MHz; at the fast corner
(1.45 x) the smallest divided output (/ 32) stays at or below about 27 MHz, under the 33 MHz pad limit.

## 5. Leaky nodes

Set LEAK_VAL and LEAK_FLIP in the chain, pulse LEAK_WE (all 64 nodes written together), then read the bytes 10-17 or
put one node on the RAW pin (RAW_SEL = 0, RADDR = its byte, RBIT = its bit) and time the flip on the host.
**v6:** each group of 8 nodes (one read byte) has its own write-enable buffer (`buf_2`) and data inverter (`inv_2`).

## 6. Latches

| LAT_ARM | LAT_FRC | Effect |
|---|---|---|
| 1 | 0 | armed: both outputs of every cell held at 1 |
| 1 | 1 | Q forced to LAT_VAL |
| 0 | x | hold; the falling edge of LAT_ARM after arming releases every cell (static and oscillating) |

Each cell is two `nand3_1`: one input is a release net shared by both sides of the cell (one `buf_4` per 8 cells),
one is the force input of that side, one the other side's output. The release therefore reaches both sides of a cell
at the same instant.

Read at least two clocks after the release. A reconfiguration between release and read is safe only with LAT_ARM low
(see section 2).

## 7. Counter-limit probe (v6)

Four rings, each followed by a ripple divider of four toggle flops (divide by 16) whose output is a counter source:

| Probe | Stages | Enable (cfg bit) | Source code | Expected ring frequency, typical 25 °C 1.8 V (ESTIMATED) |
|---|---|---|---|---|
| 0 | 3 | 56 | 27 | about 2.8 GHz (3.7 GHz without wiring) |
| 1 | 5 | 57 | 28 | about 1.9 GHz (2.4 GHz) |
| 2 | 7 | 58 | 29 | about 1.4 GHz (1.7 GHz) |
| 3 | 9 | 59 | 30 | about 1.06 GHz (1.36 GHz) |

- Ring: an enable NAND (`nand2_2`, stage 1), a bypass NAND (`nand2_2`, stage 2) and `inv_2` stages; the first divider
  flop (`dfrtp_2`, the flop counters A and B are built from) is clocked straight from the ring's last node and is the
  device under test. Frequencies per corner, temperature and supply: `results/probe_freq_v6.txt`
  (`scripts/probe_freq.py`); the simulated toggle-flop limit is 2.7 GHz typical, 1.65 GHz slow corner at 1.8 V.
- **Use:** enable one probe, select its code on counter A (the board clock / 2 on counter B gives the gate length if
  wanted), gate, read. Where a probe divides correctly, count x 16 / gate time is its ring frequency. The 7- and
  9-stage probes are expected to divide correctly everywhere and give the stage delay; extrapolated to 5 and 3
  stages, they say what the faster probes should count. Where a probe's count falls off that line, its first flop
  has stopped dividing correctly. Whether and where that happens, and how it moves with temperature and supply, is
  the experiment; the rest of the read-out does not depend on the probes.
- **Bypass (BYP = 1):** a probe with its enable on passes the board clock / 2, so its source counts gate / 32; with
  its enable off it is static. (The other rings pass the clock in bypass whatever their enable.) This lets a
  gate-level test tell the four probes apart.
- **Divided outputs:** at most about 6.1 GHz at the fast corner (3-stage ring, cold, 1.95 V, without wiring), so at
  most about 380 MHz into counter A or B and 11.9 MHz on a DIV pin at its smallest setting (pad limit 33 MHz).
- A running probe draws a few tenths of a milliampere and switches at GHz rates: like a small noisy heater. Run one
  at a time and keep them off during sensitive measurements.

## 8. Side-channel target and DL_HOLD (v7)

A known cryptographic target for a key-recovery (side-channel) experiment: can the chip's own delay-line sampler, an
outside near-field probe or a supply shunt see enough of its switching current to recover an 8-bit key?

**Function.** On every rising board-clock edge while TGT_EN (chain bit 60) = 1:

    R <= { S(ui_in[7:4] ^ K[7:4]), S(ui_in[3:0] ^ K[3:0]) }

S is the 4-bit PRESENT S-box (S(0..F) = C 5 6 B 9 0 A D 3 E F 8 4 7 1 2), K the 8-bit key, R an 8-bit register of
reset-type flops (0 after reset). The host sets `ui_in`; that the same pins also choose the read byte does not
matter to the target. TGT_EN = 0 gates R's clock off: R holds, nothing in the target switches, it adds no noise to
other experiments. TGT_EN is forced off while `rst_n` = 0 and while CFG_SHIFT = 1.

**Rules.**

- **R is never observable**, on any pin or through the read multiplexer, not as parity or any other function of it:
  anything observable would make the key trivially computable and destroy the experiment. The target module has no
  output port; the structural check of every layout (`scripts/netcheck.py`) confirms in the laid-out netlist that R,
  the S-box nets and the amplifier wires reach nothing but the target's own cells and dummy loads, and the cocotb
  test `test_target_no_leak` confirms that every output pin is identical with the target on and off for the same
  input sequence (RTL and gate level). The only channel is the physical one under study: supply current, supply
  dip, electromagnetic field.
- **The key is in the public source** (`src/sp_secret.vh`, whose first line says not to open it until the
  key-recovery experiment is done) **and is secret only by agreement.** No document, test log, result file or commit
  message gives its value; the tests read it from that file at run time and print only counts.
- **Commitment.** SHA-256 of the string `sxa1-key:` followed by the key as two lowercase hex digits:

      eb8805df4707798d214571102c3410598a47f1a1c0e488f8c8cb050f04c52145

  After the experiment, `sxa1-key:` + the recovered key must hash to this. (With only 256 possible keys this proves
  which key was used; it does not hide it from anyone who tries all 256: the secrecy is by agreement.) The cocotb test
  and the structural signature check the key in the source and the key wired in the netlist against it, printing
  only match or mismatch.

**Structure** (hand-instantiated cells, protected `pk_` names so the flow neither removes, resizes nor buffers them;
checked by the structural signature): a key stage of eight `xor2_1` whose second inputs are tied to 1 or 0 by the
key bits (the same cells for every key); two S-boxes of 13 cells each (9 XOR / XNOR, 2 NAND2, 2 NOR2; the signature
evaluates both networks for all 16 inputs); R as eight `dfrtp_1` on their own clock gate (`dlclkp_1`); 588 µm² in
all (synthesis).

**Leak amplifier** (AMP_EN, chain bit 54; off after reset): each R bit also drives an `and2_4` (R & AMP_EN) into a
long dummy wire that ends in an `inv_2` whose output goes nowhere. The eight dummy loads are placed about 110 µm from
the drivers, so each amplifier wire runs across much of the tile (lengths and extracted capacitance: `results/layout_v7.txt`). With AMP_EN = 0 the drivers' outputs
stay 0 and only R and the drivers' input pins switch (plain leakage); with AMP_EN = 1 every R bit that changes also
charges or discharges its long wire. Comparing the two is part of the experiment.

**The read address and self-listening.** Streaming the delay-line taps needs RADDR (= `ui_in[4:0]`) at 7, 8 or 9.
While it streams, the target's low input nibble is therefore fixed (7 = 0111, 8 = 1000 or 9 = 1001: no switching to
learn the low key nibble from) and the high nibble sees only `ui_in[7:5]` with bit 4 = 0 (8 values). The chip can
listen to itself for the **high key nibble**; the low nibble needs an outside probe or a supply shunt, where `ui_in`
is free (`host/cpa_sim.py --mode raddr8` simulates the streaming case). The option **DL_HOLD** (define `SP_HOLD=1`,
chain bits 62:61) removes this limit: 1, 2, 3 hold the read byte at tap byte 7, 8, 9 whatever RADDR is (inactive while
CFG_SHIFT = 1, so the read-back works), and with DL_EN = 0 it also keeps `uo_out` static during probe or shunt
measurements. It is tested (cocotb `test_dl_hold`, faults T11 / T12) but **not in the submitted build**: with it the
layout reached 84.65 % utilisation, against 84.46 % without it (`ARCHITECTURE.md` section 19).

**Recommended settings for self-listening** (the delay line sees the supply dip caused by R; reasoning in
`ARCHITECTURE.md` section 19): BYP = 1 (rings off), TGT_EN = 1, AMP_EN as wanted, DL_EN = 1, **DL_FALL = 1** (capture
on the falling edge; a rising-edge capture comes a full period after the launch, long after the edge has passed all
taps at any board clock rate), DL_HI and the clock's high time chosen so that the edge lands in the streamed tap
byte (about 6.7-8.0 ns after the rising edge with DL_HI = 0, 9.9-11.2 ns with DL_HI = 1, typical corner, ESTIMATED),
RADDR = that byte with `ui_in[7:5]` random (the high-nibble attack), RAW_SEL = 3 (RAW pin quiet). Change `ui_in`
while the clock is low, so that only R's clocked switching (and the amplifier's) falls inside the sampler's window.
How to run the experiment and analyse it: `docs/info.md` and `host/cpa_sim.py`.
