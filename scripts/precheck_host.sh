#!/bin/bash
# Tiny Tapeout precheck of a local build on the host Python (it has gdstk and klayout; the LibreLane image lacks
# gdstk), with magic and klayout run from the LibreLane 3.0.14 image through small wrapper scripts.
#   bash ~/tile-sense-work/scripts/precheck_host.sh <run-name>
NAME=${1:-v4}
H=~/tile-sense-harden/$NAME
source ~/ttsetup/env.sh
cd $H || exit 1
mkdir -p precheck_in wrap
cp runs/wokwi/final/gds/tt_um_kyrylo_nazarevych_sense.gds precheck_in/
cp runs/wokwi/final/lef/tt_um_kyrylo_nazarevych_sense.lef precheck_in/
cp runs/wokwi/final/pnl/tt_um_kyrylo_nazarevych_sense.pnl.v precheck_in/tt_um_kyrylo_nazarevych_sense.v
cp info.yaml precheck_in/
PDKR=$(readlink -f $PDK_ROOT)
for tool in magic klayout; do
  cat > wrap/$tool <<EOF
#!/bin/bash
exec docker run --rm -u $(id -u):$(id -g) -v $HOME:$HOME -v $PDKR:$PDKR -e PDK_ROOT=$PDKR -e PDK=sky130A -e HOME=$HOME \
  -w "\$PWD" ghcr.io/librelane/librelane:3.0.14 $tool "\$@"
EOF
  chmod +x wrap/$tool
done
export PATH=$H/wrap:$PATH PDK_ROOT=$PDKR PDK=sky130A
cd $H/tt/precheck
python3 precheck.py --gds $H/precheck_in/tt_um_kyrylo_nazarevych_sense.gds > $H/precheck.log 2>&1
echo "precheck rc=$?"
grep -E "INFO|ERROR|FAIL|Traceback|Error|passed|failed" $H/precheck.log | tail -40
