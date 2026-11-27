#!/bin/bash
# rerun of the stages after the hung pool (delay stage)
cd /root/sp
pkill -f "sp.py prep pilot" ; sleep 1
NPROC=48 python3 sp.py delay counter comp plots > main3.log 2>&1
echo ALLDONE >> main3.log
