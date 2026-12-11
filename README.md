# exam-gates

Canonical copies of the gate files the exam-prep fleet runs, and the script that checks
or writes them into an app repo.

## Why

`tools/release_gate.py` exists in every exam-prep repo. Until this repository existed it
existed only as ten per-repo copies, three at one md5 and seven at another: a shared rule
with no shared source is one rule per repo that happens to agree today. This is the source.

## Files

- `tools/release_gate.py` - the canonical release gate, including G10's behaviour rig.
- `tools/sync_gates.py` - `check` and `sync`.

## Rules

- No app repo edits its own copy. A change lands here first, then in the repos through
  `sync_gates.py sync`.
- `check` compares bytes and prints both md5s. It exits 1 when they differ, so a CI leg can
  fail on divergence instead of on a rule that silently differs per repo.

## Use

    python3 tools/sync_gates.py check --repo ../yds
    python3 tools/sync_gates.py sync  --repo ../yds

The CI leg in an app repo clones this repository and runs `check` against the checkout:

    - uses: actions/checkout@v4
      with:
        repository: RoidNet-Ai/exam-gates
        path: .exam-gates
    - run: python3 .exam-gates/tools/sync_gates.py check --repo .
