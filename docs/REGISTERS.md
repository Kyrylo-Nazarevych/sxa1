# tile-sense register map (tt_um_sense_playbench)

Source: `src/sp_core.v`. Everything is off / zero after reset unless stated.

## Byte interface

| Pin | Dir | Use |
|---|---|---|
| `ui_in[7:0]` | in | address or data byte |
| `uio[0]` WR | in | write strobe; the byte is taken on its rising edge (synchronised: keep WR high and low for at least 3 clocks each, hold `ui_in` and ADDR while WR is high) |
| `uio[1]` ADDR | in | 1: the byte is an address (sets the pointer), 0: data (written to the register at the pointer, then the pointer increments) |
| `uio[2]` ADV | in | rising edge: pointer + 1 (reading multi-byte values) |
| `uio[3]` GATE | in | gate from the pin (when CTRL.GSRC = 0) |
| `uio[4]` DIVA | out | counter A bit 3 + DIV.A (divide by 16 ... 4096) |
| `uio[5]` DIVB | out | counter B bit 3 + DIV.B |
| `uio[6]` NODE | out | raw level of the node / latch selected by SCAN |
| `uio[7]` READY | out | gate closed for 4 clocks: counters may be read |
| `uo_out` | out | register at the pointer (combinational), or the delay-line window when CTRL.STREAM = 1 |

A read is: write the address (ADDR = 1), then read `uo_out`; ADV steps through multi-byte values.
Every write strobe (address or data) restarts the heater watchdog; ADV does not.

## Registers

| Addr | Name | R/W | Bits |
|---|---|---|---|
| 00 | ID | R | 0x53 |
| 01 | VERSION | R | 0x10 + build phase (1 skeleton, 2 Class A, 3 A+B, 4 A+B+C) |
| 02 | CTRL | RW | [0] GSRC (0 gate from pin, 1 self-ending gate), [1] STREAM, [2] FREERUN (A and B count without gate, for the raw outputs), [3] BYP (ring bypass: every ring loop opened and driven by clk/2; noisy heaters, threshold inverter and chaotic networks forced off) |
| 03 | CMD | W | pulses: [0] CLEAR counters A, B, C; [1] START self-ending gate (clears first); [2] STOP self gate; [3] ARM time-stamp; [4] clear flags (glitch, watchdog, flipped) |
| 04 | GBIT | RW | [4:0] self-ending gate closes when C reaches 2^GBIT (0..23): C = 2^GBIT exactly |
| 05 | SELA | RW | [4:0] oscillator source of counter A (table below) |
| 06 | SELB | RW | [4:0] oscillator source of counter B |
| 07 | DIV | RW | [3:0] raw output A tap, [7:4] raw output B tap: bit 3 + min(v, 8) |
| 08 | SCAN | RW | node / latch address for SCANRD, the NODE pin and the time-stamp (table below) |
| 09 | SCANRD | R | [0] selected bit, synchronised (two flops) |
| 0A | STATUS | R | [0] gate open (clk domain), [1] ready, [2] flipped, [3] armed, [4] glitch seen (sticky), [5] watchdog switched heaters off (sticky) |
| 0B | WDCFG | RW | [3:0] heater watchdog: heaters off after 2^(8+v) clocks without a write strobe |
| 0C, 0D | RINGEN | RW | enables of rings 0-7, 8-15 (only rings that exist keep their bit) |
| 0E | AGEEN | RW | [3:0] ageing rings (Class A) |
| 0F, 10 | QHEAT | RW | quiet heater units 0-7, 8-11 |
| 11 | NHEAT | RW | noisy heater units 0-7 |
| 12 | LEAK | RW | [3:0] write enable of leaky-node variant 0-3 (plain, high-threshold reader, low-threshold reader, beside aggressor), [4] value written, [5] aggressor nets toggle at clk/2, [6] FLIP: after the write the writer's data input is 0 held at the written value, 1 set to the opposite value |
| 13 | LATCTL | RW | [1:0] S_n, R_n of the 48 static latches, [3:2] of the 16 oscillating latches: 10 force 0, 01 force 1, 00 arm (both outputs high), 11 release / hold; reset 0xF (power-up state kept) |
| 14, 15 | (removed) | - | leakage comparator, removed in architecture v2: read 0 |
| 16 | LWIRE | RW | [0] long-wire victim ring enable, [2:1] aggressor mode (0 held 0, 1 held 1, 2 toggling, 3 toggling inverted) |
| 17 | DLCFG | RW | [4:0] glitch trip tap, [6:5] stream window (taps 8w .. 8w+7), [7] launch enable |
| 18 | CHAOS | RW | [1:0] chaotic network enables |
| 19 | ODD | RW | [0] fighting drivers enable, [1] driver A data, [2] driver B data, [3] threshold inverter enable, [4] coupled ring X enable, [5] ring Y enable, [6] coupling enable |
| 1A | SCRATCH | RW | free byte for interface tests |
| 1B | DLCFG2 | RW | [0] pre-delay tap after 24 dlygate4sd3 cells (0: after 18), [1] capture on the falling clock edge |
| 20-22 | CNTA | R | counter A, LSB first |
| 23-25 | CNTB | R | counter B |
| 26-28 | CNTC | R | counter C (board clock cycles with the gate open) |
| 29-2B | TSTAMP | R | counter C at the flip of the armed node |
| 2C-2F | DLCODE | R | delay-line thermometer code, inverter taps 0-31 (1 = edge arrived; tap polarity already undone) |
| 30 | CAPS | R | blocks present: [0] ageing, [1] delay line, [2] latches, [3] comparator, [4] long wire, [5] chaos, [6] oddities |
| 31-34 | SIZES | R | number of rings, quiet heater units, noisy heater units, leaky nodes per variant |

Registers of absent blocks read 0 and ignore writes. Unlisted addresses read 0.

## Oscillator sources (SELA, SELB)

| Code | Source |
|---|---|
| 0 | none (0) |
| 1 | test input: inverted board clock / 2 (a flop toggling on the falling edge): A = B = C / 2 exactly under a self-ending gate |
| 2-17 | ring 0-15: 0, 1 reference rings (inv_1, 28 + head), 2 nand4 tied (10), 3 self-timed (8), 4 nand2 (20), 5 nor2 (14), 6 nor4 (4), 7 dlygate4sd3 (3), 8 clkdlybuf4s50 (3), 9 einvp (16), 10 xor2 (8), 11 long-wire inv (6), 12 starved nand4 one input (10), 13 starved nor4 one input (4), 14 inv (28), 15 spare inv (20); phase 1 has rings 0-3. Thermometer pair: inverter ring / nand4 ring 2; supply pair: nand4 ring 2 / nor4 ring 6 |
| 18-21 | ageing rings 0-3 |
| 22 | long-wire victim ring |
| 23, 24 | coupled rings X, Y |
| 25, 26 | chaotic networks 0, 1 |

In bypass (CTRL.BYP) every ring outputs the inverted clk/2 toggle: a self-ending gate of 2^n gives 2^(n-1) counts.

## Scan addresses (SCAN)

| Address | Bit |
|---|---|
| 00-3F | leaky node k of variant v at 16v + k (phase 1-2: k = 0, 1) |
| 40-6F | static latches 0-47 |
| 70-7F | oscillating latches 0-15 |
| 80 | (leakage comparator, removed) |
| 81 | fighting-driver net (as seen by its inverter) |
| 82 | threshold-biased inverter, amplified (1 when off) |
