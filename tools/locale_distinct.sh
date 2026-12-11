#!/usr/bin/env bash
# Refuse a locale whose screenshots are another locale's screenshots.
#
# The defect this exists for: a capture that ignores the language it was asked
# for writes the app's own chrome into every locale directory, and a listing then
# shows one language's screens under another language's name. The frames are
# re-encoded on upload, so a byte hash does not see it; the pixels do.
#
# Usage: locale_distinct.sh <shots-root> [floor]
#   <shots-root>  directory whose subdirectories are named <device>_<locale>,
#                 e.g. /tmp/shots/phone_en, /tmp/shots/pad_ar
#   [floor]       fewest frames a locale may have. Default 5.
#
# Exit 0 pass, 1 refused (a locale matches another, or is short/empty), 2 could
# not measure (no way to read the pixels, or nothing to compare).
set -u
ROOT=${1:-}
FLOOR=${2:-5}
if [ -z "$ROOT" ] || [ ! -d "$ROOT" ]; then echo "locale-distinct: no such directory: ${ROOT:-<empty>}"; exit 2; fi

# One way to read a frame, or nothing. Both produce a 16x16 signature of the
# image, so two frames that differ only in how they were encoded collide.
sig() {
  if command -v sips >/dev/null 2>&1; then
    t=$(mktemp -d); sips -z 16 16 "$1" --out "$t/s.png" >/dev/null 2>&1 || { rm -rf "$t"; return 1; }
    sips -s format png "$t/s.png" --out "$t/r.png" >/dev/null 2>&1 || { rm -rf "$t"; return 1; }
    md5 -q "$t/r.png" 2>/dev/null || md5sum "$t/r.png" | cut -d' ' -f1; rm -rf "$t"
  elif command -v python3 >/dev/null 2>&1 && python3 -c 'import PIL' >/dev/null 2>&1; then
    python3 - "$1" <<'PY'
import sys, hashlib
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB").resize((16, 16))
print(hashlib.md5(im.tobytes()).hexdigest())
PY
  else
    return 1
  fi
}

first=$(find "$ROOT" -name '*.png' -type f | head -1)
if [ -n "$first" ] && ! sig "$first" >/dev/null 2>&1; then
  echo "locale-distinct: cannot read frame pixels here, so nothing was compared"; exit 2
fi

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
refused=0; measured=0
# device_locale -> sorted frame list
for d in "$ROOT"/*; do
  [ -d "$d" ] || continue
  base=$(basename "$d")
  case "$base" in
    *_*) dev=${base%_*}; loc=${base##*_} ;;
    *)   echo "locale-distinct: '$base' is not named <device>_<locale>, so it cannot be compared"; exit 2 ;;
  esac
  n=$(find "$d" -maxdepth 1 -name '*.png' -type f | wc -l | tr -d ' ')
  if [ "$n" -eq 0 ]; then
    echo "REFUSED: $dev/$loc has no frames at all"; refused=1; continue
  fi
  if [ "$n" -lt "$FLOOR" ]; then
    echo "REFUSED: $dev/$loc has $n frame(s), below the floor of $FLOOR"; refused=1
  fi
  i=0
  for f in $(find "$d" -maxdepth 1 -name '*.png' -type f | sort); do
    i=$((i+1)); h=$(sig "$f") || { echo "locale-distinct: cannot read $f"; exit 2; }
    echo "$dev $loc $i $h" >> "$tmp/sig"
  done
done

if [ ! -f "$tmp/sig" ]; then
  # Locale directories exist but none holds a frame: that is a refused set, not
  # an unmeasured one. Only a root with nothing in it is unmeasured.
  if [ -n "$(find "$ROOT" -mindepth 1 -maxdepth 1 -type d | head -1)" ]; then
    echo "REFUSED: no frames under $ROOT"; echo "RESULT: REFUSED"; exit 1
  fi
  echo "locale-distinct: nothing to compare under $ROOT"; exit 2
fi

# Every pair of locales on the same device: identical on every frame index both
# have means one of them is the other's art.
awk '{print $1" "$2}' "$tmp/sig" | sort -u > "$tmp/pairs"
while read -r dev loc; do
  awk -v d="$dev" -v l="$loc" '$1==d && $2==l {print $3, $4}' "$tmp/sig" | sort > "$tmp/$dev.$loc"
done < "$tmp/pairs"
for dev in $(awk '{print $1}' "$tmp/pairs" | sort -u); do
  locs=$(awk -v d="$dev" '$1==d {print $2}' "$tmp/pairs" | sort -u)
  set -- $locs
  while [ $# -gt 1 ]; do
    a=$1; shift
    for b in "$@"; do
      [ -s "$tmp/$dev.$a" ] && [ -s "$tmp/$dev.$b" ] || continue
      common=$(comm -12 <(cut -d' ' -f1 "$tmp/$dev.$a") <(cut -d' ' -f1 "$tmp/$dev.$b") | wc -l | tr -d ' ')
      same=$(join "$tmp/$dev.$a" "$tmp/$dev.$b" | awk '$2==$3' | wc -l | tr -d ' ')
      measured=$((measured+1))
      if [ "$common" -gt 0 ] && [ "$same" -eq "$common" ]; then
        echo "REFUSED: $dev $a and $b are the same frames ($same of $common identical) - one of them is the other's art"
        refused=1
      fi
    done
  done
done
echo "locale-distinct: compared $measured locale pair(s) over the floor of $FLOOR"
[ "$refused" -eq 0 ] && { echo "RESULT: PASS"; exit 0; }
echo "RESULT: REFUSED"; exit 1
