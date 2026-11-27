#!/bin/bash
# helper (run in WSL): r.sh push | r.sh cmd "<remote command>" | r.sh fetch
V="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$V/machine.env"
KEY=~/.ssh/bpx1_vast_ed25519
SSHO="-o UserKnownHostsFile=$HOME/.ssh/known_hosts_bpx1 -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -o ServerAliveInterval=30 -o LogLevel=ERROR"
rsh() { ssh -i $KEY -p $PORT $SSHO root@$IP "$@"; }
case "$1" in
  push) shift; rsh "mkdir -p /root/sp" && scp -q -i $KEY -P $PORT $SSHO "$@" root@$IP:/root/sp/ && rsh "cd /root/sp; sed -i 's/\r$//' *.py *.sh 2>/dev/null; ls" ;;
  cmd) shift; rsh "$@" ;;
  fetch) mkdir -p "$V/results"; rsync -a -e "ssh -i $KEY -p $PORT $SSHO" --exclude 'work/' --exclude 'pdk/' root@$IP:/root/sp/out/ "$V/results/" && ls "$V/results" ;;
esac
