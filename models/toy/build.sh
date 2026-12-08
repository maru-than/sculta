#!/bin/sh
# Build the stylized house_cottage: evaluate each level (base + layers), export a GLB, render it in Blender.
#   ./build.sh            all three levels
#   ./build.sh 2          one level
set -e
cd "$(dirname "$0")"
SCULTA="${SCULTA:-$HOME/.cargo/bin/sculta}"
BLENDER="${BLENDER_BIN:-/Applications/Blender.app/Contents/MacOS/Blender}"
mkdir -p renders
for n in ${1:-1 2 3}; do
  case $n in
    1) layers="house_cottage_base.sculta" ;;
    2) layers="house_cottage_base.sculta house_cottage_L2.sculta" ;;
    3) layers="house_cottage_base.sculta house_cottage_L2.sculta house_cottage_L3.sculta" ;;
  esac
  cat $layers | "$SCULTA" eval --scene --out "house_cottage_L$n.glb" - | head -1
  "$BLENDER" -b --factory-startup -P render_toy.py -- "house_cottage_L$n.glb" "$PWD/renders/house_cottage_L$n.png" 1200 \
    | grep -E 'bounds|Saved|Error' || true
done
