#!/bin/sh
# Build one building to the Clash of Clans rules (art/reference/COC_BUILDING_DESIGN.md in stepcity-app):
# evaluate each level (base + layers), export a GLB, render it in Blender with render_coc.py.
#   ./build.sh home          every level the folder has
#   ./build.sh home 1        one level
# Layout: <name>/<name>_base.sculta is L1; <name>/<name>_L2.sculta, _L3.sculta are layers stacked on it.
# Output: <name>/<name>_L<n>.glb and renders/<name>_L<n>.png (1200 px, transparent).
set -e
cd "$(dirname "$0")"
name="$1"; shift
SCULTA="${SCULTA:-$HOME/.cargo/bin/sculta}"
BLENDER="${BLENDER_BIN:-/Applications/Blender.app/Contents/MacOS/Blender}"
mkdir -p renders
levels="$*"
if [ -z "$levels" ]; then
  levels=1; for n in 2 3 4; do [ -f "$name/${name}_L$n.sculta" ] && levels="$levels $n"; done
fi
all=1; for n in 2 3 4; do [ -f "$name/${name}_L$n.sculta" ] && all="$all $n"; done
frame=""
for n in $all; do          # every level is evaluated first: all of them are rendered on one shared canvas
  layers="$name/${name}_base.sculta"
  i=2; while [ $i -le $n ]; do layers="$layers $name/${name}_L$i.sculta"; i=$((i+1)); done
  cat $layers | "$SCULTA" eval --scene --out "$name/${name}_L$n.glb" - | head -1
  frame="$frame${frame:+,}$PWD/$name/${name}_L$n.glb"
done
for n in $levels; do
  COC_FRAME="$frame" "$BLENDER" -b --factory-startup -P render_coc.py -- "$name/${name}_L$n.glb" "$PWD/renders/${name}_L$n.png" "${SIZE:-1200}" 2>&1 \
    | grep -E 'Saved|Error|Traceback|bounds|probe' || true
done
