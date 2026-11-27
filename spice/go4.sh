#!/bin/bash
# rerun the clkdlybuf delay line with a longer input pulse; merge into delayline.csv
cd /root/sp
python3 - > go4.log 2>&1 <<'PY'
import sys, csv; sys.path.insert(0,'/root/sp'); import sp
sp.NPROC=24
Vs = [1.60, 1.65, 1.70, 1.75, 1.78, 1.80, 1.82, 1.85, 1.90, 1.95]
rows = sp.pool_map(sp.delay_sim, [('clkdlybuf4s50_1', c, T, V) for c in sp.CORNERS for T in sp.TEMPS for V in Vs])
old = [r for r in csv.DictReader(open(f'{sp.OUT}/delayline.csv')) if r['variant'] != 'clkdlybuf4s50_1']
sp.write_csv('delayline.csv', old + rows)
PY
echo GO4DONE >> go4.log
