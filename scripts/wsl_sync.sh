#!/bin/bash
# Mirror the Windows project folder into WSL (~/tile-sense-work) so that the tools run on a path without spaces.
#   wsl.exe -d Ubuntu -- bash "/mnt/c/Users/Kyrylo/Desktop/Claude Folder/tile-sense/scripts/wsl_sync.sh"
SRC="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/tile-sense"
DST=~/tile-sense-work
mkdir -p $DST
for d in src test scripts; do
  rm -rf "$DST/$d"
  cp -r "$SRC/$d" "$DST/$d"
done
cp "$SRC/info.yaml" $DST/
sed -i 's/\r$//' $DST/scripts/*.sh
echo "synced to $DST"
