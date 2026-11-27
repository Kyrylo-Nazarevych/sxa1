#!/usr/bin/env python3
"""Summaries from results/*.csv (run locally: python3 analyze.py <results dir>). Prints tables,
writes ring_sensitivity.csv and ring_pairs.csv next to the inputs."""
import csv, math, sys, os, itertools
from collections import defaultdict

R = sys.argv[1] if len(sys.argv) > 1 else 'results'
AREA = {'inv_1': 3.7536, 'inv_2': 3.7536, 'inv_4': 6.256, 'inv_8': 11.2608, 'inv_16': 20.0192,
        'nand2_1': 3.7536, 'nand2_2': 6.256, 'nand2_4': 11.2608, 'nand2_8': 20.0192,
        'einvp_1': 6.256, 'einvp_2': 8.7584, 'einvp_4': 13.7632, 'einvp_8': 22.5216,
        'einvn_1': 6.256, 'einvn_2': 8.7584, 'einvn_4': 13.7632, 'einvn_8': 22.5216,
        'nor2_1': 3.7536, 'nor4_1': 6.256, 'nand4_1': 6.256, 'dlygate4sd3_1': 10.0096,
        'clkdlybuf4s50_1': 10.0096, 'xor2_1': 8.7584, 'dfxtp_1': 20.0192, 'ebufn_1': 10.0096,
        'lpflow_bleeder_1': 7.5072}


def rd(fn):
    p = os.path.join(R, fn)
    if not os.path.exists(p):
        return []
    out = []
    for r in csv.DictReader(open(p)):
        for k, v in r.items():
            try:
                r[k] = float(v)
            except (ValueError, TypeError):
                pass
        out.append(r)
    return out


def f(x, d=3):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return 'n/a'
    if x == 0:
        return '0'
    if abs(x) >= 1000 or abs(x) < 0.01:
        return f'{x:.{d}g}'
    return f'{x:.{d}g}'


def table(head, rows):
    print('| ' + ' | '.join(head) + ' |')
    print('|' + '---|' * len(head))
    for r in rows:
        print('| ' + ' | '.join(str(x) for x in r) + ' |')
    print()


def key(r, *ks):
    return tuple(r[k] for k in ks)


# ------------------------------------------------------------------ rings
def rings():
    rows = [r for r in rd('rings.csv') if r['nand'] == 'nand2_1']
    if not rows:
        return
    idx = {(r['type'], r['corner'], r['temp'], r['vdd']): r for r in rows}
    types = []
    for r in rows:
        if r['type'] not in types:
            types.append(r['type'])
    sens = []
    for t in types:
        for c in ('tt', 'ss', 'ff'):
            g = lambda T, V: idx.get((t, c, float(T), float(V)), {}).get('f_MHz', float('nan'))
            f0 = g(25, 1.8)
            tc = (g(35, 1.8) - g(15, 1.8)) / 20 / f0 * 100
            vc = (g(25, 1.85) - g(25, 1.75)) / 100 / f0 * 100
            # sign changes of df/dT along temperature at every supply
            temps = [-20, 15, 25, 35, 85, 125]
            signs = set()
            flips = []
            for V in (1.6, 1.75, 1.8, 1.85, 1.95):
                fs = [g(T, V) for T in temps]
                ds = [b - a for a, b in zip(fs, fs[1:])]
                sg = [d > 0 for d in ds if not math.isnan(d)]
                signs.update(sg)
                if len(set(sg)) > 1:
                    flips.append(V)
            tc_hot = (g(125, 1.8) - g(85, 1.8)) / 40 / g(105, 1.8) * 100 if False else \
                (g(125, 1.8) - g(85, 1.8)) / 40 / f0 * 100
            tc_cold = (g(15, 1.8) - g(-20, 1.8)) / 35 / f0 * 100
            vc_lo = (g(25, 1.75) - g(25, 1.6)) / 150 / f0 * 100
            r0 = idx.get((t, c, 25.0, 1.8), {})
            sens.append(dict(type=t, N=int(r0.get('N', 0)), corner=c, f_MHz=f0, I_uA=r0.get('I_uA'),
                             tc_pct_per_K=tc, vc_pct_per_mV=vc, tc_cold=tc_cold, tc_hot=tc_hot,
                             vc_low=vc_lo,
                             f_min=min(g(T, V) for T in temps for V in (1.6, 1.75, 1.8, 1.85, 1.95)),
                             f_max=max(g(T, V) for T in temps for V in (1.6, 1.75, 1.8, 1.85, 1.95)),
                             tc_sign_change=('yes at V=' + ','.join(str(v) for v in flips)) if flips else 'no'))
    with open(os.path.join(R, 'ring_sensitivity.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(sens[0].keys()))
        w.writeheader()
        w.writerows(sens)
    print('### Rings (nominal 25 C, 1.80 V; TC from 15/35 C, VC from 1.75/1.85 V)')
    table(['ring', 'N', 'corner', 'f MHz', 'I uA', 'TC %/K', 'VC %/mV', 'TC -20..15', 'TC 85..125',
           'f range MHz (all T,V)', 'TC sign change'],
          [[s['type'], s['N'], s['corner'], f(s['f_MHz'], 4), f(s['I_uA']), f(s['tc_pct_per_K']),
            f(s['vc_pct_per_mV']), f(s['tc_cold']), f(s['tc_hot']),
            f"{f(s['f_min'])}-{f(s['f_max'])}", s['tc_sign_change']] for s in sens])
    # pairs at tt
    tt = {s['type']: s for s in sens if s['corner'] == 'tt'}
    pr = []
    for a, b in itertools.combinations(tt, 2):
        ai, bi = tt[a]['tc_pct_per_K'] / 100, tt[a]['vc_pct_per_mV'] / 100
        aj, bj = tt[b]['tc_pct_per_K'] / 100, tt[b]['vc_pct_per_mV'] / 100
        det = ai * bj - aj * bi
        s = 1e-5
        if det == 0:
            continue
        # inverse [[bj,-bi],[-aj,ai]]/det : dT = (bj*x - bi*y)/det
        sT = s * math.hypot(bj, bi) / abs(det)
        sV = s * math.hypot(aj, ai) / abs(det)
        da, db = ai - aj, bi - bj
        pr.append(dict(ring_a=a, ring_b=b, ratio_TC_pct_per_K=da * 100, ratio_VC_pct_per_mV=db * 100,
                       coef_ratio_a_K_per_mV=bi / ai if ai else float('nan'),
                       coef_ratio_b_K_per_mV=bj / aj if aj else float('nan'),
                       solve_sigma_T_mK=sT * 1e3, solve_sigma_V_uV=sV * 1e3,
                       ratio_only_sigma_T_mK=math.sqrt(2) * s / abs(da) * 1e3 if da else float('inf'),
                       ratio_supply_error_K_per_mV=db / da if da else float('inf')))
    pr.sort(key=lambda p: p['solve_sigma_T_mK'] * p['solve_sigma_V_uV'])
    with open(os.path.join(R, 'ring_pairs.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(pr[0].keys()))
        w.writeheader()
        w.writerows(pr)
    print('### Best pairs (tt, solving both rings for dT and dV, 1e-5 per count)')
    table(['A', 'B', 'sigma T (mK)', 'sigma V (uV)', 'ratio TC %/K', 'ratio VC %/mV', 'ratio K error per mV'],
          [[p['ring_a'], p['ring_b'], f(p['solve_sigma_T_mK']), f(p['solve_sigma_V_uV']),
            f(p['ratio_TC_pct_per_K']), f(p['ratio_VC_pct_per_mV']), f(p['ratio_supply_error_K_per_mV'])]
           for p in pr[:10]])
    best_ratio = sorted(pr, key=lambda p: abs(p['ratio_supply_error_K_per_mV']))[:8]
    print('### Ratio thermometers least sensitive to supply (tt)')
    table(['A', 'B', 'ratio TC %/K', 'ratio VC %/mV', 'K error per mV', 'ratio sigma T mK'],
          [[p['ring_a'], p['ring_b'], f(p['ratio_TC_pct_per_K']), f(p['ratio_VC_pct_per_mV']),
            f(p['ratio_supply_error_K_per_mV']), f(p['ratio_only_sigma_T_mK'])] for p in best_ratio])
    # corner robustness of the top pairs
    print('### Top pairs at all corners (solve sigma T mK / sigma V uV)')
    rows2 = []
    for p in pr[:6]:
        cells = []
        for c in ('tt', 'ss', 'ff'):
            S = {s['type']: s for s in sens if s['corner'] == c}
            ai, bi = S[p['ring_a']]['tc_pct_per_K'] / 100, S[p['ring_a']]['vc_pct_per_mV'] / 100
            aj, bj = S[p['ring_b']]['tc_pct_per_K'] / 100, S[p['ring_b']]['vc_pct_per_mV'] / 100
            det = ai * bj - aj * bi
            cells.append(f"{f(1e-5 * math.hypot(bj, bi) / abs(det) * 1e3)} / {f(1e-5 * math.hypot(aj, ai) / abs(det) * 1e3)}")
        rows2.append([p['ring_a'], p['ring_b']] + cells)
    table(['A', 'B', 'tt', 'ss', 'ff'], rows2)
    # noisy heaters
    nz = [r for r in rd('rings.csv') if r['nand'] != 'nand2_1']
    if nz:
        print('### Noisy heaters (short rings; current incl. enable NAND)')
        out = []
        for r in nz:
            if r['vdd'] in (1.6, 1.8, 1.95) and r['temp'] in (-20.0, 25.0, 125.0):
                a = AREA[r['type']] * r['N'] + AREA[r['nand']]
                out.append([f"{r['type']} x{int(r['N'])}+{r['nand']}", r['corner'], int(r['temp']), r['vdd'],
                            f(r['f_MHz'], 4), f(r['I_uA'] / 1e3), f(r['P_uW'] / 1e3), f(r['I_uA'] / 1e3 / a * 1e3), f(a)])
        table(['ring', 'corner', 'T', 'V', 'f MHz', 'I mA', 'P mW', 'uA per um2', 'area um2'], out)


def leakrings():
    rows = rd('leakrings.csv')
    if not rows:
        return
    print('### Leakage-limited rings')
    table(['type', 'N', 'lib', 'corner', 'T', 'V', 'f Hz', 'I uA', 'note'],
          [[r['type'], int(r['N']), r['lib'], r['corner'], int(r['temp']), r['vdd'],
            f(r['f_MHz'] * 1e6 if isinstance(r['f_MHz'], float) else float('nan')),
            f(r['I_uA']), r.get('err', '')] for r in rows
           if r['vdd'] in (1.6, 1.8, 1.95)])
    # sensitivities tt
    for t in sorted(set(r['type'] for r in rows)):
        idx = {(r['corner'], r['temp'], r['vdd']): r['f_MHz'] for r in rows if r['type'] == t and r['lib'] == 'dif'}
        try:
            f0 = idx[('tt', 25.0, 1.8)]
            tc = (math.log(idx[('tt', 35.0, 1.8)]) - math.log(idx[('tt', 15.0, 1.8)])) / 20 * 100
            vc = (math.log(idx[('tt', 25.0, 1.85)]) - math.log(idx[('tt', 25.0, 1.75)])) / 100 * 100
            print(f'{t}: tt nominal {f0 * 1e6:.4g} Hz, TC {tc:.3g} %/K (log-derivative), VC {vc:.3g} %/mV')
        except (KeyError, ValueError, TypeError):
            print(t, 'no sensitivities (missing points)')
    print()


def leaky():
    rows = rd('leaky.csv')
    if not rows:
        return
    print('### Leaky node retention (flip after disable, data input flipped), seconds')
    vs = ['einvp_plain', 'einvp_load2', 'einvp_bleeder', 'ebufn_plain']
    for lib in ('dif', 'raw'):
        out = []
        for v in vs:
            for st in (1, 0):
                for c in ('tt', 'ss', 'ff'):
                    vals = []
                    for T in (-20, 25, 85, 125):
                        m = [r for r in rows if r['variant'] == v and r['state'] == st and r['lib'] == lib
                             and r['corner'] == c and r['temp'] == T and r['vdd'] == 1.8 and r['after_disable'] == 'flip']
                        vals.append(m[0]['t_ret_s'] if m else float('nan'))
                    rat = [((a / b) ** (10 / dt)) if a == a and b == b and b > 0 else float('nan')
                           for a, b, dt in ((vals[1], vals[2], 60), (vals[2], vals[3], 40))]
                    out.append([v, st, c] + [f(x) for x in vals] + [f(x) for x in rat])
        print(f'lib={lib} (dif = junction areas estimated, raw = cell netlist as shipped), 1.80 V')
        table(['variant', 'state', 'corner', '-20 C', '25 C', '85 C', '125 C', 'ratio/10K 25-85', 'ratio/10K 85-125'], out)
    out = []
    for st in (1, 0):
        for c in ('tt', 'ss', 'ff'):
            for T in (-20, 25, 85, 125):
                vals = []
                for V in (1.6, 1.8, 1.95):
                    m = [r for r in rows if r['variant'] == 'einvp_plain' and r['state'] == st and r['lib'] == 'dif'
                         and r['corner'] == c and r['temp'] == T and r['vdd'] == V and r['after_disable'] == 'flip']
                    vals.append(m[0]['t_ret_s'] if m else float('nan'))
                out.append([st, c, T] + [f(x) for x in vals])
    print('einvp_plain, dif: supply dependence')
    table(['state', 'corner', 'T', '1.60 V', '1.80 V', '1.95 V'], out)
    hold = [r for r in rows if r['after_disable'] == 'hold']
    print('hold (data input unchanged after disable): ' + '; '.join(
        f"{r['variant']} s{int(r['state'])} {r['lib']} {int(r['temp'])}C: {'flip ' + f(r['t_ret_s']) + ' s' if r['t_ret_s'] == r['t_ret_s'] else 'no flip, node ' + f(r['v_end']) + ' V'}"
        for r in hold if r['variant'] == 'einvp_plain'))
    print()


def heat():
    rows = rd('heat_dc.csv')
    if not rows:
        return
    print('### Quiet heaters, DC (enabled); current and power per cell area')
    out = []
    for name in dict.fromkeys(r['cell'] for r in rows):
        parts = name.split('+')
        a = sum(AREA[p] for p in parts)
        for c, T, V in (('tt', 25, 1.8), ('ss', -20, 1.6), ('ss', 125, 1.6), ('ff', -20, 1.95), ('ff', 125, 1.95), ('tt', 125, 1.8), ('tt', -20, 1.8)):
            m = [r for r in rows if r['cell'] == name and r['enabled'] == 1 and r['corner'] == c and r['temp'] == T and r['vdd'] == V]
            off = [r for r in rows if r['cell'] == name and r['enabled'] == 0 and r['corner'] == c and r['temp'] == T and r['vdd'] == V]
            if m:
                r = m[0]
                out.append([name, f(a), c, T, V, f(r['I_mA']), f(r['P_mW']), f(r['I_mA'] / a * 1e3),
                            f(r['P_mW'] / a * 1e3), f(r['v_out']), f(off[0]['I_mA'] * 1e6) if off else '-',
                            f(1.0 / r['I_mA'], 2) if r['I_mA'] > 0 else '-'])
    table(['cell', 'area um2', 'corner', 'T', 'V', 'I mA', 'P mW', 'uA/um2', 'uW/um2', 'V out', 'I off nA', 'cells per 1 mA'], out)
    st = rd('heat_settle.csv')
    if st:
        print('### Heater electrical settling (current within 1 % of its final value)')
        table(['cell', 'corner', 'T', 'V', 'I on mA', 'I off mA', 'on settle ps', 'off settle ps'],
              [[r['cell'], r['corner'], int(r['temp']), r['vdd'], f(r['I_on_mA']), f(r['I_off_mA']),
                f(r['t_on_settle_1pct_ps']), f(r['t_off_settle_to_1pct_of_on_ps'])] for r in st])


def latch():
    rows = rd('latch.csv')
    if not rows:
        return
    print('### Latch release: resolution time vs mismatch; tau from slope over dC <= 0.1 fF')
    out = []
    for v in ('plain', 'osc_2', 'osc_4'):
        for c in ('tt', 'ss', 'ff'):
            for T in (-20, 25, 85, 125):
                for V in (1.6, 1.8, 1.95):
                    m = sorted([r for r in rows if r['variant'] == v and r['corner'] == c and r['temp'] == T and r['vdd'] == V],
                               key=lambda r: r['dC_fF'])
                    pts = [(math.log(r['dC_fF']), r['t_res_ps']) for r in m if r['dC_fF'] <= 0.1001 and r['t_res_ps'] == r['t_res_ps']]
                    tau = float('nan')
                    if len(pts) >= 3:
                        n = len(pts); mx = sum(p[0] for p in pts) / n; my = sum(p[1] for p in pts) / n
                        sl = sum((p[0] - mx) * (p[1] - my) for p in pts) / sum((p[0] - mx) ** 2 for p in pts)
                        tau = -sl
                    tr = {round(r['dC_fF'], 4): r['t_res_ps'] for r in m}
                    no = {round(r['dC_fF'], 4): r.get('n_osc') for r in m}
                    win = ''.join('q' if r.get('winner') == 'q' else 'b' for r in m)
                    if v == 'plain' or (T in (-20, 25, 125)):
                        out.append([v, c, T, V, f(tau), f(tr.get(0.001)), f(tr.get(0.01)), f(tr.get(0.1)), f(tr.get(1.0)),
                                    '/'.join(str(int(no.get(x))) if no.get(x) == no.get(x) and no.get(x) is not None else '?' for x in (0.001, 0.01, 0.1, 1.0)), win])
    table(['variant', 'corner', 'T', 'V', 'tau ps', 't_res 0.001fF ps', '0.01fF', '0.1fF', '1fF', 'n_osc (0.001/0.01/0.1/1 fF)', 'winner by dC (q=expected)'], out)


def delay():
    rows = rd('delayline.csv')
    if not rows:
        return
    print('### Delay line: ps per stage and supply sensitivity')
    out = []
    for v in ('inv_1', 'inv_1_flop', 'clkdlybuf4s50_1'):
        for c in ('tt', 'ss', 'ff'):
            for T in (-20, 25, 85, 125):
                g = {r['vdd']: r['ps_per_stage'] for r in rows if r['variant'] == v and r['corner'] == c
                     and r['temp'] == T and isinstance(r['ps_per_stage'], float)}
                d0 = g.get(1.8)
                if not d0 or 1.82 not in g or 1.78 not in g:
                    continue
                s = (g[1.82] - g[1.78]) / 40 / d0 * 100   # %/mV (negative: faster at higher V)
                s_lo = (g[1.65] - g[1.6]) / 50 / g[1.6] * 100 if 1.6 in g and 1.65 in g else float('nan')
                taps = {}
                for fc in (30e6, 60e6):
                    n = 1 / fc / (d0 * 1e-12)
                    taps[fc] = (n, -n * s / 100)
                out.append([v, c, T, f(g.get(1.6)), f(d0), f(g.get(1.95)), f(s), f(s_lo),
                            f(taps[30e6][0], 4), f(taps[30e6][1]), f(taps[60e6][0], 4), f(taps[60e6][1])])
    table(['line', 'corner', 'T', 'ps@1.60', 'ps@1.80', 'ps@1.95', '%/mV @1.8', '%/mV @1.6', 'taps/period 30MHz',
           'taps per mV droop 30MHz', 'taps/period 60MHz', 'taps per mV 60MHz'], out)


def counter():
    rows = rd('counter.csv')
    if not rows:
        return
    print('### Toggle flop (dfxtp_1 + inv_1) max clock, GHz')
    out = []
    for c in ('tt', 'ss', 'ff'):
        for T in (-20, 25, 85, 125):
            g = {r['vdd']: r for r in rows if r['corner'] == c and r['temp'] == T}
            out.append([c, T] + [f(g[V]['fmax_GHz']) + ((' ' + g[V]['note']) if g[V].get('note') else '') if V in g else '-' for V in (1.6, 1.8, 1.95)])
    table(['corner', 'T', '1.60 V', '1.80 V', '1.95 V'], out)


def comp():
    rows = rd('comparator.csv')
    if not rows:
        return
    print('### Leakage comparator: node voltage vs number k of opposing off einvp_1 (1.80 V)')
    for lib in ('dif', 'raw'):
        out = []
        for d in ('hold_up', 'hold_down'):
            for c in ('tt', 'ss', 'ff'):
                for T in (-20, 0, 25, 50, 85, 105, 125):
                    m = sorted([r for r in rows if r['direction'] == d and r['corner'] == c and r['temp'] == T and r['lib'] == lib],
                               key=lambda r: r['k'])
                    if not m:
                        continue
                    v0 = m[0]['v_out']
                    flip = next((int(r['k']) for r in m if (r['v_out'] > 0.9) != (v0 > 0.9)), None)
                    out.append([d, c, T, f(m[0]['v_node']), f(next((r['v_node'] for r in m if r['k'] == 1), float('nan'))),
                                f(next((r['v_node'] for r in m if r['k'] == 64), float('nan'))),
                                flip if flip is not None else '>64'])
        print(f'lib={lib}')
        table(['holder', 'corner', 'T', 'V node k=0', 'k=1', 'k=64', 'first k that flips the reader'], out)


if __name__ == '__main__':
    for fn in (rings, leakrings, leaky, heat, latch, delay, counter, comp):
        try:
            fn()
        except Exception as e:
            print('!!', fn.__name__, repr(e))
