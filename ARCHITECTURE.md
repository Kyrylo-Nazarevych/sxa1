# SXA-1, Standard-cell Sensor eXploration Array: architecture and build plan

Earlier working name `tile-sense`. One Tiny Tapeout SKY130 1x1 tile (161 × 111.52 µm), standard cells only. **Version 3**, by the lead, 27 Nov 2026. **Section 15 at the end overrides sections 4, 7, 8 and 12 where they differ**: the first synthesis showed the read-out of section 4 to be three times larger than estimated, so it is slimmed there. Sections 6 and 13 hold the circuit-simulation results.

Evidence labels: **(VERIFIED)** = checked today in the named source; **(ESTIMATED)** = reasoned, basis given; **(DON'T KNOW)** = open, with what settles it. Research background: `studies\sensor-research\reports\Standard cell sensor research.md` (local folder, not in the repository).

## 1. What the chip is for

A bench of many small structures that react to their surroundings, with a read-out good enough to tell a real reaction from noise. The product is data: how each structure responds to temperature, supply, heat applied on the chip itself, neighbouring activity, time, and later to outside stimuli. Useful sensors are identified afterwards from that data.

## 2. Design rules

1. **Raw first.** The chip does only what cannot be done outside it: divide and count fast oscillators, capture events faster than the pins, hold charge on nodes. All averaging, filtering, statistics and calibration happen in the FPGA or on the PC, where they can be changed after the chip exists.
2. **Every sensor has a twin, counted in the same window.** Two counters run from one gate signal. The ratio of the two counts does not depend on the gate length and cancels what both structures share.
3. **Everything is switchable and off after reset.** Each structure has its own enable. A quiet mode stops the chip's clock during a measurement.
4. **Every path has a known answer.** One counter counts the board clock; an identity register, read-back of all settings and a pattern through the scan paths check the read-out without any sensor.
5. **No block can take the chip down.** Sensors sit behind enables and a multiplexer; the interface is ordinary synchronous logic with no experimental cells in it.
6. **The chip can disturb itself.** Heaters and aggressor wires provide a stimulus of known timing, so a first check of every sensor needs no lab equipment.

## 3. Platform facts

| Fact | Value | Label |
|---|---|---|
| Pins | clk, rst_n, 8 inputs, 8 outputs, 8 bidirectional | (VERIFIED: tinytapeout.com/specs/gpio) |
| Pad speed | 33 MHz out, 66 MHz in, 4 mA drive | (VERIFIED: same page) |
| Pin round trip through the multiplexer | 20 ns worst, under 2 ns between pins | (VERIFIED: same page, one die measured by Tiny Tapeout) |
| Board clock | 1 Hz to 66.5 MHz from the board's microcontroller; MicroPython SDK sets inputs, reads outputs | (VERIFIED: specs/clock, specs/pcb-etr) |
| Supply | 1.8 V core; about 20 mA drawn gives 0.1 V drop in the power network | (VERIFIED: specs/analog) |
| Top metal | metal 5 is not allowed; it is Tiny Tapeout's power grid | (VERIFIED: specs/analog) |
| Board | chip on a removable breakout board; an FPGA breakout exists; a custom carrier is possible | (VERIFIED: specs/pcb-etr) |
| Core supply adjustable or measurable on the board | | (DON'T KNOW: the breakout and demo board schematics on GitHub settle it) |
| Other designs powered or clocked while ours is selected | | (DON'T KNOW: the multiplexer documentation settles it; this sets the noise floor) |

Consequence of the metal 5 rule: the "plates on top metal" of the research report cannot be built. Plates can go on metal 4 at most and sit under the platform's metal 5 grid. Touch sensing through the package is dropped; beam and light plates stay as a low-priority metal-4 option.

Cell data used below (all **(VERIFIED: SKY130 HD typical liberty)**): `inv_1` 3.75 µm², `einvp_1` 6.26, `dlxtp_1` 15.01, `dfxtp_1` 20.02, `nand4_1` / `nor4_1` 6.26, `dlygate4sd3_1` 10.01, `lpflow_bleeder_1` 7.51 µm². Rough drive current from the liberty slew tables: `inv_16` about 2.8 mA pulling down and 1.2 mA pulling up; `einvp_8` about 0.8 and 0.3 mA **(ESTIMATED: C·ΔV/Δt on the largest table load; circuit simulation will replace this)**.

## 4. Read-out

**Three counters, one gate.**

- **Counter A and counter B:** 24-bit ripple counters, each clocked directly by one selected oscillator. Sensor on A, its twin on B.
- **Counter C:** 24-bit, counts the board clock. It is the known-answer channel and it measures the gate length, so absolute frequency = count A ÷ count C × clock frequency. No separate timer is needed.
- **Gate:** all three count while GATE is high. GATE comes from a pin (the FPGA defines the window with its own timebase) or, without an FPGA, ends itself when a chosen bit of counter C sets.
- **Quiet mode:** with GATE from the pin, the board clock may be stopped during the window. A and B keep counting; nothing else on the tile toggles.
- **Reading:** counters are read only after the gate closes and the ripple has settled, so there is no sampling of moving counters.

**Raw outputs for the FPGA.** A chosen bit of counter A and of counter B (÷16 to ÷4096) goes straight to a pin each. The FPGA can then do its own counting, time-stamping or lock-in detection on the divided oscillator and ignore the on-chip counters entirely.

**Events.**

- Leaky nodes and latch arrays are read through a scan multiplexer, one bit per address.
- A selected node's flip captures counter C, giving time-to-flip in clock cycles on the chip. The same node's raw level also goes to a pin, so the FPGA can time it itself.
- The delay-line sampler's code is put on the eight output pins every clock (stream mode), so the FPGA sees every sample. On the chip there is only a sticky "glitch seen" flag.

**Pins (proposal).**

| Pin | Direction | Use |
|---|---|---|
| `ui_in[7:0]` | in | Address or data byte |
| `uio[0]` | in | Write strobe |
| `uio[1]` | in | 1 = byte is an address, 0 = data |
| `uio[2]` | in | Advance read pointer |
| `uio[3]` | in | GATE |
| `uio[4]` | out | Divided oscillator of channel A |
| `uio[5]` | out | Divided oscillator of channel B |
| `uio[6]` | out | Raw level of the selected node or latch |
| `uio[7]` | out | Gate-closed / data-ready |
| `uo_out[7:0]` | out | Read data, or delay-line code in stream mode |

The board's microcontroller can drive all of this by itself, slowly. An FPGA is needed only for fast streaming and precise gating.

## 5. Filtering and isolation: what goes where

| Function | Where | Why |
|---|---|---|
| Dividing and counting oscillators at hundreds of MHz | Chip | Pins stop at 33 MHz |
| Catching nanosecond supply dips | Chip (delay line), streamed raw | Faster than any pin |
| Synchronising asynchronous signals | Chip | Must be next to the source |
| Averaging, digital filters, thresholds | FPGA / PC | Changeable later; costs no tile area |
| Lock-in detection of a chopped stimulus | FPGA / PC, with the chop pattern driven from there | Needs long, flexible integration |
| Statistics of latch outcomes and flip times | FPGA / PC from raw bits; chip offers a 16-bit tally as a convenience | Same |
| Calibration and models | PC | Same |

Isolation that is possible on the chip: separate enables, the stoppable clock, a quiet corner (thermometers, leaky nodes, latches) placed away from a noisy corner (heaters, aggressors, the interface), and decoupling cells beside the quiet corner. Isolation that is **not** possible: a separate supply. The tile shares the 1.8 V rail with the rest of the chip, so supply noise is measured (delay line, supply-sensitive ring) and corrected, not blocked.

Isolation on the FPGA side: it supplies the clean timebase and the gate, sequences every stimulus, and can keep the chip's clock stopped while counting.

## 6. Heaters

Two kinds, because the difference between them is itself a measurement.

- **Quiet heater:** a pair of tri-state drivers on one node, `einvp_8` pulling one way and `einvn_8` the other, both enabled together. It draws a steady current with nothing switching, so it heats without injecting switching noise. Nothing reads the fought node, and both drivers are off when the unit is disabled. (The first idea, a gate with its output fed back to its input, draws only 0.07 mA and varies 500-fold across conditions; it is dropped.)
- **Noisy heater:** a 3-stage ring of `inv_4` with an enable gate, running at several GHz and never brought to a pin. It heats and disturbs the supply at the same time.

A sensor that reacts the same to both is reacting to heat. One that reacts only to the noisy heater is reacting to the supply.

**Sizing.**

- **Quiet unit:** one `einvp_8` + `einvn_8` pair, 45 µm². It draws 0.51 mA and 0.93 mW at the typical corner, 25 °C, 1.8 V, and between 0.19 and 0.98 mA across corners, temperature and supply **(VERIFIED: circuit simulation)**.
- **Noisy unit:** one 3-stage `inv_4` ring, 24 µm², 0.42 mA **(VERIFIED: circuit simulation)**.
- **Count and placement:** 12 quiet units in three groups of four (beside the thermometer pairs, mid-tile, and the far corner about 120 µm away) and 8 noisy units in two groups. About 730 µm² of cells.
- **Maximum together:** about 9.5 mA and 17 mW typical, up to about 18 mA at the fast, hot, high-supply extreme. Typical maximum drops the rail by about 50 mV (platform figure: 0.1 V per 20 mA).
- **Expected temperature rise from one group of four quiet units (3.7 mW)** **(ESTIMATED: heat spreading from a small source into silicon, ΔT ≈ P / (2π·k·r), k = 150 W/m·K; package about 30 K/W)**: about 0.4 K at 10 µm, 0.08 K at 50 µm, 0.1 K over the whole die. All twelve together (11 mW): about 0.25 K at 50 µm from the nearest group, 0.35 K die-wide.
- **Response times** **(ESTIMATED: thermal diffusivity of silicon, about 0.9 cm²/s)**: tens of microseconds within 50 µm, milliseconds for the die, seconds for the package.
- **What the thermometers see:** the supply-immune thermometer ratio (section 7) moves 0.153 % per kelvin, so 0.1 K is a 1.5 × 10⁻⁴ change, fifteen times a 10⁻⁵ noise floor if that floor is reached. A leaky node's hold time changes by 7 to 10 % per kelvin, so it reacts far more strongly, but each node needs its own calibration.
- **Supply side effect, which dominates on a single ring:** 1 mV of supply moves one ring as much as 1 to 7 K does **(VERIFIED: circuit simulation)**. A heater's 5 to 50 mV rail drop therefore swamps its thermal effect on any single ring. Temperature is always read from a ratio or a solved pair, and the two rings of a pair are placed interleaved on the same rail segment.

**What heaters make possible:** a known on/off stimulus for every temperature-sensitive structure; a map of how heat spreads across the tile; thermal time constants; separating heat from supply noise; driving the leaky nodes and latch arrays warmer without touching the board. They do **not** give an absolute temperature; that still needs an outside reference.

Heaters are off after reset and switch off when the write strobe has been idle for a set time (a simple watchdog), so a crashed host cannot leave them on.

## 7. Structures, by how much to expect from them

Areas are cell area **(ESTIMATED from the verified cell areas; the synthesis study replaces them)**.

**Class A: expected to work; evidence from silicon elsewhere.**

| Block | Content | Area (µm²) |
|---|---|---|
| Oscillator set | 16 rings, each with enable, sized for about 350 to 400 MHz at the typical corner (stage counts in section 13): inverter, tied NAND2, tied NOR2, tied NAND4, tied NOR4, two delay-cell types, tri-state, XOR, a long-wire ring, self-timed ring, two stacked "starved" rings (NAND4 and NOR4 with one input driven), two identical reference rings, one spare | 1,300 |
| Thermometer and supply read-out (uses the rings above) | Supply-immune thermometer: inverter ring ÷ NAND4 ring. Temperature and supply solved together: NAND4 ring with NOR4 ring. The two rings of each pair are placed interleaved. | 0 |
| Ageing pairs | Two pairs: one ring stressed (running, or frozen), its twin resting | 400 |
| Delay-line sampler | Fixed pre-delay of 24 `dlygate4sd3` cells (tap at 18 or 24), then 32 inverter taps with capture flops; capture on the rising or falling clock edge; the clock frequency does the fine tuning; 8-bit window streamed; sticky glitch flag. About 3.7 mV of supply per tap. | 1,100 |
| Heaters | 12 quiet units, 8 noisy units (section 6) | 750 |

**Class B: physics is certain, behaviour on this process unmeasured.**

| Block | Content | Area (µm²) |
|---|---|---|
| Leaky nodes | 64 nodes in 4 variants: plain; read by a high-threshold gate; read by a low-threshold gate; beside an aggressor wire. Scan read, flip time-stamp. After a write the writer's data input can be held (node should never flip) or set to the opposite value (node drifts to a flip); that choice is a control bit. | 1,200 |
| Latch arrays | 48 cross-coupled cells readable after release and after power-up; 16 oscillating-release cells with 2 inverters per path. Read at least 2 clocks after release. | 1,150 |
| Long-wire pair | Victim wire in a ring beside aggressors held 0, held 1 or toggling | 200 |

Removed after simulation: the leakage comparator (no clean switching point except hot at the typical corner), the leakage-limited ring (about 1.7 Hz, erratic, does not start at several corners) and the bleeder variant of the leaky node (the cell cannot discharge a signal node).

**Class C: speculative; first to go if area runs out.**

| Block | Content | Area (µm²) |
|---|---|---|
| Chaotic networks | Two 8-gate autonomous networks | 250 |
| Oddities | Fighting drivers into an inverter, threshold-biased inverter, weakly coupled ring pair | 200 |
| Metal-4 plates and covered/uncovered twins | Only if hand-placed metal is accepted by the flow | 200 |

**Read-out and interface** (section 4): about 3,800 µm².

**Total: about 10,350 µm²**, against a comfortable limit of about 11,500 µm² of synthesised area for this tile (layout adds roughly 8 to 10 %).

What is **not** on the chip, and why: a magnetometer (ordinary transistors do not respond measurably), anything for acceleration, sound, pressure or humidity (too small), arrays waiting for natural radiation (centuries per event), on-chip neural-network inference (does not earn its area).

## 8. Self-check

1. Identity and version register.
2. Write and read back every configuration bit.
3. Counter C against the known board clock; counters A and B fed from the board clock through the oscillator multiplexer (a test input on the multiplexer), which checks the whole counting path with an exact expected count.
4. Two identical reference rings on A and B: their ratio over repeated gates is the noise floor of the read-out.
5. Scan paths: force all leaky nodes and latches to 0, then 1, read back.
6. Heater check: one unit on, the nearest ring must slow down and recover.
7. For gate-level simulation every ring has a bypass so the netlist can be simulated with zero-delay cells.

## 9. Using it

- **Minimum setup:** demo board and a PC. A Python script over USB writes settings, opens a gate, reads three counts. Enough for all slow experiments.
- **Full setup:** FPGA on the pins for precise gates, stopped-clock windows, chopped stimuli, and streaming of the delay-line code and divided oscillators.
- **Log format:** one line per reading with time, all settings, raw counts A, B, C, and the outside reference readings. Raw counts are always kept; nothing is stored only as a derived value.
- **Order of experiments:** (1) self-check; (2) overnight baseline for noise floor and drift; (3) heater steps and heat map; (4) temperature sweep with an outside thermometer; (5) supply experiments if the board allows; (6) leaky-node and latch statistics against temperature; (7) pressing and bending with on/off timing; (8) ageing over days; (9) magnet as a control expected to show nothing; (10) opened package: light and electron beam.

## 10. Risks

| Risk | Effect | What limits it |
|---|---|---|
| Shared-supply noise higher than hoped | Weak effects invisible; Class A still works | Twin ratios, stopped clock, measuring the floor first |
| The flow buffers, removes or "repairs" odd cells | Structures silently changed | Hand-instantiated cells with keep attributes, as on BPX-1; a netlist check that counts every special cell after layout |
| Loops and floating nodes rejected by the platform's checks | Block must be removed | BPX-1 passed with ring oscillators and 256 floating nodes **(VERIFIED: its submission)**; quiet heaters and fighting drivers are new and are tried first |
| Heater current upsets the rail | Other blocks misbehave while heating | Units of 1 mA, a cap in the design, watchdog off |
| Fast rings exceed what the first counter stage can follow at the slow corner | Miscounts | Ring lengths chosen from simulation to stay below the flop's limit with margin; divided raw output as cross-check |
| Area estimates wrong | Blocks dropped | Phased build; Class C goes first |

## 11. Open questions, in the order they block work

1. Does the flow keep a net with two tri-state drivers enabled at once? The quiet heater now depends on it. (Layout trial of the skeleton.)
2. Answered by circuit simulation (section 13), except: how long leaky nodes hold below room temperature, where two versions of the cell netlist differ by up to 25 times. (Silicon, or junction areas extracted from the layout.)
3. Real area per block. (Synthesis.)
4. Is the core supply reachable on the breakout board? (Schematics.)
5. Are unselected designs static? (Multiplexer documentation.)
6. Is hand-placed metal 4 acceptable in a digital tile? (Platform checks; only Class C depends on it.)

## 12. Build plan

Each phase ends in a design that passes its tests and lays out, so there is always something that could be submitted.

| Phase | Content | Done when |
|---|---|---|
| 0. Studies (running) | Circuit simulation of the cells (section 11, item 2). Read-out skeleton in Verilog with per-block synthesis areas and a first layout that proves the odd cells survive. | Numbers replace the estimates in this document |
| 1. Skeleton | Interface, three counters, self-check, 4 rings, 2 heater units, 8 leaky nodes | Tests pass; layout clean; netlist check finds every special cell; gate-level test passes |
| 2. Class A complete | All rings, ageing pairs, delay-line sampler, all heaters | Same checks |
| 3. Class B | Leaky array, latch arrays, comparator, long-wire pair | Same checks |
| 4. Class C while area lasts | Chaos, oddities, plates | Same checks; utilisation still routes |
| 5. Host kit | Python driver for the demo board, register map document, self-check script, logging format | Runs against the simulated chip |

Verification in every phase: a behavioural model of each special cell for simulation; tests of the interface and counters with exact expected counts; a structural check of the final netlist (every hand-placed cell present, nothing inserted on protected nets); the platform's own checks.

## 13. Circuit-simulation results used above

Study agent's run on a rented machine: ngspice 36, SKY130 models, transistor-level cell netlists, three corners, −20 to 125 °C, 1.60 to 1.95 V. Raw tables: `spice\results\`. The lead read the ring, pair and heater tables there; they match the figures below. Everything in this section is **(VERIFIED by the study agent: simulation)** unless marked.

**Rings (typical corner, 25 °C, 1.8 V, sized for about 250 MHz in the study).**

| Ring | Stages for 250 MHz | Temperature, %/K | Supply, %/mV |
|---|---|---|---|
| `inv_1` | 44 | +0.015 | 0.110 |
| `nand2_1` tied | 32 | −0.075 | 0.105 |
| `nor2_1` tied | 22 | +0.062 | 0.131 |
| `nand4_1` tied | 16 | −0.138 | 0.110 |
| `nor4_1` tied | 8 | +0.095 | 0.147 |
| `dlygate4sd3_1` | 5 | −0.034 | 0.134 |
| `clkdlybuf4s50_1` | 5 | −0.020 | 0.132 |
| `einvp_1` enabled | 24 | +0.022 | 0.127 |
| `xor2_1` | 14 | +0.018 | 0.122 |
| `inv_1` + 20 fF per stage | 10 | +0.038 | 0.116 |

- Frequencies run from about 0.65 times (slow corner) to 1.45 times (fast corner) the typical value.
- **Best supply-immune thermometer:** `inv_1` ÷ `nand4_1`, 0.153 %/K and 0.0002 %/mV, about 9 mK resolution at a count resolution of 10⁻⁵.
- **Best pair for solving temperature and supply together:** `nand4_1` with `nor4_1`, about 6 mK and 5 µV at a count resolution of 10⁻⁵.
- **Stage counts for this design:** about 0.65 times the table (for 350 to 400 MHz), which keeps the fastest corner below about 580 MHz **(ESTIMATED: scaled from the table)**.

**Counter limit.** A `dfxtp_1` toggle stage divides correctly up to 2.7 GHz typical and 1.07 GHz at the worst corner, without layout parasitics; about 30 % lower on silicon **(ESTIMATED by the agent)**.

**Leaky node (`einvp_1` writer, one gate load, data input set to the opposite value after the write).**

| Corner | −20 °C | 25 °C | 85 °C | 125 °C |
|---|---|---|---|---|
| Typical | 3.6 to 6.6 s | 0.12 to 0.24 s | 1.2 to 3 ms | 0.06 to 0.4 ms |
| Slow | about 10 s, or never | 1.6 to 1.9 s | 4 to 7 ms | 0.1 to 0.3 ms |
| Fast | 0.14 to 0.17 s | 2 to 6 ms | 33 µs, or never | 4 µs, or never |

- Hold time changes by a factor of 1.7 to 2.8 per 10 K.
- "Never" means the node settles just above the reading gate's threshold. Readers with two different thresholds are in the design for that reason.
- With the data input held at the written value, the node never flips.
- Trust: a factor of 2 to 3 from 25 to 125 °C; below 25 °C **(DON'T KNOW)**. The models have no gate tunnelling, and junction leakage only with the agent's estimated junction areas.

**Latches.** Plain cross-coupled `nand2_1`: resolution time constant 52 ps typical, from 21 ps to 1.7 ns across conditions. Oscillating-release cell with 2 inverters per path: 5 to 18 oscillations depending on mismatch, and the winning side changes with temperature for the same mismatch.

**Delay line.** `inv_1` tap: 44.7 ps typical (32 to 68 ps across corners), −0.112 %/mV. 32 taps span only 1.4 ns, hence the pre-delay in section 7.

**Heaters.** See section 6.

## 14. Money

Circuit simulation: about $0.20 **(ESTIMATED by the agent: price × time)**; machine destroyed **(VERIFIED by the lead: account listing)**.

## 15. Version 3: slimmed read-out and block sizes (overrides sections 4, 7, 8, 12 where they differ)

**Why.** The first synthesis of the version-1 design (interrupted study, `resultsreas.txt`) gave 21,832 µm² for everything, against a tile that holds about 11,500 **(VERIFIED: the lead read the synthesis table)**. The sensors were close to their estimates (about 8,500 µm²). The read-out was not: about 11,000 µm² against the 3,800 estimated. Largest items: interface and registers 7,576, counter C with self-ending gate 1,424, flip time-stamp 1,046, heater watchdog 967, scan multiplexer 1,037, counters A and B 966 each.

**Read-out rules for version 3.**

1. **Pins are controls.** There are 16 input-capable pins. Anything that can be a pin level is a pin, not a register: the read-byte select, the scan address, the gate, the write strobe for leaky nodes, the release for latches.
2. **Configuration is one serial shift chain** of plain flops with no shadow stage, no address decode and no read multiplexer: data in on one pin, shifted on the board clock while a shift-enable pin is high, data out on one pin (which is also the read-back for the self-check). Structures may switch on and off at random while the chain shifts; that is accepted. Aim for 64 bits or fewer: two 5-bit oscillator selects, divider selects, heater enables, delay-line options, aggressor controls, stress enables, mode bits.
3. **Counters A, B and C are 16-bit free-running ripple counters without reset.** The host reads each before and after the gate and takes the difference modulo 65,536; a short gate first gives the coarse value, so the long gate keeps full resolution. Each stage is a plain flop plus an inverter.
4. **Removed from the chip:** the self-ending gate, the flip time-stamp, the heater watchdog, the 16-bit outcome tally, the delay-line minimum/maximum logic. The gate always comes from a pin. Flip times and statistics are measured by the host from the raw pin. Heaters are simply off after reset.
5. **One shared scan multiplexer** for all leaky nodes and latches, addressed straight from pins.
6. **A beat flop:** one flop that samples the channel-A oscillator with the channel-B oscillator, its output on the raw pin. For two rings of nearly equal frequency the beat is slow and measures their difference far more finely than counting. With the board clock on channel B it samples a ring with the clock, which gives a raw random-looking bit stream whose statistics follow the ring's frequency and jitter.
7. Still required: board clock selectable as the source of counters A and B (exact known count); ring bypass for gate-level simulation; identity readable through the read byte select; unused outputs tied low; no undivided oscillator on a pin.

**Block sizes for version 3 (targets; cell area after flattened synthesis).**

| Group | Content | Target (µm²) |
|---|---|---|
| Read-out | 3 counters, configuration chain, oscillator multiplexers, scan multiplexer, read multiplexer, gate and synchronisers, beat flop, raw outputs | 4,500 |
| Rings | 16 rings as in section 7 with the version-2 lengths | 1,300 |
| Ageing pairs | 2 pairs | 320 |
| Delay-line sampler | pre-delay of 18 `dlygate4sd3` (tap at 12 or 18), 24 inverter taps with capture flops, edge select, 8-bit window streamed, sticky glitch flag | 900 |
| Heaters | 12 quiet units, 8 noisy units | 750 |
| Leaky nodes | 48 nodes, 12 of each of the four variants | 900 |
| Latch arrays | 32 static cells, 8 oscillating-release cells | 750 |
| Long-wire pair | as before | 80 |
| Chaotic networks and oddities | as before; first to go | 420 |
| **Total** | | **9,920** |

Limit: 11,500 µm² comfortable, 12,500 borderline, by flattened synthesis; the layout decides.

**Build order (replaces section 12 phases 1 to 4).** Phase 1: read-out, 4 rings, 2 quiet and 2 noisy heater units, 8 leaky nodes, the beat flop. Phase 2: all Class A. Phase 3: Class B. Phase 4: Class C while it fits. Each phase is synthesised, tested and laid out before the next.

### 15a. Random-source channel (added to version 3)

Proposal from another session, assessed by the lead and adopted in a changed form.

**Adopted.**

1. **Statistics of any sampled bit stream, using the existing counters.** The beat flop's output (rule 6) gets two more connections into the oscillator multiplexers: its rising edges as a source for counter A (number of 0-to-1 transitions), and the board clock gated by it as a source for counter B (number of 1s). With counter C counting the clock in the same gate, bias = B ÷ C and transition rate = A ÷ C. Cost: a few gates and two multiplexer inputs. This works with the demo board alone, at the full clock rate, for every source the beat flop can sample.
2. **One of the two chaotic networks becomes a Galois ring oscillator** (an inverter chain with XOR feedback taps, the published "GARO" form), with an enable that breaks the loop. It replaces an ad hoc network of the same size, so the area does not change, and its results can be compared with published work.

**Not adopted as proposed.** A chaotic ring as the main detector of interference. A plain ring locks to an injected frequency more easily than a chaotic one, which is what makes the chaotic one a good random generator and a poorer detector. The detector is therefore a plain ring sampled by the clock; the Galois ring is the contrast case.

**What to expect** **(ESTIMATED: from the published injection-locking results on plain ring oscillators and from thermal-noise scaling)**: a clear collapse of the transition rate when a plain ring locks to the clock, an aggressor or outside radio-frequency pickup; little direct effect of temperature on the randomness itself (thermal noise grows only with the square root of absolute temperature), so this is an interference and lock detector and a random-generator characterisation, not a thermometer.

**Area:** about 100 µm² more than section 15's table. It is Class C: first to go if the measured total is too large.

## 16. As built (version 3, commit `992f534`)

Figures from the study agent's runs; the lead read `results\areas_v3.txt`, `results\layout_v3_p4_manualplace.txt` and `results\sim_results_v3.txt` and they match.

**Area, flattened synthesis:** phase 1: 4,453 µm²; phase 2: 7,971; phase 3: 9,661; phase 4 (everything, with section 15a): 10,301 µm², 90 % of the 11,500 µm² comfortable limit. Read-out 5,071 (hierarchical) against a target of 4,500; nothing had to be cut.

**Layout of the full design (phase 4), LibreLane 3.0.14 through the Tiny Tapeout tools:** utilisation 75.2 %; routing, Magic DRC, LVS and antenna all 0; no antenna diodes inserted; setup slack +2.78 ns (slow corner), hold slack +0.020 ns (fast corner, worst); 350 max-slew warnings on protected nets with undersized drivers; structural check passes (955 hand-instantiated cells present, nothing inserted on protected nets, all 15 two-driver nets intact); gate-level test 211/211 on the unpowered netlist with flops started at 0; local Tiny Tapeout precheck passed.

**Unusual cells:** quiet heaters, fighting drivers, self-timed ring, floating nodes and the GHz heater rings all survive the flow. The quiet heaters need `ERROR_ON_SYNTH_CHECKS: false`, because Yosys reports two enabled drivers on one net as an error. Whether the platform's own build accepts that setting is **(DON'T KNOW)** until one run of its CI.

**Placement achieved (steered):** inverter ring and NAND4 ring centroids 2.2 µm apart; NAND4 and NOR4 rings 3.5 µm apart; quiet heater groups at 17.7, 70.5 and 137.0 µm from the thermometer pair; noisy groups at 32.7 and 107.5 µm.

**Deviations from sections 4 and 15, accepted by the lead:** one read multiplexer for bytes and scan (`ui_in[4:0]` selects the byte, `ui_in[7:5]` the bit for the raw pin); configuration chain of 63 flops on a gated clock, cleared by holding reset for at least 63 clocks; oscillators bypassed while the chain shifts and during reset; heaters switched per group (3 quiet + 2 noisy bits), not per unit; all leaky nodes written together from one pin; divided outputs ÷32 to ÷4096; board-clock test source is clock ÷ 2; statistics mode samples at clock ÷ 2, so bias = 2B ÷ C. Pin and chain map: `docs\REGISTERS.md`.

**Open before it can be submitted:** undersized drivers on the latch and leaky-node control nets; hold margin at the fast corner is only 0.02 ns; the gate-level test must pass the way the platform's CI runs it (powered netlist, flops starting unknown), which the counters without reset do not allow yet; repository files for the platform (workflows, `info.yaml`, `docs/info.md`, cocotb test); an independent review; one CI run.

## 17. Final candidate (version 5, commit `9a2d842`) — supersedes section 16 where they differ

Figures from the agents' runs; the lead read `results\layout_v5.txt`, `results\areas_v5.txt`, `src\config.json` and `info.yaml`, and read the reset gating in `src\sp_core.v`.

**What changed after the independent review (all implemented and tested).**

- Reset: the chain bits that enable heaters, the Galois ring and the optional blocks are asynchronous-reset flops, and every enable is forced off while `rst_n` is low. A short reset or a reset with the clock stopped leaves nothing on.
- Counters A, B, C, their synchronisers and the beat flops have an asynchronous reset (section 15 rule 3 said none; the platform's gate-level test needs known values).
- Leaky nodes: with FLIP = 1 the writer's data flips one to two clocks after the write ends, never while the writer may still be on. With the clock stopped it does not flip until the clock runs.
- Rings: ring 11 is 10 inverter stages each loaded by an `inv_8` input; the long-wire ring has 24 stages. All rings run at 241 to 588 MHz at the typical corner and no divided output exceeds 26.6 MHz at the fast corner **(ESTIMATED by the agent from the circuit-simulation stage delays)**.
- Static latches: each cell is two `nand3_1` gates with the release on one shared net, so both sides are released together.
- Beat flop retimed by two flops; statistics mode samples on counter A's own clock net.
- There is **no** heater current cap in the design (section 10 said there was one). All five group bits on draws about 9.5 mA typical, about 18 mA at the fast, hot, high-supply extreme.

**Removed for density (lead's decision):** the chaotic network and the oddities (fighting-driver cell, threshold-biased inverter, coupled ring pair). They come back only with the define `SP_CHAOS_ODD`. The Galois ring and the statistics mode stay. The only nets with two enabled drivers are now the 12 quiet heaters.

**Build.**

| | Main build | Fallback (no quiet heaters) |
|---|---|---|
| Flattened synthesis | 10,966 µm² | 10,282 µm² |
| Utilisation | 81.4 % | 77.6 % |
| Routing, Magic DRC, LVS, antenna | 0 | 0 |
| Setup slack, slow corner | +1.76 ns | +3.57 ns |
| Hold slack, fast corner | +0.128 ns | +0.145 ns |
| Max-slew warnings, slow corner | 182 | 127 |
| Structural check and signature | pass | pass |
| Local precheck | passed | passed |
| cocotb, RTL / gate level, in the form the platform's CI runs | 22 pass + 2 skipped / 19 pass + 5 skipped | same |
| `ERROR_ON_SYNTH_CHECKS` | false | flow default |

- The remaining slew warnings are on flow-inserted fan-out buffers of control and read paths, the GATE input buffer, and inside protected rings.
- The tests skipped at gate level are those that need running rings, charge on floating nodes or real cell delays; each skipped check is named in the test log.
- Thermometer pair: inverter ring and NAND4 ring centroids 8.8 µm apart (2.2 µm in version 3, lost to density); NAND4 and NOR4 rings 2.5 µm apart; quiet heater groups at 23.9, 77.9 and 135.6 µm.
- Fault injection: all 24 of the reviewer's planted faults are caught by at least one of the RTL test, the cell-model run and the structural signature.

**Not established.** Whether the platform's CI accepts `ERROR_ON_SYNTH_CHECKS: false` and reproduces this layout with its own tool version **(DON'T KNOW: one CI run)**. The fallback build is ready if it refuses the setting.

**Lead's own check of version 5 (27 Nov 2026, from a fresh copy of commit `9a2d842`).** The platform's cocotb test at RTL: 22 pass, 2 skipped, 0 fail. Five faults the lead planted, each caught: counter C clocked by a ring instead of the board clock; one more bidirectional pin driven as output; the Galois ring enabled by the wrong chain bit; the leaky-node flip not delayed after the write; the two divided outputs swapped on the pins. Final netlists counted: main build 12 `einvp_8` + 12 `einvn_8` (quiet heaters), 64 `einvp_1`, 10 `inv_8` ring loads; fallback build 0 heater cells, otherwise the same. Not re-run by the lead: the layout builds, the gate-level test, the precheck.

## 18. Version 6 (branch `v6`) — supersedes section 17 where they differ

Owner's decision, built and checked by an agent on the branch `v6`; the verified version 5 stays at the tag
`v5-verified`. Figures from that agent's runs (`results/areas_v6.txt`, `results/layout_v6.txt`,
`results/layout_v6_fallback.txt`, `results/mutation_v6.txt`, `results/probe_freq_v6.txt`); the lead has not
re-checked them yet. Pin, chain and read map: `docs/REGISTERS.md` (sections 2, 3 and 7 carry the changes).

**What changed.**

1. **Counter C and the on-chip statistics mode removed.** The host or FPGA knows the gate length and counts 1s and
   transitions from the RAW pin (beat flop, RAW_SEL = 1). Counters A and B, the board clock / 2 source, their gate
   synchronisers and the beat flop with its two retiming flops stay; the beat flop's previous-sample flop and the
   statistics sample flops are gone; counter source 31 now reads 0 on both channels.
   **Status bit 1** is the gate as **counter A's synchroniser** sees it (the second of its two flops). Chosen over a
   new two-flop synchroniser on the board clock because it costs nothing, it tells the host exactly when counter A
   has stopped (read A once bit 1 has fallen, even with a slow source) and it works with the board clock stopped
   (quiet mode), where a board-clock synchroniser would freeze. Its limit: it does not move while counter A has no
   running source.
2. **64 leaky nodes**, 16 of each of the four variants, all written from the one write pin, with the synchronised
   flip of version 5. Each group of 8 nodes (one read byte) has its own write-enable buffer (`buf_2`) and data
   inverter (`inv_2`), 8 writer pins per driver. Measured slew at the writer pins, slow corner (ss, 100 °C, 1.60 V,
   maximum RC), OpenSTA on the extracted layout: at most 0.297 ns (fallback 0.261 ns) against the 0.75 ns limit; the
   flow does not touch these protected nets **(VERIFIED by the agent: `scripts/leak_slew.sh`, structural check)**.
3. **GHz counter-limit probe** (`sp_probe`, `sp_probes`): four rings of 3, 5, 7 and 9 inverting stages, each followed
   by a ripple divider of four toggle flops (divide by 16) on counter sources 27-30; enables on chain bits 56-59, the
   bits that had no effect in version 5, asynchronously reset and forced off while `rst_n` is low.
   - Ring: stage 1 the enable NAND (`nand2_2`: feedback and run = enable and not bypass), stage 2 a bypass NAND
     (`nand2_2`, other input !(board clock / 2 and bypass and enable)), then `inv_2` stages. In bypass the loop is
     open and the ring is a delay line driven by the board clock / 2 as for the other rings, but only while the
     probe's own enable is on, so a gate-level test can tell the four probes apart (deviation: the other rings pass
     the clock in bypass whatever their enable).
   - Device under test: the first divider flop, a `dfrtp_2`, clocked straight from the ring's last node, with an
     `inv_1` toggle inverter (as in the simulated `dfxtp_1` + `inv_1` stage). A reset-type flop because its clock
     does not run during reset and the platform's gate-level test needs every flop known; `dfrtp_2` because counters
     A and B are built from it (synthesis excludes `dfrtp_1`), so the probe measures the counters' own flop. The
     other three divider stages are the same cell. Every ring and divider cell and net is protected (`pk_`); the
     structural signature checks the loop, the tap and the divider chain.
   - `inv_2` / `nand2_2` rather than `inv_4` / `nand2_4`: 80 µm² less and about half the current; in simulation
     both ladders straddle the flop limit alike.
4. **Read map** (contiguous): 0 identity, 1 version, 2 status, 3-6 counters A and B, 7-9 delay-line taps (v5: 9-11),
   10-17 leaky nodes (v5: 12-17; variant v in bytes 10 + 2v and 11 + 2v), 18-22 latches and 23 oddities (unchanged),
   24-31 zero. **Version byte 0x64** (fallback 0x6C), so a host can tell this map from version 5's 0x34.
5. `SP_CHAOS_ODD` (not submitted) now builds without the probe, since the oddities own chain bits 56-62.

**Expected probe frequencies** **(ESTIMATED: `scripts/probe_freq.py`; stage delays of the simulated `inv_2` rings
with a `nand2_2` enable gate, two NAND stages per probe; the probe's own wiring from the main build's extracted
parasitics plus the flop's clock pin, through the liberty delay tables (factor 0.73 to 0.81); flop limit = the
simulated `dfxtp_1` + `inv_1` toggle stage without wiring)**:

| Corner (25 °C, 1.8 V) | 3 stages | 5 stages | 7 stages | 9 stages | Flop limit |
|---|---|---|---|---|---|
| Typical | 2.75 GHz (1.02) | 1.87 GHz (0.69) | 1.40 GHz (0.52) | 1.06 GHz (0.39) | 2.71 GHz |
| Slow | 1.78 GHz (1.08) | 1.21 GHz (0.74) | 0.91 GHz (0.55) | 0.69 GHz (0.42) | 1.65 GHz |
| Fast | 3.88 GHz (0.97) | 2.62 GHz (0.66) | 1.97 GHz (0.49) | 1.49 GHz (0.37) | 4.00 GHz |

(In brackets: ring frequency / flop limit.) Without wiring the rings run 1.23 to 1.37 times faster (typical: 3.73,
2.36, 1.73, 1.36 GHz).

- The ladder lies across the flop limit at every corner because ring and flop slow down together: 3 stages at or
  just above the simulated limit, 5 stages at 0.65-0.8 of it, 7 and 9 stages at about 0.5 and 0.4. With the flop
  about 30 % slower on silicon (the simulation agent's estimate), 3 stages is well beyond the limit and 5 stages
  near it. Temperature and supply move the ratio by a few per cent (typical corner: 3 stages 1.09 at -20 °C and
  1.60 V, 0.97 at 125 °C and 1.95 V).
- Reading it: the 7- and 9-stage probes, which should divide correctly everywhere, give the stage delay;
  extrapolated to 5 and 3 stages they say what those should count; where a probe's count falls off that line, its
  first flop no longer divides correctly. The placement is not steered: the 3- and 5-stage rings and their flop
  differ in wiring (taken into account above), so the extrapolation carries the wiring estimate's uncertainty.
- Divided outputs: at most about 6.1 GHz (3 stages, fast corner, cold, 1.95 V, without wiring) gives 381 MHz into
  counter A or B and 11.9 MHz on a DIV pin at its smallest setting, under the 33 MHz pad limit.
- A running probe switches at GHz and draws a few tenths of a milliampere **(ESTIMATED: about half the simulated
  `inv_4` noisy heater ring's 0.42 mA)**: one at a time, and off for quiet measurements.

**Build.**

| | Main build | Fallback (no quiet heaters) |
|---|---|---|
| Flattened synthesis | 11,510 µm² (v5 10,966) | 10,774 µm² (v5 10,282) |
| Utilisation | 82.9 % (v5 81.4 %) | 78.8 % (v5 77.6 %) |
| Routing, Magic DRC, LVS, antenna | 0 | 0 |
| Setup slack, slow corner | +3.04 ns | +2.92 ns |
| Hold slack, fast corner | +0.123 ns | +0.159 ns |
| Max-slew warnings, slow corner | 167 (v5 182) | 77 (v5 127) |
| Structural check and signature | pass | pass |
| Local precheck | passed | passed |
| cocotb, RTL / gate level, in the form the platform's CI runs | 24 pass + 2 skipped / 21 pass + 5 skipped | same |

- Per block against version 5 (hierarchical synthesis): counter C −609, statistics and beat flop −99, oscillator
  multiplexers +73, leaky nodes +295, probe +671 µm²; flattened +544 µm².
- The remaining slew warnings are on flow-inserted fan-out buffers, inside protected rings (ring 6, Galois head) and
  on counter A's multiplexer output (0.765 ns, synthesised: the probes added four inputs).
- Placement: thermometer pair (inverter ring 0 / NAND4 ring 2) centroids 9.1 µm apart (v5 8.8 µm; fallback 5.1 µm,
  v5 2.4 µm); NAND4 and NOR4 rings 3.3 µm (v5 2.5 µm); quiet heater groups at 25.0, 77.6 and 135.4 µm (v5 23.9, 77.9,
  135.6). The steered-placement list is the one of version 5 (instance names unchanged); the probe rings sit 62 to
  113 µm from the thermometer pair.
- Fault injection (`results/mutation_v6.txt`): the 22 version-5 faults that still apply (M11 left with the
  statistics mode, M12 adapted) and 11 new ones for the probe, the 64 leaky nodes and status bit 1 (probe tap moved,
  probe enable on the wrong bit, missing divider stage, leaky read bits swapped, extra 16 nodes not written, status
  bit 1 from counter B or from the pin, probe not stopped by the bypass, probe outputs swapped, bypass not gated by
  the enable, a leaky group's write enable miswired): all 33 caught by at least one of the RTL test, the cell-model
  run and the structural signature. The probe tap, like the leaky readers and the Galois taps, is visible only to
  the signature.
- The platform's CI on commit `821c45b` (the RTL, tests and flow configuration of this section; later commits add
  documentation and result files only): gds, precheck, gl_test, viewer, test and docs all succeeded.

**Not established.** Whether the probe's first flop fails where expected, and how it fails, is the experiment
**(DON'T KNOW until silicon)**. The probe frequencies rest on simulated stage delays and a liberty-table wiring
estimate **(ESTIMATED)**.

**Lead's own check of version 6 (28 Nov 2026, fresh export of commit `8c470ec`).** The platform's cocotb test at RTL: 24 pass, 2 skipped, 0 fail; at gate level on the v6 main netlist: 21 pass, 5 skipped, 0 fail. Own faults: probes 2 and 3 swapped at the counter multiplexer, caught; version byte left at the v5 value, caught; leaky-node bytes shifted by one bit, caught; probe enables not forced off in reset, not caught, and cannot be: chain bits 56 to 62 are reset-type flops, so that gating is redundant. GitHub on `8c470ec`: gds, precheck, gl_test, viewer, test and docs all green. Not re-run by the lead: the layout builds and the fault-injection table. Note on area: the GHz probe synthesised to 671 µm², not the lead's earlier estimate of about 250 µm² (its 16 divider flops are reset-type flops for the gate-level test); utilisation is 82.9 %.

## 19. Version 7 (branch `v7`) — supersedes section 18 where they differ

Owner's decision, lead's design, built and checked by an agent on the branch `v7`; version 6 stays submitted at the
tag `v6-submitted` and is the fallback. Figures from that agent's runs (`results/areas_v7.txt`, `results/layout_v7.txt`,
`results/layout_v7_fallback.txt`, `results/mutation_v7.txt`, `results/cpa_sim_v7.txt`); the lead has not re-checked
them yet. Pin, chain and read map: `docs/REGISTERS.md` (v7 notes at the top, section 8 for the target).

**What changed.**

1. **Rings 14 and 15 removed** (the third and fourth plain inverter rings; rings 0 and 1 stay the identical inverter
   twin): counter codes 16 and 17 count 0, chain bits 33 and 34 have no effect.
2. **Ageing pair 2/3 removed** (pair 0/1 stays: codes 18, 19, bits 35, 36; codes 20, 21 count 0, bits 37, 38 have
   no effect). The owner's revised rule was to keep both pairs if main and fallback both stay at or below 84 %
   utilisation; the first attempt, with both pairs, reached 85.1 % (table below), so the second pair went. The
   number of ageing rings is the top's define `SP_NAGE` (default 2; 4 restores the pair), and the tests, the testbench
   generator and the structural signature read it from there.
3. **Side-channel target** (`sp_target`, `sp_sbox` in `src/sp_cells.v`; `docs/REGISTERS.md` section 8): on every
   rising board-clock edge while chain bit 60 is 1, R <= {S(ui[7:4] ^ K[7:4]), S(ui[3:0] ^ K[3:0])}, S the PRESENT
   S-box, K an 8-bit key from Python's `secrets` module in `src/sp_secret.vh` (first line: do not open before the
   experiment is done; included by `sp_core.v`; public by agreement only; SHA-256 commitment in REGISTERS.md section
   8). Cells: a key stage of eight `xor2_1` tied to the target's own `conb_1` by the key bits (the same cells for
   every key, so no cell count or name depends on it); two S-boxes of 13 cells each (the bitsliced form, 9 XOR /
   XNOR, 2 NAND2, 2 NOR2, 93.8 µm² each; evaluated exhaustively against the table before use); R as eight `dfrtp_1` on
   their own `dlclkp_1`; enable forced off in reset and while the chain shifts (R holds, nothing switches). The
   module has no output port. 588 µm² in all (synthesis).
4. **Leak amplifier** (chain bit 54): per R bit an `and2_4` (R & enable) into a long dummy wire ending in an `inv_2`
   (the area of an `inv_1`, twice its input capacitance and gate area: half the antenna ratio of the long wire).
   Steered placement: the eight loads about 110 µm from the drivers; the target itself is not steered (below).
5. **DL_HOLD** (chain bits 62:61; proposed by the agent, see "Self-listening" below) holds the read byte at
   delay-line tap byte 7, 8 or 9 whatever RADDR is, inactive while the chain shifts. It is in the source and tested
   (define `SP_HOLD=1`) but **not in the submitted build**: with it the second attempt reached 84.65 % utilisation
   (without it, attempt 3a: 84.46 %; synthesis about 60 µm² of glue). In the submitted build chain bits 61 and 62
   have no effect.
6. **Version byte 0x74** (fallback 0x7C).

**Self-listening: does the delay-line sampler see R switch?** **(ESTIMATED throughout: liberty delays of the typical
corner, the circuit-simulation tap delay and corner spread of section 13, and the floorplan of this layout; nothing
here is measured.)**

- *The sampler's window.* The launch flop toggles on the rising edge; the edge runs through the pre-delay
  (`dlygate4sd3_1`, 0.50-0.54 ns each at 0.5-3 fF in the liberty: 12 cells about 6.4 ns, 18 cells about 9.6 ns, plus
  about 0.25 ns for the buffer and the select multiplexer) and the 24 taps (53 ps each with a capture flop on the
  node, simulated): it crosses the taps 6.7-8.0 ns (DL_HI = 0) or 9.9-11.2 ns (DL_HI = 1) after the rising edge at
  the typical corner, about 1.45 times later at the slow corner and 0.7 times at the fast one. The captured position
  integrates the cells' speed over the whole window from launch to capture.
- *Rising-edge capture (DL_FALL = 0)* comes one full period after the launch: at least 15 ns at the board's 66.5 MHz
  maximum (33 ns as timed), when the edge has long passed every tap; the sampler then reads "all reached" whatever
  the supply did. *Falling-edge capture (DL_FALL = 1)* comes after the clock's high time, which can be set to the
  6.7-11.2 ns above (frequency or duty cycle, or a single short high pulse per trace). **Recommended: DL_FALL = 1.**
- *R's switching.* R is clocked by the same rising edge as the launch flop: clock gate 0.1-0.2 ns, `dfrtp_1`
  clock-to-Q 0.3-0.4 ns, `and2_4` 0.15-0.2 ns into the amplifier wire (liberty): the current pulse comes 0.4-0.8 ns
  after the edge, and the local supply dip it causes decays over roughly 1-3 ns (rail resistance with the on-chip
  capacitance). That is entirely inside the window [0, 6.7-11.2 ns] of DL_FALL = 1: full overlap. Clocking R on the
  falling edge would put its switching just after the capture, when the position is already frozen: no overlap. A
  chain bit selecting R's edge would therefore only offer the worse choice; not added. R stays on the rising edge as
  specified.
- *The input change.* When the host changes `ui_in`, the S-box outputs (R's D inputs) switch at once; that current is
  key-dependent as well. Changing `ui_in` while the clock is low keeps it outside the window, so that only R's clocked
  switching (and the amplifier's) is sampled.
- *Location matters.* The sampler responds to the supply at the cell the edge is passing; during the first 1-3 ns
  after the launch that is pre-delay cells 0-5. A dip caused by about a milliampere for a fraction of a nanosecond is
  mostly local (met1 rails 0.48 µm wide, met4 straps every 38.9 µm: a few ohms between a cell and its strap), while the
  part shared by the whole tile through the strap grid and the package is far smaller. Without steering, the target
  went to the opposite corner, 142 µm from the start of the delay line (global placement of the first attempt), near
  its input pins. The delay line starts inside the steered thermometer-pair area. The second attempt steered R and
  the amplifier drivers right beside it (just outside the ring cells): R ended 2.3 µm from pre-delay cells 0-5, but
  legalisation pushed ring 0 apart (its cells moved 30 µm on average against 19 µm in attempt 3a, the same steering
  list without the target; v6 13 µm), the thermometer pair's centroids were 20.1 µm apart (3a 15.7, v6 9.1), and the
  S-boxes stayed in the far corner with 150-180 µm nets (slew up to 1.4 ns).
  **The submitted build therefore does not steer the target** (only its amplifier loads, to make the wires long): the
  thermometer pair has priority, and the self-listening then relies on the part of the dip shared through the strap
  grid, weaker than the local part by an unknown factor **(DON'T KNOW: silicon, or a power-grid simulation)**. A
  placement-only change that could give both, untried: move the delay line's first pre-delay cells out of the
  thermometer area together with the whole target. Distances in the build table.
- *The read address.* Streaming the taps needs RADDR = `ui_in[4:0]` at 7, 8 or 9, which fixes the target's low input
  nibble (nothing left to recover there) and leaves 8 values for the high nibble: in the submitted build the chip can
  listen to itself for the high key nibble only; the low nibble needs the outside probe or the shunt, where `ui_in` is
  free. DL_HOLD would free `ui_in` while the taps stream, but it did not fit (item 5).

**Layout attempts** (LibreLane 3.0.14 through the Tiny Tapeout tools; utilisation after the post-route repair, which
detailed routing does not change; `results/layout_v7_attempt1.txt`, `results/layout_v7_attempt2.txt`,
`results/layout_v7_attempt3a.txt`; the submitted build `results/layout_v7.txt` and `results/layout_v7_fallback.txt`;
attempt 3b is the run `v7c` in the WSL run folders):

| Attempt | Removed | Also built | Main build | Fallback | Outcome |
|---|---|---|---|---|---|
| 1 | rings 14, 15 | DL_HOLD; target not steered | 85.06 % | not built | above 84 %: ageing pair 2/3 removed (owner's rule) |
| 2 | rings 14, 15, ageing pair 2/3 | DL_HOLD; R and drivers steered beside the delay line | 84.65 % | not built | above 84 %; thermometer pair 20.1 µm apart: DL_HOLD and the target steering dropped |
| 3a | rings 14, 15, ageing pair 2/3 | amplifier loads steered only; v6 steering list | 84.46 % | not built | clean, but thermometer pair 15.7 µm apart: steering regenerated |
| 3b | same | steering regenerated from this netlist's global placement, ring-0 spread 1.5 | 84.33 % | not built | clean; thermometer pair 13.3 µm |
| 3 (submitted) | same | as 3b with ring-0 spread 2.0 | 84.50 % | 79.75 % | clean; thermometer pair 10.8 µm |

**Steered placement regenerated.** Versions 5 and 6 used the steering list made from the global placement of the v5
run `v5a` (ring 0 kept where global placement put it, rings 2 and 6 interleaved beside it, heater groups near / mid /
far). With the v7 netlist global placement puts other cells there, and attempt 3a (that list unchanged) gave a
thermometer pair 15.7 µm apart (attempt 2: 20.1 µm; v6 9.1 µm). The submitted build applies the same method
(`scripts/manual_place.py`, unchanged apart from the target's loads and a spread option passed through
`make_config.py`) to the global placement of this netlist (run `v7b` = attempt 3a; global placement runs before the
steering step, so it is the same in the final run). Ring 0's own cluster is nearly full of steered cells at the v5
spread of 1.5 (13.3 µm, attempt 3b); a spread of 2.0 gives 10.8 µm (ring 0's cells moved 15.0 µm on average, v6 13.1)
for 0.17 points more utilisation (more repair buffers), and is the one submitted. The steering coordinates are
regenerated with `GPL_DEF` = that run's global placement, `TGT_DEF` the same, `SPREAD=2.0`.

**Build (submitted configuration).**

| | Main build | Fallback (no quiet heaters) |
|---|---|---|
| Flattened synthesis | 11,569 µm² (v6 11,510) | 10,844 µm² (v6 10,774) |
| Utilisation | 84.50 % (v6 82.9 %) | 79.75 % (v6 78.8 %) |
| Routing, Magic DRC, LVS, antenna | 0 | 0 |
| Setup slack, slow corner | +3.41 ns | +2.46 ns |
| Hold slack, fast corner | +0.125 ns | +0.135 ns |
| Max-slew warnings, slow corner | 153 (v6 167) | 227 (v6 77) |
| Structural check and signature (incl. target) | pass | pass (one antenna diode on an amplifier wire, allowed) |
| Local precheck | passed | passed |
| cocotb, RTL / gate level, in the form the platform's CI runs | 29 pass + 2 skipped / 26 pass + 5 skipped | same |
| Thermometer pair (ring 0 / ring 2 centroids) | 10.8 µm (v6 9.1) | 7.6 µm (v6 5.1) |

- Per block against v6 (hierarchical synthesis, `results/areas_v7.txt`): rings −229, ageing rings −184, oscillator
  multiplexers −74, glue −11, side-channel target +588 µm²; flattened +59 µm². The layout adds more than that
  (standard-cell area 13,937 against 13,673 µm²): more repair and clock buffers (repair buffers 149 / 1,100 µm²
  against 137 / 991 µm², clock buffers 30 against 24; the target's own clock gate makes a second gated clock).
- NAND4 / NOR4 rings 4.1 µm apart (v6 3.3); quiet heater groups at 22.5, 55.2 and 115.6 µm from the thermometer pair
  (v6 25.0, 77.6, 135.4: the pair moved, the mid and far groups did not); ring 0's steered cells moved 15.0 µm on
  average (v6 13.1).
- Target: R 121 µm from the delay line's first pre-delay cells (not steered, above). Amplifier wires 109-145 µm
  (driver to load), extracted 20.7-39.4 fF (mean 26.9 fF) against 0.5-2.0 fF (mean 1.4 fF) for R's own output nets,
  pins not included: with the amplifier on, every R bit that changes switches about 27 fF of wire plus an `inv_2`
  input (4.5 fF) more, against about 4 fF (its net and the driver's input pin) without **(the switched capacitance is
  VERIFIED from the extraction and the liberty pin capacitances; the resulting current ratio, roughly 6 to 8 times for
  the wire part, is ESTIMATED: the flops' internal nodes and the drivers' own capacitance are not included)**. The
  amplifier loads ended beside the delay line's start, so the amplified wires end near it.
- Leaky-node driver slews 0.260 ns at most (limit 0.75 ns; fallback 0.279 ns).
- The fallback uses the main build's steering coordinates, as in v6. Its 227 slew warnings (v6 fallback 77) are on
  flow-inserted fan-out buffers and one input buffer, the kind v6 also left; not repaired.
- **Side effect on the GHz counter-limit probe (section 18), not steered in v6 or v7:** its rings came out less
  compact (3-stage loop 61 µm cell to cell, v6 27 µm; node capacitance 5.2-8.5 fF, v6 1.9-4.1 fF). With this wiring
  the 3-stage ring is expected at about 1.95 GHz typical, 0.72 of the simulated flop limit, against 2.75 GHz (1.02) in
  v6, so at the typical corner no probe is expected beyond the limit any more (5 stages 0.61, v6 0.69) **(ESTIMATED:
  `scripts/probe_freq.py` with this run's extracted wiring, `results/layout_v7.txt`)**. Steering the four probe rings
  compact (placement only) would restore it; not done.

**Utilisation against the limit.** The submitted build is 84.50 %, half a point above the 84 % the brief set ("stop
and report above about 84 %"): every attempt with the specified content landed between 84.3 and 85.1 %. It routes
without violations (detailed routing converged to 0, as v6), meets timing at every corner with more setup margin
than v6, and passes every check; whether 84.5 % is acceptable is the lead's call **(the figures VERIFIED by the agent
in each run's flow metrics)**. The lowest clean figure seen was 84.33 % (attempt 3b, thermometer pair 13.3 µm).

**Tests.** cocotb in the platform's form: RTL 29 pass + 2 skipped (the two gate-level-only tests), gate level on the
main and the fallback netlist 26 pass + 5 skipped (the five need running rings, charge or real delays, each named in
the log). New: `test_target_sbox` (all 256 inputs and 200 random, R = S(in ^ K) only at the rising edge; the key in
`src/sp_secret.vh` checked against the commitment), `test_target_hold`, `test_target_amplifier`,
`test_target_no_leak`, `test_dl_hold` (checks that bits 61 / 62 have no effect when DL_HOLD is not built), target and
amplifier entries in the enable map and the three reset tests, the target's cells in `test_structure`. The
self-checking testbench (`test/tb_selfcheck.v`) has a section 13 for the target. R and the amplifier wires are read
through `tb.u_peek`, which is not in `tb.fst`; no test prints R or the key. Self-checking testbench: behavioural
phases 1-4 pass (225, 307, 326, 328 checks), cell models phase 4 and the v7 main netlist pass (263 checks each).

**Fault injection** (`results/mutation_v7.txt`): the 33 v6 faults that still apply and 13 new ones for the target and
DL_HOLD (plus two controls that must pass and do): 45 of 46 caught by at least one of the RTL test, the cell-model run
and the structural signature. New and caught (12): an S-box output changed, a key bit flipped in the key file (caught only
by the key-against-commitment checks: the comparison of R with S(in ^ K) reads the same file), a key bit flipped in
the wiring, R's parity on a status bit (`test_target_no_leak`, and the signature once `netcheck.py` also looked at
generic logic in the elaborated source), the target enable on bit 62, R not held while disabled, the amplifier always
on, R not reset, the S-box nibbles swapped, two amplifier wires swapped, DL_HOLD one byte off and DL_HOLD active while
shifting. Not caught, and cannot be: the target and amplifier enables not forced off in reset, redundant because chain
bits 54 and 60 are reset-type flops (as the lead found for the probe enables in v6).

**Side-channel analysis** (`host/cpa_sim.py`, `results/cpa_sim_v7.txt`; simulation with random keys made by the
script, Hamming-distance model, Gaussian noise; 90 % of 20 trials) **(ESTIMATED: a model, not a measurement)**:

| SNR per trace | 10 | 1 | 0.1 | 0.01 | 0.001 |
|---|---|---|---|---|---|
| Whole key, `ui_in` free (probe, shunt) | 23 | 91 | 256 | 2,896 | 32,768 |
| High nibble, delay-line streaming (RADDR fixed) | 16 | 32 | 256 | 2,048 | 32,768 |

The traces needed scale as about 30 / SNR. What SNR each method reaches on this chip is **(DON'T KNOW: the
measurement)**; the amplifier raises the switched capacitance per R bit from about 4 fF to about 35 fF.

**CI.** The platform's CI on commit `34a779c` (the RTL, tests and flow configuration of this section; later commits add
documentation, results and the analysis script only): gds, precheck, gl_test, viewer, test and docs all succeeded
**(VERIFIED by the agent: GitHub's actions API for the branch `v7`)**.

**Not established.** Whether any of the three methods sees R at all, and at what SNR **(DON'T KNOW until silicon)**;
how much of the supply dip reaches the delay line from the unsteered target (local versus shared part,
**DON'T KNOW**); the delay-line timing figures rest on liberty delays and the simulated corner spread **(ESTIMATED)**.
