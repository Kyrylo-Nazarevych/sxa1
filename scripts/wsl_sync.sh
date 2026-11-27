#!/bin/bash
# Mirror the Windows project folder into WSL (~/tile-sense-work) so that the tools run on a path without spaces.
#   wsl.exe -d Ubuntu -- bash "/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip/scripts/wsl_sync.sh"
SRC="/mnt/c/Users/Kyrylo/Desktop/Claude Folder/SXA-1 sensor chip"
DST=~/tile-sense-work
mkdir -p $DST
for d in src test scripts docs .github; do
  rm -rf "$DST/$d"
  [ -d "$SRC/$d" ] && cp -r "$SRC/$d" "$DST/$d"
done
for f in info.yaml LICENSE .gitignore .gitattributes; do [ -f "$SRC/$f" ] && cp "$SRC/$f" $DST/; done
# Windows checkouts may carry CRLF: the tools want LF
find $DST/src $DST/test $DST/scripts $DST/docs $DST/.github -type f \( -name '*.sh' -o -name '*.v' -o -name '*.py' \
  -o -name 'Makefile' -o -name '*.json' -o -name '*.yaml' -o -name '*.md' -o -name '*.sdc' -o -name '*.cells' \) \
  -exec sed -i 's/\r$//' {} + 2>/dev/null
sed -i 's/\r$//' $DST/info.yaml
echo "synced to $DST"
