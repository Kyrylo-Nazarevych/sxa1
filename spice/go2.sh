#!/bin/bash
# reruns after fixes: leak rings (escalating window), heater settling window
cd /root/sp
python3 - > go2.log 2>&1 <<'PY'
import sys, time; sys.path.insert(0,'/root/sp'); import sp
sp.NPROC=24
jobs = [(n, k, c, T, V) for n, k in sp.HEAT if k != 'inv'
        for (c, T, V) in (('tt', 25, 1.8), ('ss', -20, 1.6), ('ff', 125, 1.95))]
sp.write_csv('heat_settle.csv', sp.pool_map(sp.heat_tran, jobs))
t=time.time(); sp.leakring(); print('leakring done', time.time()-t)
PY
echo GO2DONE >> go2.log
