#!/bin/bash
# Checks that a screenshot capture run produced a usable, distinct, translated set.
#
#   Usage: verify_shots.sh <shot dir> <lang> [baseline] [package]
#
# What it refuses to pass:
#   - fewer than MIN_SHOTS png files                     (a silent no-op run)
#   - fewer than MIN_DISTINCT different images           (a stuck screen)
#     Five is the floor, not the target: it is the smallest honest set, the count a
#     layout with five screens really produces.
#   - a surface the contract names that the walk neither photographed nor recorded
#     as not applicable with a reason                     (a set short by name)
#     There is no count target. A set is complete when every surface the contract
#     names is photographed, and the count is whatever that comes to. Eight was a
#     number that suited a tap-driven walker; a walker that reaches surfaces by
#     route cannot promise a count it does not control, and a count it cannot reach
#     turns a good set red for no reason. What replaces it is the contract: the ids
#     in the screen table plus REQUIRED_IDS, each one either photographed or marked
#     not applicable with a reason this guard knows.
#   - no manifest, or fewer than MIN_SCREENS screen ids  (a walker that never moved)
#   - a screen id that this app does not capture         (an invented id)
#   - a frame whose coarse hash is not the hash recorded for the id it claims
#                                                        (a shuffled or mislabelled set)
#     Content surfaces (CONTENT_IDS: answer, results) are exempt from this on purpose:
#     their pixels carry what the app computed for this run, so a recorded hash
#     refuses an honest run. They are checked for being rendered instead - a frame
#     that downscales, whose pixels are not another screen's, in a set of one size.
#   - a non-English pass with no baseline, a baseline for another package, a
#     baseline shorter than the pass, or a pass that repeats the English frames
#                                                        (a language switch that did nothing)
#
# An English run writes both tool/shot_baseline_en.txt and tool/shots_screens.txt
# from its own frames, and only when WRITE_TABLE=1; the workflow uploads them so they
# can be committed.
#
# Exit codes, so a workflow can tell an unmeasured run from a broken one:
#   0  verified  - every set was compared against the committed rows for its kind
#   1  failed    - a set was refused
#   2  unmeasured - a set had no committed baseline for its kind, so nothing was
#                   compared. This is not green and it is not a failure of the frames:
#                   seed the baseline with a dispatch that sets WRITE_TABLE=1, then
#                   compare against it. A gate whose first run is green has never
#                   checked anything.
#
# What this script cannot measure here: the contract classification below is exercised
# by a rig that runs it in isolation, because the end-to-end path needs sips for frame
# sizes and downscaling and is unmeasured where sips is absent. A green rig is not a
# green script. The stale-table path (exit 2) names a surface the walker no longer
# walks; it can never turn a failing set green, because that path never exits 0.
set -u
DIR=${1:?shot dir}
LANG_CODE=${2:-en}
BASELINE=${3:-tool/shot_baseline_en.txt}
PKG=${4:-unknown}
VOCAB=${SCREENS_FILE:-tool/shots_screens.txt}
MIN_SHOTS=${MIN_SHOTS:-5}
MIN_DISTINCT=${MIN_DISTINCT:-5}
MIN_SCREENS=${MIN_SCREENS:-5}
TOLERANCE=${TOLERANCE:-1}
# Surfaces whose pixels carry content the app computes for this run: the question
# shown, the verdict, the score. A pinned hash refuses an honest run whose content
# changed, which is every honest run of that screen, so these ids are checked for
# having been rendered instead of for matching a recorded hash (see
# content_structure below). They get no tolerance either way.
CONTENT_IDS=${CONTENT_IDS:-"answer results"}
is_content() { case " $CONTENT_IDS " in *" $1 "*) return 0 ;; esac; return 1; }
# A comparison whose baseline is written by the thing it compares is not a
# comparison. This run may read the table. It may move the baseline only when
# WRITE_TABLE=1 is passed explicitly, and never in the same invocation that
# compares against it.
WRITE_TABLE=${WRITE_TABLE:-0}

# Required screens are the ones every walker reaches on every app, so losing one is
# a regression. Optional ones depend on what the screen offers (a call-to-action
# button, a middle row, an answer step), so they may come and go between runs and
# are never on their own a reason to refuse a run.
# scroll is not here: the scrolled state is the screen main already is, so it stopped
# being a surface and became a check inside the walker (the drag must move the offset
# by more than noise). A set that shipped it was padding, and the marker guard refuses
# two ids on one screen anyway.
REQUIRED_IDS=${REQUIRED_IDS:-"main tab"}
OPTIONAL_IDS=${OPTIONAL_IDS:-"cta detail answer"}
is_optional() { case " $OPTIONAL_IDS " in *" $1 "*) return 0 ;; esac; return 1; }

# A red build has to say what failed and on what inputs, in the job summary and
# in a file the workflow uploads, so nobody has to guess from an exit code.
REPORT=${VERIFY_REPORT:-}
report() {
  if [ -n "$REPORT" ]; then printf '%s\n' "$*" >> "$REPORT"; fi
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then printf '%s\n' "$*" >> "$GITHUB_STEP_SUMMARY"; fi
  return 0
}
die() { echo "::error::$*"; report "FAILED (exit 1): $*"; exit 1; }
# An advisory is not a failure. Codemagic fails a step that prints ::error:: even
# when the shell exits 0, so anything the guard means to advise on has to be a
# warning: a set short of the house target, a comparison that is ambiguous rather
# than conclusive, or a check it could not run. Failing a build over those is how
# a team learns to ignore the guard.
warn() { echo "::warning::$*"; report "WARNING: $*"; return 0; }

# The walker numbers its tabs (tab1, tab2, ...) and the count depends on the app,
# so the table names the family once: tab1..tabN all match "tab".
norm_id() { sed -E 's/^tab[0-9]+$/tab/'; }

# The gate's own synthetic captures produce these hashes. They belong in the gate's
# tests, never in a committed table: a table carrying them refuses the first real
# run and blames the walker for a shuffled manifest. Only a file under a tool/
# directory is checked, which is where the committed table and baseline live, so a
# scratch run (including the gate's own probe) is left alone.
FIXTURE_HASHES="0e13daeeced75fbfad26d8265b0d826ded004bbfc75276a93cdd6c66e3fd72b8
11a13fc03f9c31511c4c69fbb7435c150293b23f049e6123eeb1c95990eb46cd
3c9e15a03eec6442eed90479e46de4cfb4ad893630844403363fbd063c1f5956
46cafe36867df75014d72dcace89fe053ba5010d91c4bf917631b95ea617f6aa
a3edf40403af60cde0dac5e032e47765e8c3c142acffdb1534e9d260d8d7dd51
b2f52e583d3620c18b7d65ddf198a2b2c2a09bf75ca1e901d529cb5a39761272
c898e17cd9040d633ba643e103ada73c9d3a94566e6cb40e93307d28b2577227
dfff4b1b72d7d6f2a5b8ac36463d475f03a5790231f5c57cf8b0e74313439cc6"
refuse_fixture_hashes() {
  local f=$1 h
  [ -f "$f" ] || return 0
  [ "$(basename "$(dirname "$f")")" = "tool" ] || return 0
  for h in $FIXTURE_HASHES; do
    if grep -qi "$h" "$f"; then
      die "$f carries the gate's own synthetic fixture hash $h; that file was not written by a real capture. Strip it to ids only, or empty the baseline, and let the first English run write it."
    fi
  done
  return 0
}

case "$PKG" in
  ""|unknown) die "the package id did not resolve (got '$PKG'); without it the baseline cannot be bound to an app" ;;
esac

refuse_fixture_hashes "$VOCAB"
refuse_fixture_hashes "$BASELINE"

[ -d "$DIR" ] || die "no capture directory at $DIR"

MANIFESTS=$(find "$DIR" -name 'manifest.txt' -not -path '*/live/*' | sort)
[ -n "$MANIFESTS" ] || die "no manifest.txt in the capture; the walker must record which screen each shot is"

NM=$(echo "$MANIFESTS" | wc -l | tr -d ' ')
report "verify_shots: package=$PKG lang=$LANG_CODE"
report "- capture directory: $DIR"
report "- manifests found: $NM"
report "- screen table: $VOCAB"
report "- English baseline: $BASELINE"
if [ -n "${CAPTURE_OUTCOME:-}" ]; then report "- capture step outcome: $CAPTURE_OUTCOME"; fi
report "- tables and frames are in the run's artifacts"


# Every manifest the run produced is checked. A run that captures both a phone and
# a pad writes one per device, and taking only the first left the other set
# unverified: its completeness, its distinctness and its language switch were never
# looked at. Each set is checked in its own subshell, so one failing set cannot hide
# the result for the others.
BASE_ONCE=$(mktemp)
UNVERIFIED=$(mktemp)

verify_manifest() {

# Which device kind this set came from. A directory name is a claim, and a claim is
# not an identity: the kind comes from the walker when the walker says so ("# kind:"
# in the manifest) and otherwise from the frames' own pixel size, which is the thing
# that made one table impossible in the first place. Frames that disagree with each
# other are refused, and so is a manifest whose kind contradicts the pixels.
first_frame=$(awk '$1 != "-" && $1 !~ /^#/ && $1 !~ /(^|\/)live\//{print $1; exit}' "$MANIFEST")
[ -n "$first_frame" ] || die "the manifest names no frame, so the device kind cannot be read"
[ -f "$first_frame" ] || first_frame="$DIR/$first_frame"
[ -f "$first_frame" ] || die "the first frame named in the manifest is not in the capture: $first_frame"
SIZES=$(awk '$1 != "-" && $1 !~ /^#/ && $1 !~ /(^|\/)live\//{print $1}' "$MANIFEST" | while read -r f; do
  [ -f "$f" ] || f="$DIR/$f"
  sips -g pixelWidth -g pixelHeight "$f" 2>/dev/null | awk '/pixelWidth/{w=$2}/pixelHeight/{h=$2}END{if(w&&h)print w"x"h}'
done | sort -u)
SIZE_COUNT=$(echo "$SIZES" | grep -c . || true)
[ "$SIZE_COUNT" -le 1 ] || die "the capture mixes frame sizes: $(echo "$SIZES" | tr '\n' ' '); one set is one device"
PIXELS=$(echo "$SIZES" | head -1)
# The size map is a fast path and a cross-check, not a gate on the hardware. A
# size in it proves the manifest's claim; a size that is not in it means the
# runner image moved, which is not this app's defect. The kind itself comes from
# the workflow, which booted the simulator and cannot be wrong about which one it
# launched - so an untaught size is taken on the manifest's word, with a note
# asking for the size to be added, and never as a reason to refuse a set that is
# otherwise sound. A verifier that turns a new simulator into a fleet-wide red
# teaches everyone that the check is noise.
KNOWN_SIZE=0
case "$PIXELS" in
  727x1580) KIND=phone; KNOWN_SIZE=1 ;;
  928x1238) KIND=pad; KNOWN_SIZE=1 ;;
  *) KIND=$PIXELS ;;
esac
# A row with no kind column is not neutral, it is a wildcard: it would match every
# kind and let a pad frame be compared against a phone hash. Legacy rows are refused
# for matching, and the number of them is reported, because a silent ignore would be
# as bad as the wildcard it replaces.
LEGACY_ROWS=$(grep -v '^#' "$VOCAB" 2>/dev/null | awk 'NF && NF<3' | wc -l | tr -d ' ')
[ "${LEGACY_ROWS:-0}" -eq 0 ] || warn "$LEGACY_ROWS row(s) in $VOCAB name no device kind and are ignored: a row without a kind cannot be matched. Empty the table and let a WRITE_TABLE=1 run write it."
# Frames that cannot be read have no size, so nothing below can match them to a kind.
[ -n "$PIXELS" ] || die "the frames in this set could not be downscaled, so neither their size nor their pixels could be read"
KIND_IN_MANIFEST=$(sed -n 's/^# *kind: *//p' "$MANIFEST" | head -1)
if [ -n "$KIND_IN_MANIFEST" ]; then
  if [ "$KNOWN_SIZE" -eq 1 ]; then
    [ "$KIND_IN_MANIFEST" = "$KIND" ] || die "the manifest says kind $KIND_IN_MANIFEST and its frames are $PIXELS ($KIND); the walker and the pixels disagree"
  else
    # Not taught, but internally consistent: the frames in this set already
    # agreed with each other above, so this is one device at a size this file has
    # not met. Take the kind from the manifest and say the size out loud.
    warn "the frames are $PIXELS, a size this file has not been taught, so the kind '$KIND_IN_MANIFEST' is taken from the manifest rather than checked against it. Add $PIXELS to the size map in this file when you next touch it."
    KIND=$KIND_IN_MANIFEST
  fi
else
  # A verifier that infers the device from the frame size answers a question nobody
  # asked and looks like an answer, and it guesses wrong the first time a capture
  # runs at an unexpected size - which then files the rows under the wrong kind.
  die "the manifest does not name its device kind (no '# kind: phone|pad' line), so this set cannot be matched to a table row. The walker writes that line; a capture from before it did has to be re-taken."
fi

# A screen this device's layout cannot honestly produce is recorded in the
# manifest as not applicable, with the reason, rather than left out silently.
# Only reasons this guard knows are accepted, a screen cannot be both
# photographed and marked not applicable, and a required screen that is missing
# has to carry one of these lines or the capture is incomplete.
# The reasons this guard accepts, and only these: the vocabulary is closed so that
# every gap in a manifest is one somebody chose. no-scroll-extent - the content fits,
# so there is no second frame; no-arrival - the tap was made and the stack did not
# change; paywall - the surface is a plans page we deliberately do not ship, which is
# not the same as a tap that failed and must not be recorded as one;
# no-unlocked-lesson - the lesson screen needs progress this capture does not have;
# one-surface - the app draws this id on the same screen as another id, so there is no
# second surface to photograph and claiming one would be padding.
NA_REASONS="no-scroll-extent no-arrival paywall no-unlocked-lesson one-surface"
NA_IDS=$(awk '$1=="-" {print $2}' "$MANIFEST" | cut -d'#' -f1 | grep . | sort -u)
if awk '$1=="-"' "$MANIFEST" | grep -qv ' not-applicable:'; then
  die "a manifest line marks a screen not applicable without a reason; it must read: - <id>#0 not-applicable:<why>"
fi
for r in $(awk '$1=="-" {print $3}' "$MANIFEST" | sed 's/^not-applicable://' | grep . | sort -u); do
  case " $NA_REASONS " in *" $r "*) ;; *) die "a screen is marked not applicable for a reason this guard does not know: $r" ;; esac
done
if [ -n "$NA_IDS" ]; then
  echo "not applicable on this device: $(echo "$NA_IDS" | tr '\n' ' ')"
fi

# Only the frames the manifest names are screenshots of the app. Anything else in
# the capture directory, such as a live device preview written by a background
# simctl loop, is not, and must not reach the counts below.
FILES=()
MISSING=0
while read -r p id; do
  [ -n "${p:-}" ] || continue
  case "$p" in -|\#*) continue ;; esac
  case "$p" in live/*|*/live/*) continue ;; esac
  if [ -f "$p" ]; then FILES+=("$p")
  elif [ -f "$DIR/$p" ]; then FILES+=("$DIR/$p")
  elif [ -f "$DIR/$(basename "$p")" ]; then FILES+=("$DIR/$(basename "$p")")
  else MISSING=$((MISSING+1)); fi
done < "$MANIFEST"
[ "$MISSING" -eq 0 ] || die "$MISSING frames named in the manifest are not in the capture; the set is incomplete"
N=${#FILES[@]}
echo "captured $N screenshots in $DIR, from the manifest"
[ "$N" -ge "$MIN_SHOTS" ] || die "capture produced $N screenshots; at least $MIN_SHOTS are required"

DISTINCT=$(for f in "${FILES[@]}"; do shasum -a 256 "$f" | cut -d' ' -f1; done | sort -u | wc -l | tr -d ' ')
echo "distinct images: $DISTINCT of $N"
[ "$DISTINCT" -ge "$MIN_DISTINCT" ] || die "only $DISTINCT distinct images; the walker is stuck on one screen"

IDS=$(awk '$1 != "-" && $1 !~ /^#/ && $1 !~ /(^|\/)live\// {print $2}' "$MANIFEST" | grep -v '^$' | cut -d'#' -f1 | sort -u)
COUNT=$(echo "$IDS" | grep -c . || true)
echo "distinct screens in the manifest: $COUNT"
[ "$COUNT" -ge "$MIN_SCREENS" ] || die "the walker recorded $COUNT distinct screens; at least $MIN_SCREENS are required"

# Distinct hashes are not distinct surfaces. Three questions on one mock-exam page
# are three images, three hashes and one screen: the hash check passes a set that is
# padding, and it passed dgsprep's whole set that way. So every photographed line
# carries the screen's own marker - the route it is under, or the title it shows -
# and two ids that resolve to one marker are refused, named, here.
#
# A line without a marker is refused rather than skipped: a guard that only checks
# the markers it happens to find would pass every walker that never learned to write
# one, which is the shape of a gate that cannot fail.
MARKER_ROWS=$(awk '$1 != "-" && $1 !~ /^#/ && $1 !~ /(^|\/)live\// {
    id = $2; sub(/#.*/, "", id); if (id == "") next
    if (id ~ /^tab[0-9]+$/) id = "tab"
    m = ""
    for (i = 3; i <= NF; i++) {
      if ($i ~ /^marker=/) {
        # A title is more than one word - "Timed mock exam" - so the marker is every
        # field from marker= to the end of the line, not just the first token. The
        # rig correct-but-unusual case is what caught this: truncating to one word
        # made "Home" and "Home scrolled" the same screen.
        m = substr($i, 8)
        for (j = i + 1; j <= NF; j++) m = m " " $j
        break
      }
    }
    if (m == "" || m == "-") print id "\t"; else print id "\t" m
  }' "$MANIFEST" | sort -u)
UNMARKED=$(printf '%s\n' "$MARKER_ROWS" | awk -F'\t' 'NF>0 && $1 != "" && $2 == "" {print $1}' | sort -u | tr '\n' ' ')
if [ -n "${UNMARKED// /}" ]; then
  die "no screen marker for:$UNMARKED. Every photographed line must read: <path> <id>#<n> marker=<the screen's own title or route>, so the guard can tell two ids on one screen from two screens. The walker writes it at capture time."
fi
DUPMARK=$(printf '%s\n' "$MARKER_ROWS" | awk -F'\t' 'NF>1 && $2 != "" {print $2}' | sort | uniq -d)
if [ -n "$DUPMARK" ]; then
  # Every duplicated screen is named in one failure, not just the first one found:
  # a run that stops at the first group sends the walker back once per group, and
  # dgsprep had two of them in one set.
  # Not GROUPS: bash keeps the process group ids in that name, and an assignment
  # to it is silently dropped - the message came out as the gid, 1000.
  SAMESCREEN=""
  while IFS= read -r m; do
    [ -n "$m" ] || continue
    ids=$(printf '%s\n' "$MARKER_ROWS" | awk -F'\t' -v m="$m" '$2 == m {print $1}' | sort -u | tr '\n' ' ')
    SAMESCREEN="$SAMESCREEN${SAMESCREEN:+; }${ids% } on \"$m\""
  done <<< "$DUPMARK"
  die "screen ids that are one screen: $SAMESCREEN. Several ids on one screen is padding, not a set: the pixels differ only because the screen's own content does. Photograph a different surface, or record one as \"- <id>#0 not-applicable:<reason>\" and leave it out."
fi
echo "screen markers: $(printf '%s\n' "$MARKER_ROWS" | awk -F'\t' '$2 != "" {print $2}' | sort -u | grep -c . || true) distinct over $COUNT ids"

# The contract is every surface this app's capture walks: the ids in the screen
# table, plus the ones every walker reaches. Each is photographed or it is marked
# not applicable with a reason the guard knows; a missed surface is named here
# rather than counted, so the failure says which screen is missing.
# A table entry the walker no longer walks is a stale table, not a surface this
# run missed. The walker's own id vocabulary is read from the capture test, so the
# two are told apart instead of both being reported as a missed surface. The bound:
# with no capture test at $WALKER_TEST the vocabulary is empty, the distinction
# cannot be made, and a table entry is reported as a miss as before.
TABLE_IDS=$( { [ -f "$VOCAB" ] && grep -v '^#' "$VOCAB" 2>/dev/null | awk 'NF{print $1}'; } | norm_id | sort -u)
CONTRACT_IDS=$( { echo "$TABLE_IDS"; for r in $REQUIRED_IDS; do echo "$r"; done; } | norm_id | sort -u)
WALKER_TEST=${WALKER_TEST:-.github/ci/shots_test.dart}
WALKER_IDS=""
if [ -f "$WALKER_TEST" ]; then
  # Two shapes, because a walker can name a screen where it taps it or declare its
  # screens in a table and tap them by reference: shotScreen('id', ...) and
  # _Screen('id', ...). Reading only the first made every id of a table-driven
  # walker invisible, so the guard refused a complete capture as "screens this app
  # does not capture" - a gate that could not pass. The rig has a case for each.
  WALKER_IDS=$( { grep -oE "shotScreen\('[A-Za-z_0-9]+'" "$WALKER_TEST" | sed -E "s/.*'([A-Za-z_0-9]+)'/\1/"
                  grep -oE "_Screen\('[A-Za-z_0-9]+'" "$WALKER_TEST" | sed -E "s/.*'([A-Za-z_0-9]+)'/\1/"; } | norm_id | sort -u)
  echo "walker surfaces read from $WALKER_TEST: $(echo "$WALKER_IDS" | grep -c . || true)"
else
  echo "walker surfaces not read: $WALKER_TEST is not here, so a table entry this walker no longer walks is reported as a missed surface"
fi
MISSED=""
STALE=""
for want in $CONTRACT_IDS; do
  echo "$IDS" | norm_id | grep -qx "$want" && continue
  echo "$NA_IDS" | grep -qx "$want" && continue
  if [ -n "$WALKER_IDS" ] && echo "$TABLE_IDS" | grep -qx "$want" && ! echo "$WALKER_IDS" | grep -qx "$want"; then
    STALE="$STALE $want"
    continue
  fi
  MISSED="$MISSED $want"
done
if [ -n "$STALE" ]; then
  # A write run is the run that regenerates the table, so it must not be stopped by the
  # staleness it exists to repair. Without this the instruction the guard printed - seed
  # with WRITE_TABLE=1 - was impossible to follow: the seeding run exited 2 on the same
  # stale row and never wrote. A compare run still reports it and compares nothing.
  if [ "${WRITE_TABLE:-0}" = "1" ]; then
    echo "stale table rows this walker no longer walks:$STALE; this run writes the table afresh"
  else
    echo "RESULT: UNMEASURED - the screen table $VOCAB is stale: it names surface(s) this walker no longer walks:$STALE. This run did not miss them; regenerate the table from a capture dispatched with WRITE_TABLE=1."
    exit 2
  fi
fi
if [ -n "$MISSED" ]; then
  die "the capture missed contract surface(s):$MISSED. Photograph each one, or record it in the manifest as \"- <id>#0 not-applicable:<reason>\" with a reason this guard knows, so a short set says which surface it is short of."
fi
# A screen recorded as not applicable was not photographed, so it must not also
# appear among the frames.
for na in $NA_IDS; do
  if echo "$IDS" | norm_id | grep -qx "$na"; then
    die "$na is both photographed and marked not applicable; the manifest contradicts itself"
  fi
done

[ -f "$VOCAB" ] || die "no $VOCAB; the screens this app captures must be listed"
# A table row is a screen id plus the hash that screen produced, so a file of ids
# only (the placeholder) still counts as no table yet.
VROWS=$(grep -v '^#' "$VOCAB" 2>/dev/null | awk 'NF>=2' | grep -c . || true)
if [ "$LANG_CODE" = "en" ] && [ "${VROWS:-0}" -eq 0 ]; then
  # The first English run defines the table, so there is nothing to check its ids
  # against yet. Every later run is checked, including other English runs.
  echo "no committed screen table yet for $KIND; this English run defines it"
else
  # Only this device's rows say what this device captures: the two layouts do not
  # produce the same screens. Reading the whole table regardless of kind let the
  # first set to run define the contract for the second, and that is how a pad-only
  # row became a phone failure. In a write run an id this walker declares is
  # recorded instead of refused, and the tab family is always known.
  KNOWN=$( { grep -v '^#' "$VOCAB" | awk -v K="$KIND" 'NF>=3 && $3==K{print $1}'; \
             [ "$WRITE_TABLE" = "1" ] && echo "$WALKER_IDS"; \
             echo tab; \
             for o in $OPTIONAL_IDS; do echo "$o"; done; } | norm_id | sort -u)
  UNKNOWN=$(comm -23 <(echo "$IDS" | norm_id | sort -u) <(echo "$KNOWN"))
  [ -z "$UNKNOWN" ] || die "the manifest names screens this app does not capture: $(echo "$UNKNOWN" | tr '\n' ' ')"
fi

# Coarse hash per image: 16x16, so layout matters and pixels do not.
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
: > "$TMP/map.txt"
for f in "${FILES[@]}"; do
  sips -z 16 16 "$f" --out "$TMP/c.png" >/dev/null 2>&1 || continue
  echo "$(shasum -a 256 "$TMP/c.png" | cut -d' ' -f1) $(basename "$f")" >> "$TMP/map.txt"
done
COMPARED=$(wc -l < "$TMP/map.txt" | tr -d ' ')
echo "coarse hashes: $COMPARED (skipped $((N-COMPARED)) files that could not be downscaled)"
[ "$COMPARED" -gt 0 ] || die "no frame could be downscaled, so nothing was compared"

# No two different ids may carry the same image. The same id repeating is honest:
# scrolling one screen produces several frames of one screen. Two ids with one
# hash is not, because it claims a screen the walker never reached. This is checked
# inside this run only, so a first run with no table yet is covered too.
IDMAP="$TMP/idmap.txt"
: > "$IDMAP"
while read -r f id; do
  [ -n "${id:-}" ] || continue
  case "$f" in \#*) continue ;; esac
  base=${id%%#*}
  have=$(awk -v F="$(basename "$f")" '$2==F{print $1; exit}' "$TMP/map.txt")
  [ -n "$have" ] && echo "$have $base" >> "$IDMAP"
done < "$MANIFEST"

CONTENT_CHECKED=0
# What a content surface gets instead of a pinned hash: the frame exists, it could
# be downscaled, and its pixels are its own rather than a copy of another screen in
# the same set. What it cannot prove: that the content on it is right, only that the
# screen was reached and rendered something of its own.
content_structure() {
  local base=$1 have=$2 h oid
  if [ -z "$have" ]; then
    die "content frame $base has no coarse hash: it could not be downscaled, so the surface was not rendered"
  fi
  while read -r h oid; do
    [ "$h" = "$have" ] || continue
    [ "$oid" = "$base" ] && continue
    die "content frame $base has the pixels of $oid: a content surface that copies another screen in the same set was not rendered"
  done < "$IDMAP"
  return 0
}
COLLIDED=$(sort -u "$IDMAP" | awk '{print $1}' | uniq -d | head -1)
if [ -n "$COLLIDED" ]; then
  SAMEIDS=$(sort -u "$IDMAP" | awk -v H="$COLLIDED" '$1==H{print $2}' | sort -u | tr '\n' ' ')
  die "two different screens share one image: ${SAMEIDS:-}; the manifest claims screens the walker never reached"
fi

if [ "$LANG_CODE" = "en" ]; then
  # This table is written by English runs, so an English manifest is checked
  # against the table the last verified English run left behind. Translated
  # frames are never compared to it: different text and a mirrored layout change
  # the pixels by construction.
  VPKG0=$(sed -n 's/^# package: //p' "$VOCAB" 2>/dev/null | head -1)
  # A table with no rows is a first run. One that names another app is refused
  # even when it is empty, so a table copied from another app cannot be reused.
  [ -z "$VPKG0" ] || [ "$VPKG0" = "$PKG" ] || die "$VOCAB belongs to $VPKG0, not $PKG"
  # Rows for THIS kind. A run that captures a phone and a pad verifies the first
  # kind, writes its rows, and then meets a table with no rows for the second kind:
  # that is this kind's first run, not a set of frames whose hashes went missing.
  KROWS=$(grep -v '^#' "$VOCAB" 2>/dev/null | awk -v K="$KIND" 'NF>=3 && $3==K' | wc -l | tr -d ' ')
  # A first run for a kind is an unverified baseline, not a pass. Nothing compared
  # here, so the set is reported UNMEASURED and the run cannot go green on it.
  [ "${KROWS:-0}" -gt 0 ] || echo unverified >> "$UNVERIFIED"
  if [ -f "$VOCAB" ] && [ "${KROWS:-0}" -gt 0 ]; then
    EMIS=0
    OPT_NEW=0
    while read -r f id; do
      [ -n "${id:-}" ] || continue
      # A screen the manifest marks not applicable has no frame and no hash, so it
      # cannot be a screen this run failed to record. Its line reads "- <id>#0
      # not-applicable:<why>" and is skipped here, as it already is when the frames
      # are collected.
      case "$f" in -|\#*) continue ;; esac
      base=${id%%#*}
      # A row without a third column predates the per-kind table and matches any
      # kind; a row with one matches only its own.
      want=$(grep -v '^#' "$VOCAB" | awk -v I="$base" -v K="$KIND" 'NF>=3 && $1==I && $3==K{print $2; exit}')
      if [ -z "$want" ]; then
        # The table names the tab family once, so a tab the app grew is looked up
        # through its family instead of being refused as a screen this app cannot
        # show. Its pixels are not compared: it is a new tab, not a mislabelled
        # frame, and this run is where the table records it.
        fam=$(echo "$base" | norm_id)
        if [ "$fam" != "$base" ] && grep -v '^#' "$VOCAB" | awk 'NF{print $1}' | norm_id | grep -qx "$fam"; then
          echo "new tab $base: the table records the family as $fam"
          OPT_NEW=$((OPT_NEW+1))
          continue
        fi
        # An optional screen the table has not recorded yet: this run is where it
        # arrives, so there is nothing to compare it against.
        if [ "$WRITE_TABLE" = "1" ] && echo "$WALKER_IDS" | norm_id | grep -qx "$(echo "$base" | norm_id)"; then
          echo "new surface $base for $KIND: the table records it"
          OPT_NEW=$((OPT_NEW+1))
          continue
        fi
        is_optional "$base" || die "no recorded hash for screen $base in $VOCAB"
        OPT_NEW=$((OPT_NEW+1))
        continue
      fi
      have=$(awk -v F="$(basename "$f")" '$2==F{print $1; exit}' "$TMP/map.txt")
      if is_content "$base"; then
        content_structure "$base" "$have"
        CONTENT_CHECKED=$((CONTENT_CHECKED+1))
        continue
      fi
      if [ "$have" != "$want" ]; then
        EMIS=$((EMIS+1))
      fi
    done < "$MANIFEST"
    echo "English frames whose id does not match the committed screen table: $EMIS (tolerance $TOLERANCE); optional screens new to the table: $OPT_NEW"
    echo "content surfaces checked structurally, hash recorded and not compared: $CONTENT_CHECKED"
    # A write run is about to replace these rows, so a mismatch with them is the thing
    # it is there to fix, not a reason to refuse it: without this, the run the guard
    # tells you to dispatch to regenerate a table is refused by the table it replaces.
    if [ "${WRITE_TABLE:-0}" = "1" ]; then
      [ "$EMIS" -eq 0 ] || echo "write run: $EMIS frame(s) differ from the table it replaces; the table is rewritten from this capture"
    else
      [ "$EMIS" -le "$TOLERANCE" ] || die "$EMIS English frames do not match the screen table for the id they claim; the manifest is shuffled or mislabelled"
    fi
  else
    echo "no committed rows for $KIND yet; nothing to compare this English manifest against"
  echo unverified >> "$UNVERIFIED"
  fi
  # A walker that stops reaching a screen must not quietly redefine the app's
  # screen set: the table may grow, never shrink.
  # Only the required screens are held to this: an optional screen that this run
  # did not reach is not a regression, and the table records what the run walked.
  REQRE=$(echo "$REQUIRED_IDS" | tr ' ' '|')
  OLDREQ=$(grep -v '^#' "$VOCAB" 2>/dev/null | awk -v K="$KIND" 'NF>=3 && $3==K{print $1}' | norm_id | sort -u | grep -E "^($REQRE)$" || true)
  if [ -n "$OLDREQ" ]; then
    GONE=$(comm -23 <(echo "$OLDREQ") <(echo "$IDS" | norm_id | sort -u) | tr '\n' ' ')
    for na in $NA_IDS; do GONE=$(echo ${GONE:-} | tr ' ' '\n' | grep -vx "$na" | tr '\n' ' '); done
    [ -z "$(echo ${GONE:-} | tr -d ' ')" ] || die "the capture no longer walks required screens the table records: $GONE; a walker regression must not shrink the table"
  fi
  # Each device kind writes its own rows, once. A run that captures a phone and a
  # pad therefore records both, and a later run of either kind is compared against
  # its own rows instead of the other layout's.
  if [ "$WRITE_TABLE" != "1" ]; then
    echo "comparison only: WRITE_TABLE is not 1, so this run recorded no $KIND rows; dispatch a run with WRITE_TABLE=1 to move the table"
  elif [ -s "$BASE_ONCE.$KIND" ]; then
    echo "the $KIND set already wrote its rows to $BASELINE and $VOCAB; leaving them alone"
  else
  : > "$BASE_ONCE.$KIND"
  if [ ! -s "$BASELINE" ]; then
  {
    echo "# Coarse 16x16 hashes of the English capture frames."
    echo "# package: $PKG"
    echo "# Written by tool/verify_shots.sh. Commit it so a non-English pass can be checked."
  } > "$BASELINE"
  fi
  awk '{print $1}' "$TMP/map.txt" | sort -u >> "$BASELINE"
  # A later run of the same kind must not grow the file: keep the header and one
  # row per hash.
  { grep '^#' "$BASELINE" || true; grep -v '^#' "$BASELINE" | sort -u; } > "$TMP/b.new" \
    && mv "$TMP/b.new" "$BASELINE"
  if [ ! -s "$VOCAB" ]; then
  {
    echo "# Screens this capture walks, with the coarse hash each one produces and the"
    echo "# device kind it came from."
    echo "# package: $PKG"
    echo "# Written by tool/verify_shots.sh on an English run. English manifests are checked"
    echo "# against the rows for their own kind. Translated frames are not: different text"
    echo "# and a mirrored layout change the pixels, so a comparison with this table would"
    echo "# refuse every translated pass."
  } > "$VOCAB"
  fi
  { grep '^#' "$VOCAB" || true
    grep -v '^#' "$VOCAB" | awk -v K="$KIND" 'NF && !($3==K)'
  } > "$TMP/v.keep" && mv "$TMP/v.keep" "$VOCAB"
  {
    while read -r f id; do
      [ -n "${id:-}" ] || continue
      case "$f" in \#*) continue ;; esac
      h=$(awk -v F="$(basename "$f")" '$2==F{print $1; exit}' "$TMP/map.txt")
      [ -n "$h" ] && echo "${id%%#*} $h $KIND"
    done < "$MANIFEST" | sort -u
  } >> "$VOCAB"
  { grep '^#' "$VOCAB" || true; grep -v '^#' "$VOCAB" | sort -u; } > "$TMP/v.new" \
    && mv "$TMP/v.new" "$VOCAB"
  echo "wrote $KIND rows to $BASELINE ($(grep -vc '^#' "$BASELINE") hashes) and $VOCAB"
  # Two assertions on the writer itself, matching the nine repos that carry them: a row
  # filter that matches nothing wrote an empty table this morning and the job stayed
  # green, because a write run reports UNMEASURED and UNMEASURED reads like a state
  # rather than a failure.
  #
  # One difference from the nine, and it is deliberate: a manifest line that starts with
  # '-' is a named gap, not a dropped frame. This walker records gaps on purpose
  # (not-applicable:no-arrival), so the check skips those lines. Without the skip, the
  # guard fails a capture that correctly recorded a gap, which is the same defect in the
  # other direction: a gate that cannot pass.
  grep -v '^#' "$VOCAB" | awk -v K="$KIND" 'NF>=3 && $3==K' > "$TMP/krows"
  WROTE=$(grep -c . "$TMP/krows" || true)
  [ "${WROTE:-0}" -gt 0 ] || die "the writer wrote no $KIND rows to $VOCAB; an empty table is a failed write, not a result"
  MISSING=""
  while read -r f id; do
    [ -n "${id:-}" ] || continue
    case "$f" in \#*|-) continue ;; esac
    base=${id%%#*}
    grep -q "^$base " "$TMP/krows" || MISSING="$MISSING $base"
  done < "$MANIFEST"
  [ -z "$MISSING" ] || die "the table writer dropped frame id(s) this capture declared:$MISSING - every declared frame is either a row in the table or a named gap in the manifest"
  fi
  return 0
fi

[ -f "$BASELINE" ] || die "no English baseline at $BASELINE; run an English capture and commit the file it writes before trusting a non-English pass"
BPKG=$(sed -n 's/^# package: //p' "$BASELINE" | head -1)
[ "$BPKG" = "$PKG" ] || die "$BASELINE belongs to $BPKG, not $PKG; the comparison would be meaningless"
BHASHES=$(grep -v '^#' "$BASELINE" | grep -c . || true)
# A baseline shorter than this pass is the one this same run wrote: a build that
# captures English and then a translation in one dispatch fills it during the
# English pass, so refusing it here would spend the minutes and prove nothing.
# It is reported, not trusted: with no full English set there is nothing to
# compare, so the language-switch count below is skipped rather than guessed.
SWITCH_CHECK=1
if [ "$BHASHES" -lt "$COMPARED" ]; then
  SWITCH_CHECK=0
  warn "$BASELINE holds $BHASHES hashes and this pass produced $COMPARED frames; it was written by this run's English pass, so the language-switch comparison is skipped and this set is not proven translated"
fi

SAME=0
if [ "$SWITCH_CHECK" -eq 1 ]; then
SAME=$(comm -12 <(awk '{print $1}' "$TMP/map.txt" | sort -u) <(grep -v '^#' "$BASELINE" | sort -u) | wc -l | tr -d ' ')
# A language switch that did not take effect makes every frame English. A frame
# or two matching is not that: at 16x16 a screen with almost no text on it hashes
# the same whatever language its chrome is in, so a light layout collides with its
# English twin while the rest of the set is properly translated. Fail on nearly
# all of the set matching, and name the frames that did, so a real failure is
# still caught and a collision is visible instead of fatal.
THRESH=$(( (COMPARED * 4 + 4) / 5 ))
MATCHED=$(comm -12 <(awk '{print $1}' "$TMP/map.txt" | sort -u) <(grep -v '^#' "$BASELINE" | sort -u) | while read -r h; do awk -v H="$h" '$1==H{print $2}' "$TMP/map.txt"; done | tr '\n' ' ')
echo "$LANG_CODE pass: $SAME of $COMPARED frames appear in the $BHASHES English hashes (fails at $THRESH)"
if [ "$SAME" -lt "$THRESH" ]; then
  [ -z "${MATCHED:-}" ] || warn "frames identical to the English set, below the failure threshold and not proof either way: $MATCHED"
else
  die "$SAME of $COMPARED $LANG_CODE frames are identical to the English ones ($MATCHED); the language switch did not take effect"
fi
fi

# A translated frame is not compared with the English table: different text and a
# mirrored layout change the pixels by construction, so every frame would
# mismatch. What is left to check is that each frame names a different screen of
# this app, and that the pass is really translated (the count above).
# The occurrence number is decoration, not identity: main#1 and main#2 are two
# frames of one screen, and comparing the whole "id#n" string lets exactly that
# false name through - one screen presented as two. Strip it before the test, so
# a repeated id is refused whatever numbers its rows carry.
DUP=$(awk '$1 !~ /^#/ && $1 !~ /(^|\/)live\// {print $2}' "$MANIFEST" | cut -d'#' -f1 | grep -v '^$' | sort | uniq -d | wc -l | tr -d ' ')
echo "screen ids named more than once: $DUP"
[ "$DUP" -eq 0 ] || die "$DUP screen ids appear more than once in the manifest; each frame must name a different screen, and an occurrence number does not make a second frame a second screen"
warn "a translated frame swapped between two ids is not caught here; catching that needs a per-language table"

}

FAILED=0
SETS=0
UNMEASURED=0
for MANIFEST in $MANIFESTS; do
  SETS=$((SETS + 1))
  echo "== capture set $MANIFEST"
  # The set's own exit code is kept, not flattened to "not zero". 1 is a set that is
  # wrong and 2 is a set that was not measured - a stale table, or no baseline for its
  # kind - and the workflow answers those with different words and different repairs.
  # Flattening them sent a stale table down the "Comparison failed" path, which tells
  # the next reader the frames are wrong when nothing was compared at all.
  rc=0
  ( verify_manifest ) || rc=$?
  case "$rc" in
    0) ;;
    2) UNMEASURED=$((UNMEASURED + 1)) ;;
    *) FAILED=$((FAILED + 1)) ;;
  esac
done
[ "$FAILED" -eq 0 ] || die "$FAILED of $SETS capture sets failed verification"
if [ "$UNMEASURED" -gt 0 ] || [ -s "$UNVERIFIED" ]; then
  # A gate whose first run is green has never checked anything.
  if [ "$UNMEASURED" -gt 0 ]; then
    report "RESULT: UNMEASURED (exit 2; $SETS capture sets, lang $LANG_CODE, package $PKG): $UNMEASURED set(s) were recorded and not verified - a stale screen table or no committed baseline for the kind. Regenerate the table or seed the baseline with a capture dispatched with WRITE_TABLE=1, then compare against it."
    echo "RESULT: UNMEASURED - $UNMEASURED of $SETS capture sets were not verified"
  else
    # A write run compared nothing because it is the run that defines what later runs
    # are compared against. Saying "0 of 2 sets were not verified" reads like a fault.
    report "RESULT: SEEDED (exit 2; $SETS capture sets, lang $LANG_CODE, package $PKG): this was a write run, so the table and baseline were written and nothing was compared. The next run compares against them."
    echo "RESULT: SEEDED - the table and baseline were written; nothing was compared by design"
  fi
  exit 2
fi
echo "all $SETS capture sets verified"
report "RESULT: PASS (exit 0; $SETS capture sets, lang $LANG_CODE, package $PKG)"
