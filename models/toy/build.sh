#!/bin/sh
# Build one stylized building: evaluate each level (base + layers), export a GLB, render it in Blender.
#   ./build.sh house_cottage          every level the folder has
#   ./build.sh house_cottage 2        one level
# Layout: <name>/<name>_base.sculta is L1, <name>/<name>_L2.sculta, <name>_L3.sculta are layers stacked on it
# (L3 = base + L2 + L3). Output: <name>/<name>_L<n>.glb and renders/<name>_L<n>.png (1200 px, transparent).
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
for n in $levels; do
  layers="$name/${name}_base.sculta"
  i=2; while [ $i -le $n ]; do layers="$layers $name/${name}_L$i.sculta"; i=$((i+1)); done
  cat $layers | "$SCULTA" eval --scene --out "$name/${name}_L$n.glb" - | head -1
  "$BLENDER" -b --factory-startup -P render_toy.py -- "$name/${name}_L$n.glb" "$PWD/renders/${name}_L$n.png" 1200 2>&1 \
    | grep -E 'Saved|Error' || true
done
