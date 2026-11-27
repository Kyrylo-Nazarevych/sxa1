#!/bin/bash
set -e
export DEBIAN_FRONTEND=noninteractive
nproc; free -g | head -2
apt-get update -qq >/dev/null
apt-get install -y -qq ngspice python3 python3-matplotlib rsync >/dev/null
ngspice --version | head -3
mkdir -p /root/sp/pdk && tar xzf /root/sp/pdk.tgz -C /root/sp/pdk && cat /root/sp/pdk/SOURCES
