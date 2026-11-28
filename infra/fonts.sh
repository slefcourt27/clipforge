#!/usr/bin/env bash
# Download the open-licensed (OFL/Apache) caption fonts into $1. Used by the Modal image and local dev.
set -euo pipefail
DIR="${1:-./fonts}"; mkdir -p "$DIR"
BASE=https://raw.githubusercontent.com/google/fonts/main
for f in \
  "ofl/montserrat/Montserrat%5Bwght%5D.ttf:Montserrat.ttf" \
  "ofl/bebasneue/BebasNeue-Regular.ttf:BebasNeue-Regular.ttf" \
  "ofl/anton/Anton-Regular.ttf:Anton-Regular.ttf" \
  "ofl/poppins/Poppins-Bold.ttf:Poppins-Bold.ttf" \
  "ofl/poppins/Poppins-ExtraBold.ttf:Poppins-ExtraBold.ttf" \
  "ofl/poppins/Poppins-Black.ttf:Poppins-Black.ttf" \
  "ofl/bangers/Bangers-Regular.ttf:Bangers-Regular.ttf" \
  "apache/luckiestguy/LuckiestGuy-Regular.ttf:LuckiestGuy-Regular.ttf" \
  "apache/permanentmarker/PermanentMarker-Regular.ttf:PermanentMarker-Regular.ttf"; do
  src="${f%%:*}"; dst="${f##*:}"
  [ -s "$DIR/$dst" ] || curl -fsSL "$BASE/$src" -o "$DIR/$dst"
done
