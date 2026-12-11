#!/bin/bash
# rig_verify_shots.sh - runs tool/verify_shots.sh against fixtures, in isolation.
#
# The rule this exists for: every gate needs a case where it MUST fail and a case
# where the input is correct but unusual. Seven gates in this repo could not see
# what they were checking, and each one failed a correct capture - a manifest with
# a named gap, a walker that declares its screens in a table, a pad set whose kind
# comes from its pixels. Those are cases here, next to the ones that must be
# refused, so the next defect shows up in seconds instead of in a 20-minute run.
#
# The fleet this guard serves, measured rather than assumed: two shapes of navigator
# (a pages-based one, and a Navigator 1.0 one whose widget.pages is empty however deep
# the stack goes) and two shapes of walker (one that names a screen where it taps, one
# that declares its screens in a table and taps them by reference). A predicate proven
# on one shape broke the other twice in a single night, so every case below names the
# shape it covers, and a port to a new app starts by adding the shape it does not have.
#
# The screen marker is a pair on purpose: the route without its hash, plus the screen's
# own title. The title alone collapses two tabs that share one shell route, and the route
# alone collapses three questions on one page into one screen. Each half is insufficient
# and the pair is what names a screen. Do not simplify it to one of the two - the two
# cases below (one_screen_three_ids and distinct_markers_with_spaces) are the pair that
# fails if you do.
#
# On macOS sips is real. Elsewhere the rig puts a stand-in on PATH built from
# ImageMagick, because the gate only asks sips for a pixel size and a 16x16
# downscale. A green rig is not a green gate: this exercises the contract, the
# writer and the refusals, not a real capture.
#
#   Usage: tool/rig_verify_shots.sh [-v]     exit 0 = every case behaved
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
GATE=${GATE:-$HERE/verify_shots.sh}
VERBOSE=${1:-}
PKG=com.roidnet.rig
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
BIN=$W/bin; mkdir -p "$BIN"

if ! command -v sips >/dev/null 2>&1; then
  if command -v magick >/dev/null 2>&1; then IM=magick
  elif command -v convert >/dev/null 2>&1; then IM=convert
  else echo "rig: no sips and no ImageMagick; cannot make frames here" >&2; exit 3; fi
  command -v identify >/dev/null 2>&1 || { echo "rig: no sips and no ImageMagick identify" >&2; exit 3; }
  cat > "$BIN/sips" <<'SIPS'
#!/bin/bash
# Stand-in for macOS sips: pixel size, and a 16x16 downscale. Only the two calls
# verify_shots.sh makes are supported, and anything else fails loudly rather than
# pretending, so a new sips call in the gate shows up as a rig failure.
# Its own shell, so it finds its own resize tool: the rig's $IM is not inherited.
if command -v magick >/dev/null 2>&1; then IM=magick; else IM=convert; fi
args=("$@"); out=""; in=""; w=""; h=""; i=0
while [ $i -lt ${#args[@]} ]; do
  case "${args[$i]}" in
    -g) i=$((i+2)) ;;
    -z) h=${args[$((i+1))]}; w=${args[$((i+2))]}; i=$((i+3)) ;;
    --out) out=${args[$((i+1))]}; i=$((i+2)) ;;
    -*) echo "sips-standin: unsupported flag ${args[$i]}" >&2; exit 1 ;;
    *) in=${args[$i]}; i=$((i+1)) ;;
  esac
done
[ -n "$in" ] || { echo "sips-standin: no input file" >&2; exit 1; }
if [ -n "$out" ]; then
  [ -n "$w" ] && [ -n "$h" ] || { echo "sips-standin: -z needs two numbers" >&2; exit 1; }
  # -strip and the excluded chunks matter: ImageMagick stamps date:create/date:modify
  # into a PNG, so two downscales of one image hash differently and every fixture
  # looks like a shuffled table. sips writes no such chunk; the stand-in must not.
  "$IM" "$in" -resize "${w}x${h}!" -strip -define png:exclude-chunk=time,date,text "PNG24:$out" 2>/dev/null || exit 1
else
  dims=$(identify -format '%w %h' "$in[0]" 2>/dev/null) || exit 1
  printf '  pixelWidth: %s\n  pixelHeight: %s\n' "${dims%% *}" "${dims##* }"
fi
SIPS
  chmod +x "$BIN/sips"
fi
export PATH=$BIN:$PATH

frame() { "$IM" -size "$2x$3" "xc:$4" -fill white -pointsize 140 -gravity center -annotate +0+0 "$5" "$1"; }
coarse() { sips -z 16 16 "$1" --out "$W/c.png" >/dev/null 2>&1 || return 1; shasum -a 256 "$W/c.png" | cut -d' ' -f1; }

CASE=""; OK=0; BAD=0; FAILED_NAMES=""
# check <want-exit> <message-pattern-or-empty> [VAR=VAL ...]
check() {
  local want=$1 pat=$2; shift 2
  local out rc
  out=$(cd "$D" && env "$@" bash "$GATE" "$D/shots" en "$D/base.txt" "$PKG" 2>&1); rc=$?
  if [ "$rc" -eq "$want" ] && { [ -z "$pat" ] || printf '%s' "$out" | grep -q "$pat"; }; then
    if [ "$want" -eq 0 ]; then printf 'ok    %-38s exit %s  [verified]\n' "$CASE" "$rc"
    else printf 'ok    %-38s exit %s  [refused: %s]\n' "$CASE" "$rc" "$pat"; fi
    OK=$((OK+1))
    [ "$VERBOSE" = "-v" ] && printf '%s\n' "$out" | sed 's/^/      | /'
  else
    printf 'FAIL  %-38s exit %s, wanted %s%s\n' "$CASE" "$rc" "$want" "${pat:+ matching \"$pat\"}"
    printf '%s\n' "$out" | sed 's/^/      | /' | tail -30
    BAD=$((BAD+1)); FAILED_NAMES="$FAILED_NAMES $CASE"
  fi
  return 0
}

# One phone set of four frames plus whatever the case adds. Every case starts from
# this, so a case reads as the one thing it changes.
base_phone() {
  CASE=$1; D=$W/$CASE; mkdir -p "$D/shots"
  frame "$D/shots/main.png"   727 1580 '#102030' main
  frame "$D/shots/tab1.png"   727 1580 '#204060' tab1
  frame "$D/shots/scroll.png" 727 1580 '#305080' scroll
  frame "$D/shots/detail.png" 727 1580 '#4060a0' detail
  # The manifest names its device kind: inference guesses, and the guess decides
  # which table rows the frames are filed under.
  echo "# kind: phone" > "$D/manifest"
  for id in main tab1 scroll detail; do echo "$id.png $id#0 marker=$id" >> "$D/manifest"; done
}
# table <kind> <ids...> and baseline <ids...>, both from the frames' own hashes
table() {
  local kind=$1; shift
  { echo '# rig table'; echo "# package: $PKG"; } > "$D/table.txt"
  local id; for id in "$@"; do printf '%s %s %s\n' "$id" "$(coarse "$D/shots/$id.png")" "$kind"; done >> "$D/table.txt"
}
baseline() {
  { echo "# package: $PKG"; local id; for id in "$@"; do coarse "$D/shots/$id.png"; done; } > "$D/base.txt"
}
walker_shot() { { local id; for id in "$@"; do echo "await shotScreen('$id', '$id');"; done; } > "$D/walker.dart"; }
walker_table() { { echo 'final screens = <_Screen>['; local id; for id in "$@"; do echo "  _Screen('$id', label: '$id'),"; done; echo '];'; } > "$D/walker.dart"; }
run() { # the common environment first, then this case's overrides, which win
  local want=$1 pat=$2; shift 2
  check "$want" "$pat" MIN_SHOTS=4 MIN_DISTINCT=4 MIN_SCREENS=4 \
    REQUIRED_IDS="main tab scroll" OPTIONAL_IDS="cta detail answer" CONTENT_IDS="answer results" \
    SCREENS_FILE="$D/table.txt" WALKER_TEST="$D/walker.dart" "$@"
}
finish_set() { cp "$D/manifest" "$D/shots/manifest.txt"; }

echo "rig: $GATE"

# ---- correct but unusual -------------------------------------------------------
# A walker that declares its screens in a table and taps them by reference. The
# table has no row for detail yet, so detail can be known only through the walker's
# own declaration - which is the thing the extraction has to read. With the table
# already carrying every id this case passed a gate that had lost the table form,
# so the id it checks has to be the one the table does not have.
base_phone table_walker_new_surface; finish_set
table phone main tab1 scroll; baseline main tab1 scroll
walker_table main tab1 scroll detail
run 0 "capture sets verified" WRITE_TABLE=1 OPTIONAL_IDS="cta answer"

# The same shape with the inline form, as the control: the table form must not be
# the only thing that works, and this case has to stay green when that one breaks.
base_phone inline_walker_new_surface; finish_set
table phone main tab1 scroll; baseline main tab1 scroll
walker_shot main tab1 scroll detail
run 0 "capture sets verified" WRITE_TABLE=1 OPTIONAL_IDS="cta answer"

# A manifest with no device kind. The gate must refuse rather than infer the kind
# from the frame size: an inferred kind files the rows under a device the walker
# never claimed, and the next run compares a phone set against an iPad table.
base_phone no_kind_in_manifest; finish_set
awk '!/^# kind:/' "$D/shots/manifest.txt" > "$D/m3" && mv "$D/m3" "$D/shots/manifest.txt"
table phone main tab1 scroll; baseline main tab1 scroll
walker_shot main tab1 scroll
run 1 "does not name its device kind"

# A manifest that names a gap on purpose, with the write on: the writer must skip
# the gap line instead of reporting it as a frame it dropped.
base_phone named_gap_write; echo '- cta#0 not-applicable:no-scroll-extent' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail cta
run 0 "capture sets verified" WRITE_TABLE=1

# A required surface the layout cannot produce, recorded as a gap with a reason the
# guard knows: not applicable is a complete answer, not a missing frame.
base_phone required_gap
awk '$1!="-" && $2=="scroll#0"{next}1' "$D/manifest" > "$D/m2" && mv "$D/m2" "$D/manifest"
echo '- scroll#0 not-applicable:no-scroll-extent' >> "$D/manifest"; finish_set
table phone main tab1 detail; baseline main tab1 detail
walker_table main tab1 scroll detail
run 0 "capture sets verified" MIN_SHOTS=3 MIN_DISTINCT=3 MIN_SCREENS=3

# A pad set whose kind comes from the frames' pixels, with no "# kind:" line: the
# pad layout has its own rows and must be verified against them, not the phone's.
CASE=pad_from_pixels; D=$W/$CASE; mkdir -p "$D/shots"
frame "$D/shots/main.png" 928 1238 '#102030' main; frame "$D/shots/tab1.png" 928 1238 '#204060' tab1
frame "$D/shots/scroll.png" 928 1238 '#305080' scroll; frame "$D/shots/detail.png" 928 1238 '#4060a0' detail
echo "# kind: pad" > "$D/manifest"; for id in main tab1 scroll detail; do echo "$id.png $id#0 marker=$id" >> "$D/manifest"; done
echo '- cta#0 not-applicable:no-scroll-extent' >> "$D/manifest"; finish_set
table pad main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail
run 0 "capture sets verified"

# A content surface with no table row: its pixels carry what the app computed, so
# the table cannot pin it and the run that reaches it is where it is recorded.
base_phone content_no_row
frame "$D/shots/answer.png" 727 1580 '#5070c0' answer; echo 'answer.png answer#0 marker=Results' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail answer
run 0 "capture sets verified"

# Several ids on one screen. The pixels differ because the screen's own content
# differs - three questions on one mock page - so the hash check sees three distinct
# images and passes a set that is one surface photographed three times. This is the
# dgsprep set as it stands, reduced to a fixture: detail, answer and mock all on the
# Timed mock exam page. The markers carry spaces, because a real title does.
base_phone one_screen_three_ids
frame "$D/shots/answer.png" 727 1580 '#5070c0' answer
frame "$D/shots/mock.png"   727 1580 '#60a0d0' mock
{ echo '# kind: phone'; echo 'main.png main#0 marker=Home'
  echo 'tab1.png tab1#0 marker=Settings'
  echo 'scroll.png scroll#0 marker=Home scrolled'
  echo 'detail.png detail#0 marker=Timed mock exam'
  echo 'answer.png answer#0 marker=Timed mock exam'
  echo 'mock.png mock#0 marker=Timed mock exam'; } > "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail answer mock
run 1 "are one screen" MIN_SHOTS=4 MIN_DISTINCT=4 MIN_SCREENS=4 OPTIONAL_IDS="cta answer mock"

# The same six frames with a marker that really is different for each screen: the
# correct-but-unusual half of the rule. A guard that refused a marker containing a
# space, or one id that differs only by case, would fail this and pass nothing real.
base_phone distinct_markers_with_spaces
frame "$D/shots/answer.png" 727 1580 '#5070c0' answer
frame "$D/shots/mock.png"   727 1580 '#60a0d0' mock
{ echo '# kind: phone'; echo 'main.png main#0 marker=Home'
  echo 'tab1.png tab1#0 marker=Settings'
  echo 'scroll.png scroll#0 marker=Home scrolled'
  echo 'detail.png detail#0 marker=Quick practice'
  echo 'answer.png answer#0 marker=Results'
  echo 'mock.png mock#0 marker=Timed mock exam'; } > "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail answer mock
run 0 "capture sets verified" MIN_SHOTS=4 MIN_DISTINCT=4 MIN_SCREENS=4 OPTIONAL_IDS="cta answer mock"

# A line with no marker at all. A guard that only checks the markers it finds passes
# every walker that never learned to write one, so this must be refused, not skipped.
base_phone missing_marker
awk '$2=="detail#0"{print $1, $2; next}1' "$D/manifest" > "$D/m2" && mv "$D/m2" "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail
run 1 "no screen marker"

# A table whose rows disagree with the frames, on a write run: the run is about to
# replace those rows, so the disagreement is what it repairs, not a reason to refuse it.
# Before this case the run the guard tells you to dispatch to regenerate a table was
# refused by the table it was regenerating, and both ekpssprep and nooraniqaida hit it.
base_phone write_run_over_old_table; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail
run 0 "capture sets verified" WRITE_TABLE=1

# A table that names a surface this walker no longer walks, on a write run: the run
# that regenerates the table must not be stopped by the staleness it repairs. The
# instruction the guard prints says to dispatch WRITE_TABLE=1, and before this case a
# write run exited 2 on the same stale row and never wrote - an instruction nobody could
# follow, which ekpssprep hit on its first run after the scroll frame was retired.
base_phone stale_table_write
awk '$2!="scroll#0"' "$D/manifest" > "$D/m2" && mv "$D/m2" "$D/manifest"; rm -f "$D/shots/scroll.png"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 detail
run 0 "writes the table afresh" WRITE_TABLE=1 MIN_SHOTS=3 MIN_DISTINCT=3 MIN_SCREENS=3

# The same table on a compare run: nothing is compared, and the message says why.
base_phone stale_table_compare
awk '$2!="scroll#0"' "$D/manifest" > "$D/m2" && mv "$D/m2" "$D/manifest"; rm -f "$D/shots/scroll.png"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 detail
run 2 "is stale" MIN_SHOTS=3 MIN_DISTINCT=3 MIN_SCREENS=3

# ---- must fail ----------------------------------------------------------------
# An id the app does not capture.
base_phone invented_id
frame "$D/shots/bogus.png" 727 1580 '#6080e0' bogus; echo 'bogus.png bogus#0 marker=Nowhere' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail
run 1 "does not capture"

# A required surface neither photographed nor gapped.
base_phone missed_surface; awk '$2!="scroll#0"' "$D/manifest" > "$D/m2" && mv "$D/m2" "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail
run 1 "missed contract surface" MIN_SHOTS=3 MIN_DISTINCT=3 MIN_SCREENS=3

# Two ids carrying one image: padding, which is what a set short by name looks like
# when it is dressed up as a longer one.
base_phone padded_set
cp "$D/shots/detail.png" "$D/shots/cta.png"; echo 'cta.png cta#0 marker=cta' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail cta
run 1 "share one image"

# A gap line with no reason.
base_phone gap_no_reason; echo '- cta#0' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail cta
run 1 "without a reason"

# A paywall gap: the reason exists because it was chosen - the app links to a plans
# page we do not ship - so the manifest says paywall and not no-arrival, which would
# tell the next reader the tap failed.
base_phone paywall_gap; echo '- pro#0 not-applicable:paywall' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail pro
run 0 "capture sets verified"

# A surface the app draws on another id's screen, recorded as such instead of being
# photographed a second time. This is what the walker writes when its own marker says
# the screen it just reached is the one it already has; the guard accepts it, and the
# rig has it next to unknown_reason so the vocabulary stays closed but not too small.
base_phone one_surface_gap; echo '- answer#0 not-applicable:one-surface' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail answer
run 0 "capture sets verified"

# A reason nobody chose is refused. The vocabulary is closed on purpose: an open one
# turns every misspelling into a gap the guard silently accepts.
base_phone unknown_reason; echo '- pro#0 not-applicable:because' >> "$D/manifest"; finish_set
table phone main tab1 scroll detail; baseline main tab1 scroll detail
walker_table main tab1 scroll detail pro
run 1 "does not know"

# Frames that are not images: nothing can be downscaled, so nothing was compared.
base_phone unreadable_frames
for id in main tab1 scroll detail; do printf 'not a png: %s\n' "$id" > "$D/shots/$id.png"; done; finish_set
{ echo '# rig table'; echo "# package: $PKG"; } > "$D/table.txt"; : > "$D/base.txt"
walker_table main tab1 scroll detail
run 1 "could not be downscaled" WRITE_TABLE=1

echo
if [ "$BAD" -eq 0 ]; then
  echo "rig: $OK cases behaved, 0 failed"
  exit 0
fi
echo "rig: $BAD case(s) misbehaved:$FAILED_NAMES"
exit 1
