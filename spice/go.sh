#!/bin/bash
# full run on the machine; log in /root/sp/main.log
cd /root/sp
export NPROC=64
python3 sp.py prep pilot rings leakring leaky heat latch delay counter comp plots > main.log 2>&1
echo ALLDONE >> main.log
