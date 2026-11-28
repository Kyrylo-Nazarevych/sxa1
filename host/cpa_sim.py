#!/usr/bin/env python3
"""cpa_sim.py - correlation power analysis (CPA) for the SXA-1 v7 side-channel target.

The target (ARCHITECTURE.md section 19, docs/REGISTERS.md section 8, docs/info.md "Key-recovery experiment"):
on every rising clock edge while it is enabled,

    R <= {S(x[7:4] ^ K[7:4]), S(x[3:0] ^ K[3:0])}

with x = ui_in (the host's input byte), K the 8-bit secret key and S the 4-bit PRESENT S-box.  R itself is never
visible; what leaks is the current drawn when R's bits change.  The model used here is the Hamming distance of R
between two consecutive edges, nibble by nibble:

    HD_n = HW( S(x_prev,n ^ k_n) XOR S(x_n ^ k_n) )        n = 0 (low nibble), 1 (high nibble)

and a trace (one per clock edge, one or more samples) is  a * (HD_0 + HD_1) + noise.  CPA correlates the measured
samples with the predicted HD_n for each of the 16 guesses of k_n and ranks the guesses; the two nibbles are attacked
separately (16 + 16 guesses instead of 256), the other nibble's switching acting as noise.

Two uses:

1. Simulation (no arguments):  how many traces are needed to recover the key at several signal-to-noise ratios.
   A random key is made in this script (never the chip's key, which is not read here).  SNR = variance of the
   leaking signal a * (HD_0 + HD_1) / variance of the noise, per trace, at the best sample.
       python host/cpa_sim.py [--snr 10 1 0.1 0.01 0.001] [--trials 20] [--seed 1] [--mode random|raddr8]
   --mode raddr8 simulates streaming the delay-line taps in the submitted build: the read address ui_in[4:0] must
   then stay at a tap byte (here 8), so the low nibble's input never changes (nothing to recover there) and the high
   nibble sees only 8 inputs.  With a near-field probe or a supply shunt, or in a build with the DL_HOLD option
   (SP_HOLD=1, chain bits 62:61), ui_in is free: --mode random.

2. Real traces:  ranked key guesses from recorded data.
       python host/cpa_sim.py --traces measurement.npz [--signed]
   The .npz file holds  inputs  (N,) the ui_in byte applied before each recorded rising edge,  traces  (N,) or (N, S)
   the samples of each edge (one number per edge for the delay-line method, a waveform for a probe or shunt), and
   optionally  prev  (N,) the input before each one (default: the previous entry of inputs; the first trace is then
   dropped) and  groups  (N,) labels whose means are removed group by group (for the delay line: the launch
   polarity, which alternates every clock; see edge_position()).  The same is available as the function
   rank_key_guesses() for use from a notebook.

Requires Python 3 and NumPy.
"""
import argparse
import secrets
import sys

import numpy as np

PRESENT = np.array([0xC, 0x5, 0x6, 0xB, 0x9, 0x0, 0xA, 0xD, 0x3, 0xE, 0xF, 0x8, 0x4, 0x7, 0x1, 0x2], dtype=np.uint8)
HW4 = np.array([bin(v).count("1") for v in range(16)], dtype=np.int8)
GUESS = np.arange(16, dtype=np.uint8)


# ------------------------------------------------------------------------------------------------ leakage model
def nibbles(x):
    """(low, high) nibbles of an array of input bytes."""
    x = np.asarray(x, dtype=np.uint8)
    return x & 15, x >> 4


def predict_hd(prev, cur, nib):
    """Predicted Hamming distance of R's nibble `nib` (0 low, 1 high) for every key guess: array (16, N)."""
    p = nibbles(prev)[nib][None, :]
    c = nibbles(cur)[nib][None, :]
    g = GUESS[:, None]
    return HW4[PRESENT[p ^ g] ^ PRESENT[c ^ g]]


def true_hd(prev, cur, key):
    """The Hamming distance of the whole R for a known key (simulation): array (N,)."""
    k = np.uint8(key)
    r0 = (PRESENT[(np.asarray(prev, np.uint8) >> 4) ^ (k >> 4)] << 4) | PRESENT[(np.asarray(prev, np.uint8) & 15) ^ (k & 15)]
    r1 = (PRESENT[(np.asarray(cur, np.uint8) >> 4) ^ (k >> 4)] << 4) | PRESENT[(np.asarray(cur, np.uint8) & 15) ^ (k & 15)]
    return HW4[(r0 ^ r1) & 15] + HW4[(r0 ^ r1) >> 4]


# ------------------------------------------------------------------------------------------------ CPA
class CPA:
    """Running sums for the correlation of each nibble guess with each trace sample, so traces can be added in
    chunks (memory stays small for millions of traces)."""

    def __init__(self, nsamples=1):
        self.n = 0
        self.st = np.zeros(nsamples)
        self.stt = np.zeros(nsamples)
        self.sp = np.zeros((2, 16))
        self.spp = np.zeros((2, 16))
        self.spt = np.zeros((2, 16, nsamples))

    def add(self, prev, cur, traces):
        t = np.asarray(traces, dtype=float)
        if t.ndim == 1:
            t = t[:, None]
        self.n += t.shape[0]
        self.st += t.sum(0)
        self.stt += (t * t).sum(0)
        for nib in (0, 1):
            p = predict_hd(prev, cur, nib).astype(float)            # (16, N)
            self.sp[nib] += p.sum(1)
            self.spp[nib] += (p * p).sum(1)
            self.spt[nib] += p @ t                                   # (16, S)

    def corr(self):
        """Correlation, array (2 nibbles, 16 guesses, samples)."""
        n = self.n
        mt, mp = self.st / n, self.sp / n
        vt = np.maximum(self.stt / n - mt * mt, 1e-30)
        vp = np.maximum(self.spp / n - mp * mp, 1e-30)
        cov = self.spt / n - mp[:, :, None] * mt[None, None, :]
        return cov / np.sqrt(vp[:, :, None] * vt[None, None, :])

    def scores(self, signed=False):
        """Score per nibble and guess: the largest correlation over the samples (signed: the largest positive one,
        for a model whose sign is known; otherwise the largest magnitude)."""
        c = self.corr()
        return c.max(2) if signed else np.abs(c).max(2)


def rank_key_guesses(inputs, traces, prev=None, groups=None, signed=False):
    """Ranked key guesses from recorded traces (use 2 of the module docstring).

    inputs : (N,) ui_in byte applied before each recorded rising edge
    traces : (N,) or (N, S) the samples recorded for each edge
    prev   : (N,) the input before each edge; default inputs[i-1] (the first trace is then dropped)
    groups : (N,) optional labels; each group's mean is removed from its traces (e.g. the delay-line launch polarity)
    signed : rank by the largest positive correlation instead of the largest magnitude
    Returns (keys, scores, per_nibble): keys = the 256 key bytes, best first; scores = their combined score (sum of
    the two nibble scores); per_nibble = [(guesses best first, their scores) for the low and the high nibble]."""
    x = np.asarray(inputs, dtype=np.uint8)
    t = np.asarray(traces, dtype=float)
    if t.ndim == 1:
        t = t[:, None]
    if prev is None:
        prev, x, t = x[:-1], x[1:], t[1:]
        groups = None if groups is None else np.asarray(groups)[1:]
    else:
        prev = np.asarray(prev, dtype=np.uint8)
    if groups is not None:
        t = t.copy()
        for gv in np.unique(groups):
            m = groups == gv
            t[m] -= t[m].mean(0)
    cpa = CPA(t.shape[1])
    for i in range(0, len(x), 1 << 16):
        cpa.add(prev[i:i + (1 << 16)], x[i:i + (1 << 16)], t[i:i + (1 << 16)])
    s = cpa.scores(signed)
    per = [(np.argsort(-s[nib]), np.sort(s[nib])[::-1]) for nib in (0, 1)]
    full = s[1][:, None] + s[0][None, :]                             # [k_high, k_low]
    order = np.argsort(-full, axis=None)
    keys = np.array([(o // 16) << 4 | (o % 16) for o in order])
    return keys, full.reshape(-1)[order], per


def edge_position(tap_byte, addr):
    """Delay-line read-out to a trace sample.  tap_byte: the byte read at delay-line address addr (7, 8 or 9; with
    DL_HOLD the held one).  Tap i is inverted i + 1 times, so a reached tap reads the launch value cq XOR ((i+1) & 1)
    and an unreached one the opposite.  Returns (position, polarity): position = number of the byte's 8 taps that
    agree with its first tap (a thermometer count, robust to a single bubble; 8 = the edge is beyond this byte or
    has not reached it), polarity = the launch value implied by the first tap (use it as the group label: rising
    and falling launches have different delays).  Arrays are accepted."""
    b = np.asarray(tap_byte, dtype=np.uint8)
    t0 = 8 * (int(addr) - 7)
    bits = np.stack([((b >> i) & 1) ^ ((t0 + i + 1) & 1) for i in range(8)], -1)
    return (bits == bits[..., :1]).sum(-1), bits[..., 0]


# ------------------------------------------------------------------------------------------------ simulation
def make_inputs(rng, n, mode):
    """n + 1 input bytes: uniformly random (mode random: DL_HOLD or a probe / shunt, ui_in free), or with the read
    address held at tap byte 8 on ui_in[4:0] (mode raddr8: streaming the delay line without DL_HOLD)."""
    if mode == "raddr8":
        return ((rng.integers(0, 8, n + 1) << 5) | 8).astype(np.uint8)
    return rng.integers(0, 256, n + 1).astype(np.uint8)


def simulate_trial(rng, snr, checkpoints, mode="random", key=None, chunk=1 << 17):
    """One simulated attack: a random key (never the chip's), traces = HD(R) + Gaussian noise at the given SNR.
    Returns (success of both nibbles, of the low nibble, of the high nibble) at each checkpoint (boolean arrays)."""
    if key is None:
        key = int(rng.integers(0, 256))
    nmax = int(max(checkpoints))
    x = make_inputs(rng, nmax, mode)
    # signal variance: Var(HD_0 + HD_1) = 2 for independent uniform inputs (each R bit flips with probability 1/2);
    # computed from the inputs themselves so that the raddr8 mode (low nibble constant) is handled too
    sig = true_hd(x[:-1], x[1:], key).astype(float)
    sigma = np.sqrt(max(sig.var(), 1e-12) / snr)
    cpa = CPA(1)
    ok_all, ok_lo, ok_hi = [], [], []
    done = 0
    for cp in sorted(int(c) for c in checkpoints):
        while done < cp:
            m = min(chunk, cp - done)
            sl = slice(done, done + m)
            t = sig[sl] + rng.normal(0.0, sigma, m)
            cpa.add(x[:-1][sl], x[1:][sl], t)
            done += m
        s = cpa.scores(signed=True)                                   # the model's sign is known here
        lo = int(np.argmax(s[0])) == (key & 15)
        hi = int(np.argmax(s[1])) == (key >> 4)
        ok_all.append(lo and hi)
        ok_lo.append(lo)
        ok_hi.append(hi)
    return np.array(ok_all), np.array(ok_lo), np.array(ok_hi)


def traces_needed(snr, trials, rng, mode="random", start=16, cap=1 << 22, target=0.9):
    """Smallest number of traces (on a grid of factors of sqrt(2)) at which at least `target` of the trials recover
    the key (both nibbles), and the same for each nibble alone; None if not reached by `cap`."""
    grid = []
    v = float(start)
    while v <= cap:
        grid.append(int(round(v)))
        v *= 2 ** 0.5
    grid = sorted(set(grid))
    # simulate in stages so that easy SNRs do not run to the cap
    found = {"key": None, "low": None, "high": None}
    lo_g = 0
    while lo_g < len(grid):
        hi_g = min(len(grid), lo_g + 8)
        cps = grid[: hi_g]
        res = [simulate_trial(rng, snr, cps, mode) for _ in range(trials)]
        rate = {name: np.mean([r[i] for r in res], axis=0) for i, name in enumerate(("key", "low", "high"))}
        for name in found:
            if found[name] is None:
                hit = np.nonzero(rate[name] >= target)[0]
                if len(hit):
                    found[name] = cps[hit[0]]
        if found["key"] is not None or (mode == "raddr8" and found["high"] is not None):
            break
        lo_g = hi_g
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--snr", type=float, nargs="+", default=[10, 1, 0.1, 0.01, 0.001])
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--seed", type=int, default=None, help="random seed of the simulation (default: fresh)")
    ap.add_argument("--mode", choices=["random", "raddr8"], default="random")
    ap.add_argument("--cap", type=int, default=1 << 22, help="most traces simulated per trial")
    ap.add_argument("--traces", help=".npz file of recorded traces: rank the key guesses instead of simulating")
    ap.add_argument("--signed", action="store_true", help="real traces: rank by positive correlation only")
    a = ap.parse_args()
    if a.traces:
        d = np.load(a.traces)
        keys, sc, per = rank_key_guesses(d["inputs"], d["traces"], d["prev"] if "prev" in d else None,
                                         d["groups"] if "groups" in d else None, a.signed)
        print(f"{len(d['inputs'])} traces from {a.traces}")
        for nib, name in ((0, "low"), (1, "high")):
            g, s = per[nib]
            print(f"{name} nibble, best guesses: " + "  ".join(f"{int(k):x} ({v:.4f})" for k, v in zip(g[:5], s[:5])))
        print("key bytes, best first: " + "  ".join(f"{int(k):02x} ({v:.4f})" for k, v in zip(keys[:8], sc[:8])))
        return
    rng = np.random.default_rng(a.seed if a.seed is not None else secrets.randbits(64))
    print(f"CPA on R = S(x ^ K) per nibble, Hamming-distance model, Gaussian noise; mode {a.mode}; "
          f"{a.trials} trials per SNR, each with its own random key (not the chip's)")
    print(f"traces needed for >= 90 % of the trials to rank the right guess first (grid steps of sqrt 2; "
          f"'> {a.cap}' = not reached)")
    if a.mode == "raddr8":
        print("(raddr8: the low nibble's input never changes, so neither it nor the whole key can be recovered this way;"
              " SNR here is that of the high nibble alone, the only part that switches)")
    print(f"{'SNR':>8s} {'whole key':>12s} {'low nibble':>12s} {'high nibble':>12s}")
    for snr in a.snr:
        f = traces_needed(snr, a.trials, rng, a.mode, cap=a.cap)
        fmt = lambda v: f"{v:12d}" if v is not None else f"{'> ' + str(a.cap):>12s}"
        if a.mode == "raddr8":
            print(f"{snr:8g} {'n/a':>12s} {'n/a':>12s} {fmt(f['high'])}")
        else:
            print(f"{snr:8g} {fmt(f['key'])} {fmt(f['low'])} {fmt(f['high'])}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
