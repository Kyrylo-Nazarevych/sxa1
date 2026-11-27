#!/bin/bash
# flop-loaded delay line at tt 25 C, three supplies (these sims take ~4 min each)
cd /root/sp
python3 - > go5.log 2>&1 <<'PY'
import sys; sys.path.insert(0,'/root/sp'); import sp
sp.NPROC=6
rows = sp.pool_map(sp.delay_sim, [('inv_1_flop', c, 25, V) for c in ('tt','ss') for V in (1.6, 1.78, 1.8, 1.82, 1.95) if not (c=='ss' and V in (1.6,1.95))])
for r in rows: print(r)
sp.write_csv('delayline_flop_tt.csv', rows)
PY
echo GO5DONE >> go5.log
