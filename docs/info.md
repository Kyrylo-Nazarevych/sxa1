<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

SXA-1 (Standard-cell Sensor eXploration Array) is a set of small experiments built from ordinary standard cells, to find out what such cells sense:
temperature, supply voltage, heat made on the chip itself, neighbouring activity and time. It holds 14 ring
oscillators of different cell types, an ageing pair (one ring stressed, its twin resting), a long-wire ring with aggressor wires and a Galois ring;
64 floating ("leaky") nodes in four variants; 40 latches that resolve by
chance when released; a delay-line sampler that shows supply dips; 12 quiet heaters (two drivers fighting on one node)
and 8 noisy heaters (fast small rings); a GHz counter-limit probe: four short rings of 3, 5, 7 and 9 stages, each
divided by 16, that show at what frequency a counter flop stops dividing correctly; and a side-channel target for a
key-recovery experiment: two PRESENT S-boxes with a secret 8-bit key into a register that is never visible, with a
switchable leak amplifier. Most of these are experiments:
their behaviour on silicon is not guaranteed, and some may do nothing useful at all. The read-out around them is
ordinary logic and is fully tested.

The read-out has two 16-bit counters, A and B, which count any selected oscillator (or the board clock / 2, which
gives an exact known count) while the GATE pin is high. The host times the gate itself: frequency = count / gate
time, or, with the board clock / 2 on counter B, count A / (2 x count B) x clock frequency. The counters are cleared
by reset and are otherwise free-running: read them before and after a gate and take the difference modulo 65,536.

Everything is set by one 63-bit configuration chain, shifted in on the board clock, and read through one read
multiplexer that puts any of 32 bytes on the outputs. Everything is off after reset.

Pins in brief (full map: `docs/REGISTERS.md` in the repository):

| Pin | Name | Use |
|---|---|---|
| `ui[4:0]` | RADDR | address of the byte shown on `uo[7:0]` (0 identity 0x53, 1 version 0x74, 2 status, 3-6 counters A and B, 7-9 delay line, 10-17 leaky nodes, 18-22 latches) |
| `ui[7:5]` | RBIT | which bit of that byte goes to the RAW pin |
| `ui[7:0]` | | also the input byte of the side-channel target |
| `uo[7:0]` | DATA | the selected byte |
| `uio[0]` | CFG_DIN | chain data in (input) |
| `uio[1]` | CFG_SHIFT | chain shifts on every rising clock edge while high (input) |
| `uio[2]` | GATE | counters A and B count while high (input) |
| `uio[3]` | LEAK_WE | leaky-node write (input) |
| `uio[4]` | LAT_ARM | latch arm / force (input) |
| `uio[5]`, `uio[6]` | DIV_A, DIV_B | counter A / B divided by 32 to 4096 (outputs) |
| `uio[7]` | RAW | a bit of the read byte, the beat flop or the glitch flag (output) |

Chain fields (bit numbers): 0 bypass (rings opened and driven by the clock / 2), 5:1 counter A source, 10:6 counter
B source, 13:11 and 16:14 dividers, 18:17 RAW source, 32:19 ring enables (33, 34: no effect), 36:35 ageing rings
(37, 38: no effect), 41:39 quiet heater groups, 43:42 noisy heater groups, 44-47 leaky-node and latch settings, 48-50
delay line, 51-53 long wire and aggressors, 54 leak amplifier, 55 Galois ring, 59:56 counter-limit probes 0-3, 60
side-channel target (bits 61 and 62 have no effect).
Counter sources: 1 = board clock / 2, 2-15 = rings 0-13, 18 and 19 ageing rings, 22 long wire, 26 Galois ring,
27-30 counter-limit probes 0-3 (3, 5, 7, 9 stages, each divided by 16); 16, 17, 20 and 21 count 0. Status byte (address 2): bit 0 chain output, bit 1
the gate as counter A sees it (0 after the gate: counter A has stopped and can be read), bit 2 glitch flag, bit 3
beat flop.

## How to test

With the demo board alone (the MicroPython SDK sets inputs and reads outputs). Keep `uio[4:0]` as inputs on the
board side and `uio[7:5]` as outputs.

1. **Reset.** Hold `rst_n` low for at least 63 clock cycles with the clock running (this also clears the chain),
   then release it.
2. **Identity.** Set `ui_in` = 0: `uo_out` must read 0x53. Set `ui_in` = 1: 0x74 (design version 7, build phase 4).
3. **Chain read-back.** Set `ui_in` = 2 (status byte; bit 0 is the chain output). For each of 63 bits: put the bit on
   `uio[0]`, set `uio[1]` = 1, give one rising clock edge (change `uio[1]` only while the clock is high, or step the
   clock by hand), and before the edge note `uo_out[0]`. Shift a pattern (for example 0x5555...) in, then shift it
   again: the bits you note on the second pass are the first pattern, most significant (bit 62) first. Shift all
   zeros at the end.
4. **Count the board clock.** Shift a word with bit 0 = 1 (bypass) and counter A and B sources = 1 (bits 5:1 and
   10:6 = 00001). Read counters A (addresses 3, 4) and B (5, 6), raise GATE (`uio[2]`) for N clock cycles, lower it,
   wait a few clocks, read again: A and B have each grown by N / 2.
5. **One ring.** Shift a word with bit 0 = 0, ring 0 enabled (bit 19 = 1), counter A source = 2 (ring 0), counter B
   source = 1 (board clock / 2) and DIV_A = 7 (bits 13:11 = 111, divide by 4096). `uio[5]` now toggles at the ring
   frequency / 4096 (about 50 to 140 kHz is expected); or gate the counters for a known number of clocks and compute
   frequency = A / (2 B) x clock frequency. Shift zeros to switch it off.

The clock can be anything up to 30.3 MHz (33 ns), including single steps. Counter A and B bytes read 0 while GATE is
high; read them after it falls (each counter stops two edges of its own source later; status bit 1 shows when
counter A has). Heaters are off after reset and can draw up to about 10 mA together when on.

### Key-recovery experiment (side-channel target)

The target computes R = {S(ui[7:4] ^ K[7:4]), S(ui[3:0] ^ K[3:0])} on every rising clock edge while chain bit 60 is
1 (S = the PRESENT S-box, K = an 8-bit key). R never reaches a pin; the experiment is to recover K from the current
R draws when it changes. The key is in the public source (`src/sp_secret.vh`) and is secret only by agreement: do
not open that file before the experiment is done. Its SHA-256 commitment is in `docs/REGISTERS.md` section 8, with
the full rules. Chain bit 54 switches the leak amplifier on (each R bit then also drives a long dummy wire), so
plain and amplified leakage can be compared.

Each measurement ("trace") is one rising clock edge with a known new input: set `ui_in` to a random byte while the
clock is low, give one rising edge, record what the method below gives, and log the input. With `host/cpa_sim.py`:
`python host/cpa_sim.py` prints how many traces a given signal-to-noise ratio needs (simulation with its own
random key); `python host/cpa_sim.py --traces data.npz` ranks the key guesses from recorded inputs and traces (format
in the script). Three ways to get the traces:

1. **Delay-line streaming (the chip listens to itself; demo board only).** Configure BYP = 1, bit 60 = 1, bit 54 as
   wanted, DL_EN = 1 (bit 48), DL_FALL = 1 (bit 50), RAW_SEL = 3. The delay line launches an edge on each rising clock
   edge and samples how far it got on the falling edge: the clock's high time must be about the pre-delay, 6.7-8.0 ns
   (DL_HI = 0) or 9.9-11.2 ns (DL_HI = 1) at the typical corner, more on a slow chip. Use a short high pulse (the
   RP2040's PIO can make one; its width is tuned until the edge sits inside one tap byte, i.e. the alternating 0101
   pattern of the taps breaks within it). `ui_in[4:0]` must then stay at that byte's address (7, 8 or 9), which fixes
   the target's low input nibble: vary only `ui_in[7:5]` and recover the high key nibble this way (the low one with
   method 2 or 3). Per trace: set `ui_in[7:5]`, pulse the clock, read `uo_out`, convert it to the edge position
   (`edge_position()` in `host/cpa_sim.py`, which also gives the launch polarity to group by). R switches right
   after the same rising edge that launches the delay-line edge, so its supply dip slows the edge it is measuring.
2. **Near-field probe.** A small magnetic-field probe over the package (or over the bare die, if opened) into an
   oscilloscope, triggered on the clock's rising edge, records a few nanoseconds per trace; `ui_in` is free (all 256
   inputs). The amplifier (bit 54) makes the signal larger.
3. **Supply shunt.** A small resistor (1-10 ohm) in the core supply of the breakout board with a differential probe
   or amplifier, if the board gives access to that supply (not checked); the whole chip's current flows through it,
   so expect a low signal-to-noise ratio and many traces.

How many traces are needed depends on the signal-to-noise ratio of the setup, which only the measurement will tell:
in simulation (`results/cpa_sim_v7.txt`) about 30 / SNR traces recover the whole key, from about 90 at an SNR of 1 to
about 33,000 at 0.001 (SNR = switching signal variance / noise variance per trace).

## External hardware

None for the first experiments. An outside thermometer (and, if available, an adjustable core supply) makes the
temperature and supply measurements meaningful; an FPGA on the PMOD headers gives precise gate windows, a stopped
clock during measurements and streaming of the delay-line sampler. For the key-recovery experiment, optionally a
near-field probe and an oscilloscope, or a shunt resistor in the core supply.
