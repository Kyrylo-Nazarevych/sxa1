#!/usr/bin/env python3
"""SKY130 HD standard-cell structure characterisation for tile-sense (ngspice).

Usage on the rented machine:  python3 sp.py <item> [...]
items: prep pilot rings leakring leaky heat latch delay counter comp plots
Writes CSV tables to OUT (one row per structure, corner, temperature, supply).
"""
import os, re, sys, math, subprocess, csv, json, time, itertools
from multiprocessing import Pool

ROOT = os.environ.get('SPROOT', '/root/sp')
PDK = f'{ROOT}/pdk'
WORK = f'{ROOT}/work'
OUT = f'{ROOT}/out'
LIB = f'{PDK}/libs.tech/ngspice/sky130.lib.spice'
CELLSRC = f'{PDK}/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice'
CELLS = {'raw': f'{ROOT}/cells_raw.spice', 'dif': f'{ROOT}/cells_dif.spice'}
CORNERS = ['tt', 'ss', 'ff']
TEMPS = [-20, 25, 85, 125]
VDDS = [1.60, 1.80, 1.95]
# extra stencil points for local sensitivities at the nominal point
TEMPS_R = [-20, 15, 25, 35, 85, 125]
VDDS_R = [1.60, 1.75, 1.80, 1.85, 1.95]
NPROC = int(os.environ.get('NPROC', os.cpu_count() or 4))
CW = '2f'   # wire load per stage
LEAKOPT = 'gmin=1e-18 abstol=1e-17'

PINS = {}


def load_pins():
    if PINS:
        return
    for ln in open(CELLS['raw']):
        if ln.startswith('.subckt sky130_fd_sc_hd__'):
            t = ln.split()
            PINS[t[1][len('sky130_fd_sc_hd__'):]] = t[2:]


def prep():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    src = open(CELLSRC).read()
    open(CELLS['raw'], 'w').write(src)
    out = []
    n = 0
    for ln in src.splitlines():
        m = re.search(r'\bw=([0-9.eE+-]+)u', ln)
        if ln.startswith('X') and 'sky130_fd_pr__' in ln and m:
            w = float(m.group(1)) * 1e-6          # in um (PDK uses .option scale=1e-6)
            ad = w * 0.29                          # estimated diffusion: 0.29 um long
            pd = 2 * (w + 0.29)
            ln += f' ad={ad:.4g} as={ad:.4g} pd={pd:.4g} ps={pd:.4g}'
            n += 1
        out.append(ln)
    open(CELLS['dif'], 'w').write('\n'.join(out) + '\n')
    N = f'{PDK}/libs.tech/ngspice/corners'
    drop = re.compile(r'03v3|05v0|esd_|g5v0|20v0|npn|pnp|01v8_lvt|rf\.spice')
    for c in CORNERS:
        lines = [l for l in open(f'{N}/{c}.spice') if not drop.search(l)]
        open(f'{N}/lean_{c}.spice', 'w').write('.param mc_mm_switch=0\n.param mc_pr_switch=0\n' + ''.join(lines))
    with open(os.path.expanduser('~/.spiceinit'), 'w') as f:
        f.write('set ngbehavior=hsa\nset skywaterpdk\nset ng_nomodcheck\nset num_threads=1\n'
                'option noinit\noption klu\n')
    print('devices annotated with diffusion', n)


def cell(c, inst, **p):
    load_pins()
    d = dict(VGND='0', VNB='0', VPB='vdd', VPWR='vdd')
    d.update(p)
    return f"X{inst} " + " ".join(d[q] for q in PINS[c]) + f" sky130_fd_sc_hd__{c}\n"


def header(corner, temp, vdd, lib='dif', opts=''):
    if os.environ.get('FULLLIB'):
        s = f"* tile-sense\n.lib \"{LIB}\" {corner}\n"
    else:   # same MOS model files as .lib <corner>, minus devices the HD cells never use (43 s -> 0.5 s load)
        s = f"* tile-sense\n.include \"{PDK}/libs.tech/ngspice/corners/lean_{corner}.spice\"\n"
    s += f".include \"{CELLS[lib]}\"\n.temp {temp}\n"
    if opts:
        s += f".option {opts}\n"
    s += f"Vdd vdd 0 {vdd}\n"
    return s


def run(name, net, timeout=900):
    path = f'{WORK}/{name}.cir'
    with open(path, 'w') as f:
        f.write(net + '\n.end\n')
    try:
        p = subprocess.run(['ngspice', '-b', path], capture_output=True, text=True, cwd=WORK,
                           timeout=timeout)
        txt = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return {'_err': 'timeout'}
    r = {}
    for m in re.finditer(r'^RES (\S+) (\S+)', txt, re.M):
        try:
            r[m.group(1)] = float(m.group(2))
        except ValueError:
            pass
    if not r:
        r['_err'] = ' | '.join([l for l in txt.splitlines() if 'rror' in l][:3])[:300]
    return r


def readdata(fn):
    rows = []
    for ln in open(fn):
        t = ln.split()
        try:
            rows.append([float(x) for x in t])
        except ValueError:
            continue
    return rows


def pool_map(f, jobs):
    with Pool(NPROC) as p:
        return p.map(f, jobs, chunksize=1)


def write_csv(fn, rows):
    if not rows:
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(f'{OUT}/{fn}', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print('wrote', fn, len(rows))


# ---------------------------------------------------------------- rings
# stage builders: (inverting, fn(k, inp, out) -> netlist)
def _st(c, **pins):
    def f(k, i, o):
        p = {kk: (i if v == 'I' else v) for kk, v in pins.items()}
        outpin = [q for q in PINS[c] if q in ('Y', 'X', 'Z')][0]
        p[outpin] = o
        return cell(c, f's{k}', **p) + f"Cw{k} {o} 0 {CW}\n"
    return f


def _w20(k, i, o):
    return cell('inv_1', f's{k}', A=i, Y=o) + f"Cw{k} {o} 0 22f\n"


def _leak_r(k, i, o):
    return (cell('einvp_1', f'e{k}', A=i, TE='0', Z=f'm{k}') + f"Cm{k} m{k} 0 {CW}\n" +
            cell('inv_1', f's{k}', A=f'm{k}', Y=o) + f"Cw{k} {o} 0 {CW}\n")


def _leak_p(k, i, o):
    return cell('einvp_1', f'e{k}', A=i, TE='0', Z=o) + f"Cw{k} {o} 0 {CW}\n"


load_pins_done = False


def ring_types():
    load_pins()
    return {
        'inv_1': (True, _st('inv_1', A='I')),
        'nand2_1': (True, _st('nand2_1', A='I', B='I')),
        'nor2_1': (True, _st('nor2_1', A='I', B='I')),
        'nand4_1': (True, _st('nand4_1', A='I', B='I', C='I', D='I')),
        'nor4_1': (True, _st('nor4_1', A='I', B='I', C='I', D='I')),
        'dlygate4sd3_1': (False, _st('dlygate4sd3_1', A='I')),
        'clkdlybuf4s50_1': (False, _st('clkdlybuf4s50_1', A='I')),
        'einvp_1': (True, _st('einvp_1', A='I', TE='vdd')),
        'xor2_1': (True, _st('xor2_1', A='I', B='vdd')),
        'inv_1_w20f': (True, _w20),
        # item 2b: stacked, one input driven
        'nand4_1_drvA': (True, _st('nand4_1', A='I', B='vdd', C='vdd', D='vdd')),
        'nand4_1_drvD': (True, _st('nand4_1', D='I', A='vdd', B='vdd', C='vdd')),
        'nor4_1_drvA': (True, _st('nor4_1', A='I', B='0', C='0', D='0')),
        'nor4_1_drvD': (True, _st('nor4_1', D='I', A='0', B='0', C='0')),
        # item 2a: leakage-limited
        'leak_einvp_restored': (False, _leak_r),
        'leak_einvp_pure': (True, _leak_p),
        # item 4 noisy heaters
        'inv_2': (True, _st('inv_2', A='I')),
        'inv_4': (True, _st('inv_4', A='I')),
    }


ITEM1 = ['inv_1', 'nand2_1', 'nor2_1', 'nand4_1', 'nor4_1', 'dlygate4sd3_1', 'clkdlybuf4s50_1',
         'einvp_1', 'xor2_1', 'inv_1_w20f']
ITEM2B = ['nand4_1_drvA', 'nand4_1_drvD', 'nor4_1_drvA', 'nor4_1_drvD']
ITEM2A = ['leak_einvp_restored', 'leak_einvp_pure']


def ring_net(typ, N, corner, T, V, tstop, tmax, r1, r2, nand='nand2_1', lib='dif', opts='',
             wr=None):
    inv, fn = ring_types()[typ]
    s = header(corner, T, V, lib, opts)
    ten = 0.1e-9
    s += f"Ven en 0 PWL(0 0 {ten} 0 {ten + 20e-12} {V})\n"
    s += cell(nand, 'en', A='en', B=f'n{N}', Y='n0') + f"Cn0 n0 0 {CW}\n"
    for k in range(1, N + 1):
        s += fn(k, f'n{k - 1}', f'n{k}')
    s += ".control\n"
    s += f"tran {tmax} {tstop} 0 {tmax}\n"
    s += f"meas tran ta when v(n{N})={V / 2} rise={r1}\n"
    s += f"meas tran tb when v(n{N})={V / 2} rise={r2}\n"
    s += "let ii = -i(vdd)\n"
    s += "meas tran iavg avg ii from=$&ta to=$&tb\n"
    s += "echo \"RES ta $&ta\"\necho \"RES tb $&tb\"\necho \"RES iavg $&iavg\"\n"
    if wr:
        s += f"set wr_singlescale\nwrdata {wr} v(n0) v(n{N}) ii\n"
    s += ".endc\n"
    return s


def ring_sim(job):
    typ, N, corner, T, V, Test, nand = job[:7]
    lib = job[7] if len(job) > 7 else 'dif'
    leak = typ.startswith('leak')
    r1, r2 = (3, 8) if leak else (3, 13)
    opts = LEAKOPT if leak else 'reltol=1e-4'
    name = f'ring_{typ}_{N}_{nand}_{lib}_{corner}_{T}_{V}'
    res = {}
    for attempt in range(4):
        tstop = 0.1e-9 + (r2 + 3) * Test
        tmax = Test / (300 if not leak else 300)
        res = run(name, ring_net(typ, N, corner, T, V, tstop, tmax, r1, r2, nand, lib, opts))
        if 'tb' in res and 'iavg' in res:
            break
        Test *= 3
    row = dict(type=typ, N=N, nand=nand, lib=lib, corner=corner, temp=T, vdd=V)
    if 'tb' in res and 'ta' in res:
        P = (res['tb'] - res['ta']) / (r2 - r1)
        row.update(f_MHz=1e-6 / P, I_uA=res.get('iavg', float('nan')) * 1e6)
        row['P_uW'] = row['I_uA'] * V
    else:
        row.update(f_MHz=float('nan'), I_uA=float('nan'), P_uW=float('nan'),
                   err=res.get('_err', 'no oscillation within tstop'))
    return row


def leak_ring_sim(job):
    """leakage-limited rings: unknown period over 1e5 range; coarse pass then fine pass"""
    typ, N, corner, T, V, lib = job
    name = f'lring_{typ}_{N}_{lib}_{corner}_{T}_{V}'
    row = dict(type=typ, N=N, nand='nand2_1', lib=lib, corner=corner, temp=T, vdd=V)
    # escalate the window: a too-long window on a fast (hot) ring simulates millions of cycles
    for tstop in (1e-4, 1e-2, 1.0, 100.0, 1e4):
        res = run(name, ring_net(typ, N, corner, T, V, tstop, tstop / 20000, 1, 3, lib=lib,
                                 opts=LEAKOPT), timeout=1800)
        if 'tb' in res:
            break
    if 'tb' not in res:
        row.update(f_MHz=float('nan'), I_uA=float('nan'), P_uW=float('nan'),
                   err=f'no 3 periods within {tstop:g} s ' + res.get('_err', '')[:80])
        return row
    Test = (res['tb'] - res['ta']) / 2
    if Test <= 0:
        row.update(f_MHz=float('nan'), I_uA=float('nan'), P_uW=float('nan'),
                   err=f'coarse crossings coincide ta={res["ta"]:g} tb={res["tb"]:g}')
        return row
    r1, r2 = 3, 8
    res = run(name, ring_net(typ, N, corner, T, V, 0.1e-9 + (r2 + 2) * Test, Test / 400, r1, r2,
                             lib=lib, opts=LEAKOPT), timeout=1800)
    if 'tb' in res and res['tb'] > res['ta']:
        P = (res['tb'] - res['ta']) / (r2 - r1)
        row.update(f_MHz=1e-6 / P, I_uA=res.get('iavg', float('nan')) * 1e6)
        row['P_uW'] = row['I_uA'] * V
    else:
        row.update(f_MHz=1e-6 / Test, I_uA=float('nan'), P_uW=float('nan'),
                   err='fine pass failed; coarse period')
    return row


GUESS_PS = {'inv_1': 30, 'nand2_1': 35, 'nor2_1': 50, 'nand4_1': 60, 'nor4_1': 120,
            'dlygate4sd3_1': 600, 'clkdlybuf4s50_1': 300, 'einvp_1': 50, 'xor2_1': 70,
            'inv_1_w20f': 130, 'nand4_1_drvA': 60, 'nand4_1_drvD': 60, 'nor4_1_drvA': 120,
            'nor4_1_drvD': 120, 'inv_2': 25, 'inv_4': 25}


def pilot():
    """two ring lengths per type at tt/25/1.8 -> per-stage delay and enable-NAND overhead"""
    types = ITEM1 + ITEM2B
    jobs = []
    for t in types:
        inv = ring_types()[t][0]
        base = 4 if GUESS_PS[t] > 200 else 8
        if inv and base % 2:
            base += 1
        for N in (base, 2 * base):
            Test = 2 * (N + 1) * GUESS_PS[t] * 1e-12
            jobs.append((t, N, 'tt', 25, 1.8, Test, 'nand2_1'))
    rows = pool_map(ring_sim, jobs)
    write_csv('pilot.csv', rows)
    sel = {}
    for t in types:
        a, b = [r for r in rows if r['type'] == t]
        Pa, Pb = 1e-6 / a['f_MHz'], 1e-6 / b['f_MHz']
        d = (Pb - Pa) / 2 / (b['N'] - a['N'])        # per stage (rise+fall average)
        dn = Pa / 2 - a['N'] * d                     # enable nand
        N = (1 / 250e6 / 2 - dn) / d
        inv = ring_types()[t][0]
        N = max(2, int(round(N)))
        if inv and N % 2:
            N += 1
        sel[t] = dict(N=N, d_ps=d * 1e12, dnand_ps=dn * 1e12,
                      f_pred_MHz=1e-6 / (2 * (dn + N * d)))
    json.dump(sel, open(f'{OUT}/ring_N.json', 'w'), indent=1)
    for t, v in sel.items():
        print(t, v)


def rings():
    sel = json.load(open(f'{OUT}/ring_N.json'))
    jobs = []
    for t in ITEM1 + ITEM2B:
        N = sel[t]['N']
        Test = 1 / (sel[t]['f_pred_MHz'] * 1e6)
        for c in CORNERS:
            for T in TEMPS_R:
                for V in VDDS_R:
                    jobs.append((t, N, c, T, V, Test * (2.5 if c == 'ss' else 1.0), 'nand2_1'))
    # noisy heaters: 3- and 5-stage loops of inv_2/inv_4 with nand2 of same size
    for t, nd in (('inv_2', 'nand2_2'), ('inv_4', 'nand2_4')):
        for S in (3, 5):
            for c in CORNERS:
                for T in TEMPS:
                    for V in VDDS:
                        jobs.append((t, S - 1, c, T, V, 2 * S * 30e-12, nd))
    rows = pool_map(ring_sim, jobs)
    write_csv('rings.csv', rows)


def leakring():
    jobs = []
    for t in ITEM2A:
        N = 2 if t == 'leak_einvp_pure' else 3
        for c in CORNERS:
            for T in TEMPS_R:
                for V in VDDS_R:
                    if c != 'tt' and V not in VDDS:
                        continue
                    jobs.append((t, N, c, T, V, 'dif'))
        for T in TEMPS:
            jobs.append((t, N, 'tt', T, 1.8, 'raw'))
    rows = pool_map(leak_ring_sim, jobs)
    write_csv('leakrings.csv', rows)


# ---------------------------------------------------------------- leaky node
def leaky_net(variant, state, mode, corner, T, V, lib, tstop, tmax, wr=None):
    s = header(corner, T, V, lib, LEAKOPT)
    tdis = 2e-9
    nodev = V if state == 1 else 0.0
    if variant.startswith('ebufn'):
        a0 = nodev
        s += f"Vte te 0 PWL(0 0 {tdis} 0 {tdis + 20e-12} {V})\n"
        s += cell('ebufn_1', 'w', A='a', TE_B='te', Z='n')
    else:
        a0 = V - nodev
        s += f"Vte te 0 PWL(0 {V} {tdis} {V} {tdis + 20e-12} 0)\n"
        s += cell('einvp_1', 'w', A='a', TE='te', Z='n')
    a1 = (V - a0) if mode == 'flip' else a0
    s += f"Va a 0 PWL(0 {a0} {tdis + 50e-12} {a0} {tdis + 70e-12} {a1})\n"
    s += f"Cn n 0 {CW}\n" + cell('inv_1', 'r1', A='n', Y='out') + f"Co out 0 {CW}\n"
    if variant.endswith('load2'):
        s += cell('inv_1', 'r2', A='n', Y='out2') + f"Co2 out2 0 {CW}\n"
    if variant.endswith('bleeder'):
        s += cell('lpflow_bleeder_1', 'b', SHORT='n')
    s += ".control\n"
    s += f"tran {min(tmax, 1e-11)} {tstop} 0 {tmax}\n"
    s += f"meas tran tf when v(out)={V / 2} cross=1\n"
    s += f"meas tran vend find v(n) at={tstop * 0.999}\n"
    s += "echo \"RES tf $&tf\"\necho \"RES vend $&vend\"\n"
    if wr:
        s += f"set wr_singlescale\nwrdata {wr} v(n) v(out)\n"
    s += ".endc\n"
    return s


def leaky_sim(job):
    variant, state, mode, corner, T, V, lib = job
    name = f'leaky_{variant}_{state}_{mode}_{lib}_{corner}_{T}_{V}'
    row = dict(variant=variant, state=state, after_disable=mode, lib=lib, corner=corner, temp=T,
               vdd=V)
    tstop = 1e5
    res = run(name, leaky_net(variant, state, mode, corner, T, V, lib, tstop, tstop / 20000),
              timeout=1800)
    if 'tf' not in res:
        row.update(t_ret_s=float('nan'), v_end=res.get('vend', float('nan')),
                   note=f'no flip within {tstop:g} s ' + res.get('_err', ''))
        return row
    tf = res['tf']
    t2 = 2e-9 + 2.0 * (tf - 2e-9)
    res2 = run(name, leaky_net(variant, state, mode, corner, T, V, lib, t2, (tf - 2e-9) / 1000),
               timeout=1800)
    if 'tf' in res2:
        row.update(t_ret_s=res2['tf'] - 2e-9, v_end=res2.get('vend', float('nan')))
    else:
        row.update(t_ret_s=tf - 2e-9, v_end=res.get('vend', float('nan')), note='coarse only')
    return row


def leaky():
    jobs = []
    for variant in ('einvp_plain', 'einvp_load2', 'einvp_bleeder', 'ebufn_plain'):
        for lib in ('dif', 'raw'):
            for state in (1, 0):
                for c in CORNERS:
                    for T in TEMPS:
                        for V in VDDS:
                            if lib == 'raw' and V != 1.8:
                                continue
                            jobs.append((variant, state, 'flip', c, T, V, lib))
                for T in TEMPS:
                    jobs.append((variant, state, 'hold', 'tt', T, 1.8, lib))
    rows = pool_map(leaky_sim, jobs)
    write_csv('leaky.csv', rows)


# ---------------------------------------------------------------- heaters
HEAT = []
for n in (1, 2, 4, 8):
    HEAT.append(('nand2_%d' % n, 'nand'))
for n in (1, 2, 4, 8, 16):
    HEAT.append(('inv_%d' % n, 'inv'))
for n in (1, 2, 4, 8):
    HEAT.append(('einvp_%d+einvn_%d' % (n, n), 'fight'))


def heat_net(name, kind, on, corner, T, V, tran=None):
    s = header(corner, T, V, 'dif')
    if tran:
        ton, toff = tran[:2]
        s += f"Ven en 0 PWL(0 0 {ton} 0 {ton + 20e-12} {V} {toff} {V} {toff + 20e-12} 0)\n"
        s += f"Venb enb 0 PWL(0 {V} {ton} {V} {ton + 20e-12} 0 {toff} 0 {toff + 20e-12} {V})\n"
    else:
        s += f"Ven en 0 {V if on else 0}\nVenb enb 0 {0 if on else V}\n"
    if kind == 'nand':
        s += cell(name, 'h', A='en', B='y', Y='y')
    elif kind == 'inv':
        s += cell(name, 'h', A='y', Y='y')
    else:
        p, n = name.split('+')
        s += cell(p, 'p', A='0', TE='en', Z='y') + cell(n, 'n', A='vdd', TE_B='enb', Z='y')
    s += cell('inv_1', 'r', A='y', Y='yo') + f"Cy y 0 {CW}\n"
    s += ".control\n"
    if tran:
        s += f"tran 1p {tran[1] + 1e-9} 0 1p\nlet ii=-i(vdd)\nset wr_singlescale\n"
        s += f"wrdata {WORK}/{tran[2]} ii v(y)\necho \"RES done 1\"\n"
    else:
        s += "op\nlet ii=-i(vdd)\nlet vy=v(y)\necho \"RES i $&ii\"\necho \"RES vy $&vy\"\n"
    s += ".endc\n"
    return s


def heat_sim(job):
    name, kind, on, c, T, V = job
    r = run(f'heat_{name}_{on}_{c}_{T}_{V}'.replace('+', '_'), heat_net(name, kind, on, c, T, V))
    return dict(cell=name, kind=kind, enabled=on, corner=c, temp=T, vdd=V,
                I_mA=r.get('i', float('nan')) * 1e3, P_mW=r.get('i', float('nan')) * 1e3 * V,
                v_out=r.get('vy', float('nan')), err=r.get('_err', ''))


def heat_tran(job):
    name, kind, c, T, V = job
    fn = f'heattr_{name}_{c}_{T}_{V}.dat'.replace('+', '_')
    run(fn[:-4], heat_net(name, kind, 1, c, T, V, tran=(1e-9, 4e-9, fn)))
    d = readdata(f'{WORK}/{fn}')
    t = [r[0] for r in d]
    i = [r[1] for r in d]
    on = [x for tt, x in zip(t, i) if 3.5e-9 < tt < 4e-9]
    ion = sum(on) / len(on)
    ioff = sum(x for tt, x in zip(t, i) if tt > 4.6e-9) / max(1, sum(1 for tt in t if tt > 4.6e-9))

    def settle(t0, t1, target, band):
        last = None
        for tt, x in zip(t, i):
            if t0 <= tt <= t1:
                if abs(x - target) > band:
                    last = tt
        return (last - t0) if last else 0.0
    return dict(cell=name, corner=c, temp=T, vdd=V, I_on_mA=ion * 1e3, I_off_mA=ioff * 1e3,
                t_on_settle_1pct_ps=settle(1e-9, 3.95e-9, ion, 0.01 * abs(ion)) * 1e12,
                t_off_settle_to_1pct_of_on_ps=settle(4e-9, 4.95e-9, ioff, 0.01 * abs(ion)) * 1e12)


def heat():
    jobs = [(n, k, on, c, T, V) for n, k in HEAT for on in (1, 0) for c in CORNERS for T in TEMPS
            for V in VDDS if not (k == 'inv' and on == 0)]
    rows = pool_map(heat_sim, jobs)
    write_csv('heat_dc.csv', rows)
    jobs = [(n, k, c, T, V) for n, k in HEAT if k != 'inv'
            for (c, T, V) in (('tt', 25, 1.8), ('ss', -20, 1.6), ('ff', 125, 1.95))]
    rows = pool_map(heat_tran, jobs)
    write_csv('heat_settle.csv', rows)


# ---------------------------------------------------------------- latches
def latch_net(variant, dC, corner, T, V, tstop, fn, skew=0.0):
    s = header(corner, T, V, 'dif', 'reltol=1e-6 abstol=1e-15 vntol=1e-9')
    tr = 1e-9
    s += f"Vs sb 0 PWL(0 0 {tr} 0 {tr + 10e-12} {V})\n"
    s += f"Vr rb 0 PWL(0 0 {tr + skew} 0 {tr + skew + 10e-12} {V})\n"
    if variant == 'plain':
        s += cell('nand2_1', 'a', A='sb', B='qb', Y='q') + cell('nand2_1', 'b', A='rb', B='q', Y='qb')
    else:
        k = int(variant.split('_')[1])  # inverters per path (even)
        s += cell('nand2_1', 'a', A='sb', B=f'u{k}', Y='q') + cell('nand2_1', 'b', A='rb', B=f'w{k}', Y='qb')
        for j in range(1, k + 1):
            s += cell('inv_1', f'iu{j}', A=('qb' if j == 1 else f'u{j - 1}'), Y=f'u{j}') + f"Cu{j} u{j} 0 {CW}\n"
            s += cell('inv_1', f'iw{j}', A=('q' if j == 1 else f'w{j - 1}'), Y=f'w{j}') + f"Cw{j} w{j} 0 {CW}\n"
    s += f"Cq q 0 {2e-15 + dC}\nCqb qb 0 {CW}\n"
    s += ".control\n"
    s += f"tran 1p {tstop} 0 1p\nset wr_singlescale\nwrdata {WORK}/{fn} v(q) v(qb)\necho \"RES done 1\"\n.endc\n"
    return s


def latch_sim(job):
    variant, dC, c, T, V = job
    tstop = 12e-9 if variant == 'plain' else 60e-9
    fn = f'latch_{variant}_{dC:g}_{c}_{T}_{V}.dat'
    r = run(fn[:-4], latch_net(variant, dC, c, T, V, tstop, fn))
    row = dict(variant=variant, dC_fF=dC * 1e15, corner=c, temp=T, vdd=V)
    try:
        d = readdata(f'{WORK}/{fn}')
    except FileNotFoundError:
        row['err'] = r.get('_err', 'no data')
        return row
    t0 = 1e-9 + 5e-12
    tres = None
    for tt, q, qb in reversed(d):
        if abs(q - qb) < 0.8 * V:
            tres = tt
            break
    end = d[-1]
    row['winner'] = 'q' if end[1] > end[2] else 'qb'
    if tres is None or tres >= end[0] - 1e-12:
        row['t_res_ps'] = float('nan')
        row['note'] = 'unresolved at end'
    else:
        row['t_res_ps'] = (tres - t0) * 1e12
    # oscillations: rising crossings of q through V/2 after release, before resolution
    n = 0
    lim = tres if tres else end[0]
    for (ta, qa, _), (tb, qb_, _) in zip(d, d[1:]):
        if t0 < tb <= lim and qa < V / 2 <= qb_:
            n += 1
    row['n_osc'] = n
    os.remove(f'{WORK}/{fn}')
    return row


def latch():
    dCs = [1e-18, 3e-18, 1e-17, 3e-17, 1e-16, 3e-16, 1e-15]
    jobs = [(v, dC, c, T, V) for v in ('plain', 'osc_2', 'osc_4') for dC in dCs for c in CORNERS
            for T in TEMPS for V in VDDS]
    rows = pool_map(latch_sim, jobs)
    write_csv('latch.csv', rows)


# ---------------------------------------------------------------- delay line
def delay_net(variant, corner, T, V):
    s = header(corner, T, V, 'dif', 'reltol=1e-4')
    slow = not variant.startswith('inv_1')   # clkdlybuf line needs ~6 ns at ss/cold/1.6 V
    s += f"Vin in 0 PULSE(0 {V} 0.3n 50p 50p {9 if slow else 3}n {18 if slow else 6}n)\n"
    s += cell('inv_1', 'b0', A='in', Y='n0') + f"Cb n0 0 {CW}\n"
    if variant.startswith('inv_1'):
        L, a, b, c = 24, 4, 20, 'inv_1'
    else:
        L, a, b, c = 12, 2, 10, 'clkdlybuf4s50_1'
    for k in range(1, L + 1):
        op = 'Y' if c == 'inv_1' else 'X'
        s += cell(c, f's{k}', A=f'n{k - 1}', **{op: f'n{k}'}) + f"Cw{k} n{k} 0 {CW}\n"
        if variant.endswith('flop'):
            s += cell('dfxtp_1', f'f{k}', CLK='0', D=f'n{k}', Q=f'q{k}')
    s += f".control\ntran 1p {21 if slow else 9}n 0 1p\n"
    for x in (a, b):
        for cr in (1, 2):
            s += f"meas tran t{x}_{cr} when v(n{x})={V / 2} cross={cr}\n"
            s += f"echo \"RES t{x}_{cr} $&t{x}_{cr}\"\n"
    s += ".endc\n"
    return s, a, b


def delay_sim(job):
    variant, c, T, V = job
    net, a, b = delay_net(variant, c, T, V)
    r = run(f'dl_{variant}_{c}_{T}_{V}', net)
    row = dict(variant=variant, corner=c, temp=T, vdd=V)
    try:
        d1 = (r[f't{b}_1'] - r[f't{a}_1']) / (b - a)
        d2 = (r[f't{b}_2'] - r[f't{a}_2']) / (b - a)
        row.update(ps_per_stage=(d1 + d2) / 2 * 1e12, ps_edge1=d1 * 1e12, ps_edge2=d2 * 1e12)
    except KeyError:
        row['err'] = r.get('_err', 'meas failed')
    return row


def delay():
    Vs = [1.60, 1.65, 1.70, 1.75, 1.78, 1.80, 1.82, 1.85, 1.90, 1.95]
    jobs = [(v, c, T, V) for v in ('inv_1', 'inv_1_flop', 'clkdlybuf4s50_1') for c in CORNERS
            for T in TEMPS for V in Vs]
    write_csv('delayline.csv', pool_map(delay_sim, jobs))


# ---------------------------------------------------------------- counter limit
def counter_net(c, T, V, f, fn):
    P = 1 / f
    tr = min(0.15 * P, 50e-12)
    s = header(c, T, V, 'dif')
    s += f"Vck ck 0 PULSE(0 {V} 0.2n {tr} {tr} {P / 2 - tr} {P})\n"
    s += cell('inv_2', 'cb', A='ck', Y='clk') + f"Cc clk 0 {CW}\n"
    s += cell('dfxtp_1', 'f1', CLK='clk', D='d1', Q='q1') + cell('inv_1', 'i1', A='q1', Y='d1')
    s += f"Cq1 q1 0 {CW}\nCd1 d1 0 {CW}\n"
    s += cell('dfxtp_1', 'f2', CLK='q1', D='d2', Q='q2') + cell('inv_1', 'i2', A='q2', Y='d2')
    s += f"Cq2 q2 0 {CW}\n"
    s += f".control\ntran {P / 200} {0.2e-9 + 44 * P} 0 {P / 200}\nset wr_singlescale\n"
    s += f"wrdata {WORK}/{fn} v(q1) v(q2) v(clk)\necho \"RES done 1\"\n.endc\n"
    return s


def counter_ok(c, T, V, f):
    fn = f'cnt_{c}_{T}_{V}_{f:.4g}.dat'
    run(fn[:-4], counter_net(c, T, V, f, fn))
    try:
        d = readdata(f'{WORK}/{fn}')
        os.remove(f'{WORK}/{fn}')
    except FileNotFoundError:
        return False, 'nodata'
    P = 1 / f
    t0, t1 = 0.2e-9 + 8 * P, 0.2e-9 + 40 * P

    def rises(col):
        n = 0
        for a, b in zip(d, d[1:]):
            if t0 < b[0] <= t1 and a[col] < V / 2 <= b[col]:
                n += 1
        return n
    n1, n2 = rises(1), rises(2)
    return (n1 == 16 and n2 == 8), f'{n1}/{n2}'


def counter_job(job):
    c, T, V = job
    lo, hi = 0.3e9, 8e9
    ok, _ = counter_ok(c, T, V, lo)
    if not ok:
        return dict(corner=c, temp=T, vdd=V, fmax_GHz=float('nan'), note='fails at 0.3 GHz')
    okhi, _ = counter_ok(c, T, V, hi)
    if okhi:
        return dict(corner=c, temp=T, vdd=V, fmax_GHz=hi / 1e9, note='passes at 8 GHz (clock buffer limit?)')
    while hi / lo > 1.01:
        m = math.sqrt(lo * hi)
        ok, info = counter_ok(c, T, V, m)
        if ok:
            lo = m
        else:
            hi = m
    # check monotonic below: a few spot frequencies under lo
    bad = [g for g in (0.5, 0.7, 0.85, 0.95) if not counter_ok(c, T, V, lo * g)[0]]
    return dict(corner=c, temp=T, vdd=V, fmax_GHz=lo / 1e9, first_fail_GHz=hi / 1e9,
                note=('non-monotonic: fails at ' + ','.join(f'{g:.2f}x' for g in bad)) if bad else '')


def counter():
    jobs = [(c, T, V) for c in CORNERS for T in TEMPS for V in VDDS]
    write_csv('counter.csv', pool_map(counter_job, jobs))


# ---------------------------------------------------------------- leakage comparator
def comp_net(direction, k, c, T, V, lib):
    s = header(c, T, V, lib, LEAKOPT)
    hold_a, leak_a = ('0', 'vdd') if direction == 'hold_up' else ('vdd', '0')
    s += cell('einvp_1', 'h', A=hold_a, TE='0', Z='n')
    for j in range(k):
        s += cell('einvp_1', f'l{j}', A=leak_a, TE='0', Z='n')
    s += cell('inv_1', 'r', A='n', Y='out') + f"Cn n 0 {CW}\n"
    s += ".control\nop\nlet vn=v(n)\nlet vo=v(out)\necho \"RES vn $&vn\"\necho \"RES vo $&vo\"\n.endc\n"
    return s


def comp_sim(job):
    d, k, c, T, V, lib = job
    r = run(f'comp_{d}_{k}_{c}_{T}_{V}_{lib}', comp_net(d, k, c, T, V, lib))
    return dict(direction=d, k=k, corner=c, temp=T, vdd=V, lib=lib, v_node=r.get('vn', float('nan')),
                v_out=r.get('vo', float('nan')), err=r.get('_err', ''))


def comp():
    ks = [0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64]
    jobs = [(d, k, c, T, 1.8, lib) for d in ('hold_up', 'hold_down') for k in ks for c in CORNERS
            for T in (-20, 0, 25, 50, 85, 105, 125) for lib in ('dif', 'raw')]
    write_csv('comparator.csv', pool_map(comp_sim, jobs))


# ---------------------------------------------------------------- waveform plots
def plots():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    sel = json.load(open(f'{OUT}/ring_N.json'))
    # ring start-up
    N = sel['inv_1']['N']
    fn = f'{WORK}/wf_ring.dat'
    run('wf_ring', ring_net('inv_1', N, 'tt', 25, 1.8, 8e-9, 2e-12, 4, 24, wr=fn))
    d = readdata(fn)
    fig, ax = plt.subplots(2, 1, figsize=(8, 5), sharex=True)
    ax[0].plot([r[0] * 1e9 for r in d], [r[2] for r in d], label=f'n{N} (ring output)')
    ax[0].plot([r[0] * 1e9 for r in d], [r[1] for r in d], label='n0 (enable NAND out)', alpha=.6)
    ax[0].set_ylabel('V'); ax[0].legend(); ax[0].set_title(f'inv_1 ring, {N} stages + enable NAND, tt 25C 1.80V')
    ax[1].plot([r[0] * 1e9 for r in d], [r[3] * 1e6 for r in d]); ax[1].set_ylabel('supply current (uA)')
    ax[1].set_xlabel('ns'); fig.tight_layout(); fig.savefig(f'{OUT}/wf_ring_startup.png', dpi=110)
    # leaky node decay
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    for j, state in enumerate((1, 0)):
        for T in (25, 85, 125):
            # find retention first
            r = leaky_sim(('einvp_plain', state, 'flip', 'tt', T, 1.8, 'dif'))
            tr = r.get('t_ret_s')
            if not tr or tr != tr:
                continue
            fn = f'{WORK}/wf_leak_{state}_{T}.dat'
            run(f'wf_leak_{state}_{T}', leaky_net('einvp_plain', state, 'flip', 'tt', T, 1.8, 'dif',
                                                  2e-9 + 1.5 * tr, tr / 500, wr=fn))
            d = readdata(fn)
            ax[j].plot([(r_[0] - 2e-9) / tr for r_ in d], [r_[1] for r_ in d],
                       label=f'{T} C, t_ret={tr:.3g} s')
        ax[j].set_xlabel('time after disable / retention time'); ax[j].set_ylabel('node V')
        ax[j].set_title(f'leaky node (einvp_1 writer, 1 inv load) written {state}, tt 1.80V')
        ax[j].legend(fontsize=8)
    fig.tight_layout(); fig.savefig(f'{OUT}/wf_leaky_decay.png', dpi=110)
    # latch release
    fig, ax = plt.subplots(2, 1, figsize=(8, 6))
    for j, v in enumerate(('plain', 'osc_2')):
        fn = f'wfl_{v}.dat'
        run(fn[:-4], latch_net(v, 1e-17, 'tt', 25, 1.8, 6e-9 if v == 'plain' else 30e-9, fn))
        d = readdata(f'{WORK}/{fn}')
        ax[j].plot([r[0] * 1e9 for r in d], [r[1] for r in d], label='Q')
        ax[j].plot([r[0] * 1e9 for r in d], [r[2] for r in d], label='Qb')
        ax[j].set_title(f'{v} NAND latch released at 1 ns, dC=0.01 fF on Q, tt 25C 1.80V')
        ax[j].legend(); ax[j].set_xlabel('ns')
    fig.tight_layout(); fig.savefig(f'{OUT}/wf_latch_release.png', dpi=110)
    # heater on/off
    fig, ax = plt.subplots(figsize=(8, 4))
    for n, k in (('nand2_2', 'nand'), ('nand2_4', 'nand'), ('einvp_4+einvn_4', 'fight')):
        fn = f'wfh_{n}.dat'.replace('+', '_')
        run(fn[:-4], heat_net(n, k, 1, 'tt', 25, 1.8, tran=(1e-9, 4e-9, fn)))
        d = readdata(f'{WORK}/{fn}')
        ax.plot([r[0] * 1e9 for r in d], [r[1] * 1e3 for r in d], label=n)
    ax.set_xlabel('ns'); ax.set_ylabel('supply current (mA)'); ax.legend()
    ax.set_title('quiet heater switched on at 1 ns, off at 4 ns, tt 25C 1.80V')
    fig.tight_layout(); fig.savefig(f'{OUT}/wf_heater_onoff.png', dpi=110)


if __name__ == '__main__':
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    for it in sys.argv[1:]:
        t0 = time.time()
        globals()[it]()
        print(f'== {it} done in {time.time() - t0:.0f} s', flush=True)
