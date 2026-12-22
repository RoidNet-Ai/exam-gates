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

## Rules for anyone writing items

Learned the hard way in bloodbornebasics while replacing twelve filler items.
Each of these is enforced by a test in the app that carries the bank, and each is
written here because a rule that lives only in a test is a rule the next writer
finds after the failure, not before.

- **The answer key is zero-based.** `quizCorrect[i]` is the key for `q$i`, so the
  first item is `q0` and the last is `q39`; `quiz_tab.dart` builds the keys as
  `q${i}` with `i` from 0. An item written against one-based keys sits one slot
  off, and every option looks plausible, so only the balance test catches it. A
  test that counts questions does not.
- **No more than 45% of items may have the correct answer as the unique longest
  option.** `test/repair_test.dart` measures this. The reason is the anti-pattern
  it blocks: when the right answer is always the longest, the length gives the
  answer away and the item stops measuring the subject. Write distractors that are
  at least as long as the answer, or keep the answer short.
- **A citation names the paragraph that says the thing.** A compliance item that
  cites the wrong subparagraph teaches the learner to trust a reference that does
  not hold, which is worse than no citation. Check the subparagraph against the
  published text, not against memory: in 1910.1030 the declination statement is
  `(f)(2)(iv)`, while `(f)(2)(ii)` is about prescreening, and the sharps container
  properties are `(d)(4)(iii)(A)(1)`, not `(d)(2)(viii)(A)`.
- **Long content must not push the only way forward off the screen.** An
  explanation is legitimate at any length, so the screen has to survive it: the
  quiz scrolls the Next button into view when an answer is picked, and
  `test/quiz_scroll_test.dart` holds that on a 360x560 screen. Trimming the text is
  a consistency choice, never the fix for a layout that cannot scroll.
- **The 45% rule is per locale, not per item.** Length is a property of a
  translation, so the English answer can be short enough while the Arabic answer
  is the unique longest. Measure each locale before running the suite, not after:
  hazmatbasics passed English and failed Arabic on the same twelve items.
- **Never decide which table you are in by reading the text.** The filler items'
  options were bare numbers, which belong to no language, so a rule of "does this
  line contain Arabic" answered a question about content when the real question
  was position. Decide by the table's line range. This is the same failure as two
  tables sharing an indent and being edited as one: the shape tells you nothing
  about which of two lookalikes you are holding.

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
