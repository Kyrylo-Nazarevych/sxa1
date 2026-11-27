# tile-sense: pin and configuration-chain map (architecture version 3, submission build v5)

Version 3 has no registers in the version-1 sense: pins are the direct controls, one serial chain holds the
settings, and one read multiplexer, addressed straight from the input pins, puts any byte on `uo_out`.
Source: `src/sp_core.v`, top `tt_um_kyrylo_nazarevych_sense`. Section numbers refer to `ARCHITECTURE.md` (sections 15 and
15a). Changes of the submission build against the as-built version 3 are marked **v4** and **v5**.

**v5 (lead's decision): the chaotic network and the oddities (fighting drivers, threshold-biased inverter, coupled
ring pair X / Y) are not built in** (they come back only with the define `SP_CHAOS_ODD`). Their chain bits (54,
56-62) have no effect, counter sources 23-25 count 0 and read address 23 reads 0. The Galois ring and the
statistics mode stay. The only nets with two enabled drivers are the 12 quiet heaters.

## 1. Pins

| Pin | Dir | Name | Use |
|---|---|---|---|
| `ui_in[4:0]` | in | RADDR | Read byte address (table 3); the byte appears on `uo_out` combinationally |
| `ui_in[7:5]` | in | RBIT | Bit of the read byte that goes to the RAW pin when RAW_SEL = 0 |
| `uio[0]` | in | CFG_DIN | Chain data in |
| `uio[1]` | in | CFG_SHIFT | Chain shift enable: the chain shifts on every rising board-clock edge while it is 1 |
| `uio[2]` | in | GATE | All three counters count while it is 1 |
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

## 2. Configuration chain

63 plain flops, `cfg[0]` next to CFG_DIN, `cfg[62]` = chain output. The chain output is bit 0 of the status byte
(read address 2): with RADDR = 2 it is on `uo_out[0]`.

- **Shift:** set CFG_DIN, hold CFG_SHIFT = 1, give one rising clock edge per bit. The clock is gated by a
  library clock-gate cell, so CFG_SHIFT must be stable while `clk` is low before the edge (change it while
  `clk` is high, or with a stepped clock). Shift `cfg[62]` first and `cfg[0]` last: 63 edges.
- **Read-back:** before each shift edge `uo_out[0]` shows the bit that leaves the chain, so shifting a new word
  reads the old word out, `cfg[62]` first.
- **While shifting** every structure sees the bits passing by and may switch on and off (accepted, section 15
  rule 2); rings, noisy heaters, chaotic network and threshold inverter are stopped by the forced bypass, quiet
  heaters, fighting drivers and the ring-pair coupling are not.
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
  threshold inverter, chaotic network, Galois ring (and the bypass is forced). The chain flops of everything that
  draws steady or large current - bits 39-43 (heater groups), 54 (chaotic network), 55 (Galois ring) and 56-62
  (oddities) - are reset-type flops cleared at once by `rst_n`, with or without a clock and however short the reset.
  The other chain bits are cleared only by shifting (63 clocks of reset), so after a short reset they still hold old
  values: shift a word in before relying on them.
- **v4: counters and flops.** Counters A, B and C, their gate synchronisers, the beat flop and its retiming flops,
  the statistics sample flops and the leaky-node write synchroniser are cleared asynchronously by `rst_n`.

| cfg bits | Field | Meaning |
|---|---|---|
| 0 | BYP | 1: ring bypass. Every ring's loop is opened and driven by the board clock / 2; noisy heaters, chaotic network and threshold inverter stopped. For gate-level simulation and the path self-check |
| 5:1 | SEL_A | Counter A source (table 4) |
| 10:6 | SEL_B | Counter B source (table 4); 31 = bit-statistics mode |
| 13:11 | DIV_A | DIV_A pin = counter A bit 4 + DIV_A |
| 16:14 | DIV_B | DIV_B pin = counter B bit 4 + DIV_B |
| 18:17 | RAW_SEL | RAW pin source (table 1) |
| 34:19 | RING_EN | Ring r enable = bit 19 + r (ring list in `sp_core.v`) |
| 38:35 | AGE_EN | Ageing rings 0-3 enable (pairs 0/1 and 2/3: stress one, rest its twin) |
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
| 54 | CH_EN | Chaotic network enable (**v5:** not built in, no effect) |
| 55 | GARO_EN | Galois ring enable |
| 62:56 | ODD | (**v5:** not built in, no effect.) Oddities: 56 fighting-driver enable, 57 driver A data, 58 driver B data, 59 threshold inverter enable, 60 coupled ring X, 61 ring Y, 62 coupling on. The coupling (an `einvp_1` from each ring into the other, as strong as the `inv_1` it drives against) is strong, not weak |

The chain is the same 63 bits in every phase; bits of absent blocks have no effect.

## 3. Read addresses (RADDR = `ui_in[4:0]`)

| Addr | Byte |
|---|---|
| 0 | Identity 0x53 |
| 1 | Version 0x30 + phase (0x34 for the submitted design); **v4:** + 0x08 in the fallback build without two-driver nets (`SP_NO_MULTIDRIVE`; in v5 that removes only the 12 quiet heaters) |
| 2 | Status: [0] chain output, [1] gate as seen by counter C (synchronised), [2] glitch flag, [3] beat flop (retimed by two flops, v4), [4] delay-line launch value of the last capture (cq) |
| 3, 4 | Counter A bits 7:0, 15:8 (0 while GATE = 1) |
| 5, 6 | Counter B (0 while GATE = 1) |
| 7, 8 | Counter C |
| 9, 10, 11 | Delay-line taps 0-7, 8-15, 16-23, raw (see below) |
| 12-17 | Leaky nodes: node k of variant v is bit n % 8 of byte 12 + n / 8, n = 12 v + k (variants: 0 plain, 1 high-threshold reader, 2 low-threshold reader, 3 beside the aggressor) |
| 18-21 | Static latches 0-31 |
| 22 | Oscillating-release latches 0-7 |
| 23 | [0] fighting-driver net as read, [1] threshold-biased inverter (**v5:** not built in, reads 0) |
| 24-31 | 0 |

Absent blocks read 0. **Counters** are 16-bit and free-running; **v4:** cleared to 0 by `rst_n`. Read before and
after a gate and take the difference modulo 65,536 (one short gate first for the coarse value if a long gate may
exceed 65,535 counts).
Each counter takes GATE into its own clock domain with two flops; the count is that of a window shifted by two
source edges at both ends, so it is exact for the window. Read the counters a few clocks after GATE falls.
**Delay-line taps** are raw: tap i is inverted i + 1 times, so a reached tap reads cq XOR ((i + 1) AND 1) and an
unreached one the opposite; the edge is where the alternation breaks. In stream mode the host simply keeps RADDR
on 9, 10 or 11: a new sample every clock (it inverts from clock to clock as the launch flop toggles). The glitch
flag (sticky) is set when the edge misses tap 12 in some clock.

## 4. Counter sources (SEL_A, SEL_B)

| Code | Source |
|---|---|
| 0 | none (0) |
| 1 | board clock / 2 (a flop toggling on the falling clock edge): exact known count = gate cycles / 2 |
| 2-17 | rings 0-15 (2 = reference A, 3 = reference B, 4 = NAND4 ring, 5 = self-timed, ...; list in `sp_core.v`); **v4:** ring 11 (code 13) is 10 stages of `inv_1`, each loaded by the input of one extra `inv_8` (about 20 fF) |
| 18-21 | ageing rings 0-3 |
| 22 | long-wire victim ring (**v4:** 24 stages after the head, was 6) |
| 23, 24 | coupled ring pair X, Y (**v4:** 24 stages after the head each, was 6; **v5:** not built in, count 0) |
| 25 | chaotic network (**v5:** not built in, counts 0) |
| 26 | Galois ring oscillator |
| 27-30 | none |
| 31 | on SEL_B: bit-statistics mode (phase 4); on SEL_A: board clock / 2 |

**Beat flop:** samples channel A's source on rising edges of channel B's source; RAW_SEL = 1 shows it (retimed).
**Bit-statistics mode** (SEL_B = 31, 15a): the beat flop samples channel A's source with the board clock / 2;
counter A counts the samples that are a 0-to-1 transition, counter B the samples that are 1, counter C the clock.
Samples = C / 2, bias = 2 B / C, transition rate = 2 A / C. **v4:** counter A's transition detector has its own pair of
sample flops clocked by counter A's clock net (counter B and the beat flop share counter B's clock net), so clock
skew cannot make a sample count twice or be missed.

**Expected ring frequencies (v4)** from the circuit-simulation stage delays (`scripts/ring_freq.py`,
`results/ring_freq_v4.txt`; typical corner, no layout): 241 to 588 MHz, all below 600 MHz; at the fast corner
(1.45 x) the smallest divided output (/ 32) stays at or below about 27 MHz, under the 33 MHz pad limit. The chaotic
network has no fixed frequency and is not bounded by this (v5: not built in).

## 5. Leaky nodes

Set LEAK_VAL and LEAK_FLIP in the chain, pulse LEAK_WE (all 48 nodes written together), then read the bytes or put
one node on the RAW pin (RAW_SEL = 0, RADDR = its byte, RBIT = its bit) and time the flip on the host.

## 6. Latches

| LAT_ARM | LAT_FRC | Effect |
|---|---|---|
| 1 | 0 | armed: both outputs of every cell held at 1 |
| 1 | 1 | Q forced to LAT_VAL |
| 0 | x | hold; the falling edge of LAT_ARM after arming releases every cell (static and oscillating) |

**v4:** each cell is two `nand3_1` (was `nand2_1`): one input is a release net shared by both sides of the cell (one
`buf_4` per 8 cells), one is the force input of that side, one the other side's output. The release therefore reaches
both sides of a cell at the same instant (v3 used separate set and reset nets, 10-24 ps apart).

Read at least two clocks after the release. A reconfiguration between release and read is safe only with LAT_ARM low
(see section 2).
