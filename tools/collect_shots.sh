#!/usr/bin/env bash
# Collect capture artifacts for several locales into one shots root, then refuse
# the collection if any locale is another locale's art.
#
# The capture runs one language per dispatch, so the only place a language can be
# compared against another language is where the sets are brought together - this
# step. It runs before anything is uploaded, and it is the reason a wrong-language
# set cannot reach a listing again.
#
# Usage: collect_shots.sh <repo> <out-dir> <locale>=<run-id> [...]
#   GH_TOKEN must hold a token that can read the repo's artifacts.
#   Artifact names are expected to be "shots"; the directory inside must be
#   <device>_<locale> (phone_en, pad_ar, ...), which is what the capture writes.
set -u
REPO=${1:-}; OUT=${2:-}; shift 2 || true
[ -z "$REPO" ] || [ -z "$OUT" ] || [ $# -eq 0 ] && { echo "usage: collect_shots.sh <repo> <out-dir> <locale>=<run-id> [...]"; exit 2; }
[ -n "${GH_TOKEN:-}" ] || { echo "collect_shots: GH_TOKEN is not set, so nothing could be fetched"; exit 2; }
mkdir -p "$OUT"
for spec in "$@"; do
  loc=${spec%%=*}; run=${spec#*=}
  aid=$(curl -s -H "Authorization: token $GH_TOKEN" \
    "https://api.github.com/repos/$REPO/actions/runs/$run/artifacts" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); a=[x for x in d.get("artifacts",[]) if x["name"]=="shots"]; print(a[0]["id"] if a else "")')
  [ -n "$aid" ] || { echo "collect_shots: run $run has no shots artifact"; exit 2; }
  tmp=$(mktemp -d)
  curl -sL -H "Authorization: token $GH_TOKEN" \
    "https://api.github.com/repos/$REPO/actions/artifacts/$aid/zip" -o "$tmp/shots.zip"
  unzip -q -o "$tmp/shots.zip" -d "$tmp/x" || { echo "collect_shots: could not unzip run $run"; exit 2; }
  found=0
  for d in "$tmp"/x/*/; do
    b=$(basename "$d")
    case "$b" in
      *_"$loc") mkdir -p "$OUT/$b"; cp "$d"*.png "$OUT/$b/" 2>/dev/null; found=1 ;;
    esac
  done
  rm -rf "$tmp"
  [ "$found" -eq 1 ] || { echo "collect_shots: run $run produced no directory for locale $loc"; exit 2; }
  echo "collected $loc from run $run"
done
HERE=$(cd "$(dirname "$0")" && pwd)
bash "$HERE/locale_distinct.sh" "$OUT" "${FLOOR:-5}"
