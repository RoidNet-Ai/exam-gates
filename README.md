# exam-gates

Canonical copies of the gate files the exam-prep fleet runs, and the script that checks
or writes them into an app repo.

## Why

`tools/release_gate.py` exists in every exam-prep repo. Until this repository existed it
existed only as ten per-repo copies, three at one md5 and seven at another: a shared rule
with no shared source is one rule per repo that happens to agree today. This is the source.

## Files

- `tools/release_gate.py` - the canonical release gate, including G10's behaviour rig.
- `tools/verify_shots.sh` - the canonical shot verifier: the contract check, the
  per-kind screen table, and the two assertions on the table writer.
- `tools/dart/walker_stack_test.dart` - the arrival predicate held to five cases. It
  imports the repo's own `.github/ci/shots_test.dart`, so it fails to compile in a
  repo whose walker lacks `StackTop`/`stackTop`/`arrivalReason`, and it fails on the
  depth-two push when the predicate is a canPop boolean.
- `tools/dart/walker_arrival.dart` - the arrival rule as the block a walker carries.
  Not distributed: the walker differs per repo, so the block is pasted in by content
  and the test above is what enforces it.
- `tools/sync_gates.py` - `check` and `sync`, plus the `NOT_DISTRIBUTED` list: files an
  app keeps for itself, printed with the reason so nobody spreads them. learnarabic's
  `test/walker_app_cases_test.dart` is the first entry, because its quiz counter is an
  observable no other app has.

- `tools/dart/arabic_bidi_pair_test.dart` - the Arabic bidi-pair gate: it reads an
  app's `lib/` and fails on a number-slash-number pair that carries whitespace and is
  not wrapped in FSI...PDI. A spaced slash is a neutral run, so inside an Arabic line
  the paragraph direction swaps the two numbers ("50 / 60" reads as 60 over 50). The
  fix is to isolate the pair (U+2066 ... U+2069, written as escapes because a literal
  code point trips `text_direction_code_point_in_literal`), never to swap the numbers,
  which would break the meaning for every LTR consumer. Unspaced pairs and dates stay
  one run and are left alone. Not in `FILES` yet: it is copied into an app by hand
  until every repo carries it, so the check leg does not go red for a missing file.
  It joins `FILES` on the next full fleet sync. Eleven exam apps carry it today
  (aclsprep, agniveerprep, aofprep, cleprep, cmaprep, collegeplacementprep, dgsprep,
  eaprep, ietheoryprep, korkortprep, letprep).

## Rules

- No app repo edits its own copy. A change lands here first, then in the repos through
  `sync_gates.py sync`.
- `check` compares bytes and prints both md5s. It exits 1 when they differ, so a CI leg can
  fail on divergence instead of on a rule that silently differs per repo.
- Adding a file to `FILES` makes every repo that runs the check leg print `MISSING` for it
  until that repo is synced. Land the canonical file and the syncs in the same window, or
  the leg goes red on a repo for a file it has never been given.

## Three rules this repository now carries

Each cost a capture run to learn, and all three were per-repo copies before they landed
here.

- **A step asserts the observable the user would notice.** Navigation is one such
  observable, not the default. learnarabic's quiz is not a route: tapping it swaps the
  lesson page's own body, so the stack never moves and a step written as "did a route
  appear" cannot see the screen. Name the observable before the tap - the stack top, a
  screen marker that was absent before, the frame being new - and log which one fired. A
  step that can show none of them is a gap or a throw, never a quiet nothing. Two
  captures were spent on the route predicate before anyone read the app code.

- **Arrival is the top of the stack changing.** The depth grew, or the page on top is a
  different page: a replace keeps the depth and swaps the screen. It is never "depth plus
  one", and where the navigator has no pages there is no fallback to `canPop` - the caller
  records a named gap saying arrival is unmeasured there. A canPop boolean is right at
  depth one and wrong at depth two, where it is true before and after a correct tap: that
  read a good tap as no navigation and cost learnarabic its quiz frame in run 48723059914.
- **The table writer asserts its own write.** A write run that records no rows for its
  kind is a failed write, not a result; and every frame the manifest declares is either a
  row in the table or a named gap. A manifest line starting with `-` is a named gap and is
  skipped by the second assertion - a guard that fails a capture which correctly recorded
  a gap is a gate that cannot pass.

## Fleet notes

- **A generator that shuffles by a hash of the row id is invertible.** yds and
  ykstytdeneme both shipped banks their own generator could not reproduce, because the
  option order was permuted by a deterministic function of the row id and the content
  modules were then edited by hand. The fix in both was the same: compute the inverse
  (the correct option first, the distractors in the order that rotates back to the
  shipped order), verify it forward and backward before writing anything, and require
  `git diff` on the built files to be empty. In yds that was 540 rows, 0 mismatches in
  both directions, and a rebuild that changed no byte.

## Use

    python3 tools/sync_gates.py check --repo ../yds
    python3 tools/sync_gates.py sync  --repo ../yds

The CI leg in an app repo clones this repository and runs `check` against the checkout:

    - uses: actions/checkout@v4
      with:
        repository: RoidNet-Ai/exam-gates
        path: .exam-gates
    - run: python3 .exam-gates/tools/sync_gates.py check --repo .
