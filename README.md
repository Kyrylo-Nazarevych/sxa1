![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# SXA-1: Standard-cell Sensor eXploration Array (Tiny Tapeout, SKY130, 1×1 tile)

A test chip full of small structures built from ordinary standard cells that react to their surroundings, behind a
deliberately small read-out. Nothing on it is a finished sensor. The point is to measure, on real silicon, how each
structure responds to temperature, supply voltage, heat applied on the chip itself, neighbouring activity and time,
and to find out afterwards which of them make useful sensors.

On the chip:

- **14 ring oscillators** of different cell types, including the two pairs whose ratios separate temperature from
  supply voltage, two stacked "starved" rings, a self-timed ring and a long-wire ring (v7: the third and fourth plain
  inverter rings removed).
- **An ageing pair:** one ring stressed, its twin resting (v7: the second pair removed; with it the layout reached
  85.1 % utilisation).
- **A delay-line sampler** that catches nanosecond supply dips, streamed to the pins.
- **Heaters:** 12 quiet units (two tri-state drivers fighting on one node: steady current, no switching) and 8 noisy
  units (GHz ring oscillators), in groups near, mid-way and far from the thermometer rings.
- **64 leaky nodes:** charge left floating on a gate, read out as time-to-flip.
- **40 latches** released from a forced state, and oscillating-release latches.
- **A long-wire coupling pair, a Galois ring oscillator and a beat flop** (its samples go to a pin; the host counts
  1s and transitions).
- **A GHz counter-limit probe:** four short rings of 3, 5, 7 and 9 stages, each divided by 16 by a ripple of toggle
  flops, to find where a counter flop stops dividing correctly and how that moves with temperature and supply.
- **A side-channel target** (v7): two PRESENT S-boxes with a secret 8-bit key into a register that never reaches a
  pin, with a switchable leak amplifier, for a key-recovery experiment by the chip's own delay-line sampler, a
  near-field probe or a supply shunt. The key is in the public source and secret only by agreement
  (`docs/REGISTERS.md` section 8; analysis script `host/cpa_sim.py`).
- **The read-out:** two 16-bit counters sharing one gate (sensor and twin, or either against the board clock / 2), a
  63-bit configuration chain, divided oscillators and raw levels on pins so an FPGA can do its own timing and
  filtering.

Everything is off after reset. The chip divides and counts what is too fast for the pins; all filtering, statistics
and calibration happen on the host.

| Where | What |
| --- | --- |
| `docs/info.md` | Tiny Tapeout datasheet page: how it works, first contact with the demo board. |
| `docs/REGISTERS.md` | Pin map and configuration-chain map. |
| `ARCHITECTURE.md` | Design rules, the reasoning, circuit-simulation results, build history and the as-built figures (sections 15 to 19 are current; 19 is version 7). |
| `host/` | `cpa_sim.py`: correlation power analysis for the side-channel target (simulation, and ranked key guesses from recorded traces). |
| `src/` | Verilog (`sp_core.v` read-out, `sp_cells.v` hand-instantiated structures and their behavioural stand-ins, `sp_secret.vh` the target's key: do not open it before the key-recovery experiment is done), flow configuration (`config.json`; `config_fallback.json` builds without the quiet heaters). |
| `test/` | cocotb test as the platform's CI runs it (RTL and gate level), plus a self-checking Verilog testbench. |
| `spice/` | Circuit simulations of the cells (ngspice, SKY130 models): scripts and result tables. |
| `scripts/`, `results/` | Build, area, structural-check and fault-injection scripts; their results. |

Built with LibreLane 3.0.14 through the Tiny Tapeout tools for the TTSKY26d shuttle. Version 7 (this branch;
`ARCHITECTURE.md` section 19), local build: 84.5 % utilisation (fallback 79.8 %), no routing, DRC, LVS or antenna
errors, timing met at all corners, local precheck passed. Version 6 (82.9 %), the submitted design, is at the tag
`v6-submitted`; version 5 (81.4 %) at `v5-verified`.
