#!/usr/bin/env python3
"""Check, write or drift-report the canonical gate files for an app repo.

usage:
  sync_gates.py check --repo PATH [--canonical PATH]
  sync_gates.py sync  --repo PATH [--canonical PATH]
  sync_gates.py drift --repo PATH [--canonical PATH]

check prints the canonical md5 and the repo's md5 for every file this repository owns,
and exits 1 when any of them differ. sync writes the canonical bytes into the repo and
advances the pin. drift reports whether the repo's gate files are still the canonical
bytes, and exits 1 when they are not - commit distance is printed as information, but it
is not the verdict, because a commit that touches only this tool moves every pin without
changing a single file an app carries.

The canonical bytes are the copies in this repository. No app repo edits its own copy:
a shared rule with no shared source is one rule per repo that happens to agree today.

The pin is the reason this tool has three modes rather than two. A Gates leg that
compares against canonical's main turns every app's CI red the moment a template commit
lands, and the failure is about the template, not about the app. So sync records the
canonical commit it wrote (tool/exam-gates-pin.txt), the Gates leg checks out that
commit and compares against it, and drift - a separate scheduled job - is what notices
the repo is behind. App CI answers "is this app consistent with the shape it was built
on"; the drift job answers "is this repo behind". Neither pretends to be the other.
"""
import argparse
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# canonical path -> path in an app repo. A Dart helper lives at a different
# path in the canonical repo than in an app, so the map is explicit.
FILES = [
    ('tools/release_gate.py', 'tools/release_gate.py'),
    ('tools/dart/text_direction.dart', 'lib/core/l10n/text_direction.dart'),
    # The shot verifier and the arrival test are whole files that are identical in
    # every repo, so they belong here too. Both were per-repo copies until now, which
    # is how the writer guard and the arrival predicate drifted: learnarabic's copy
    # gained two writer assertions and a gap skip the other nine do not have.
    ('tools/verify_shots.sh', 'tool/verify_shots.sh'),
    ('tools/dart/walker_stack_test.dart', 'test/walker_stack_test.dart'),
    # The Arabic explanation gate. These apps render
    # `map[question.id] ?? question.explanation`, so a question with no entry in
    # assets/questions/i18n/ar.json shows the English explanation inside an Arabic
    # screen and says nothing about it. 131 questions were in that state in one app
    # and 60 in another before anyone noticed, because nothing failed.
    ('tools/dart/arabic_explanations_test.dart', 'test/arabic_explanations_test.dart'),
    # Not in FILES yet, on purpose. tools/dart/arabic_bidi_pair_test.dart is the
    # canonical copy, but registering it here prints MISSING for every repo that
    # has not been given it, so it joins FILES only in the window where every repo
    # is synced. Until then it is copied into an app by hand.
]

PIN = 'tool/exam-gates-pin.txt'
PIN_HEADER = ('# The exam-gates commit these gate files were synced from.\n'
              '# Written by tools/sync_gates.py sync; a Gates leg checks out this commit\n'
              '# and compares against it, so a template commit cannot turn an app red.')


# Files an app repo keeps for itself. Listed here so the next person does not try to
# spread them: sync never writes them and check never fails on them. Each entry says
# why the file is local, because an unexplained exception is how a fleet rule quietly
# becomes ten rules again.
NOT_DISTRIBUTED = [
    ('test/strings_test.dart',
     'asserts against the app own string table, so two apps cannot share the bytes: '
     'ptcb and the AMT pair carry three different copies (b0cf6ab, 2c9ec74, 4153f66) '
     'and each is correct for its own table. Written down because the fleet has 32 '
     'copies of this file and the temptation is to make them identical'),
    ('test/locale_switch_test.dart',
     'same reason: it asserts the locale list and the per-locale table of one app, '
     'and the four bank apps carry four different copies (b2a8b43, 90e420b, 8099fcb, '
     '08a1b24). Divergence here is the design, not drift'),
    ('test/copy_consistency_test.dart',
     'shared in shape but now divergent: three bank apps carry a5a504f and '
     'securityplusprep carries c2af905. Local until someone decides which copy is '
     'right, because reconciling by hand is how a rule becomes ten rules'),
    ('test/answer_length_test.dart',
     'shared in shape, present in three of the four bank apps at 1e13a6b and absent '
     'from securityplusprep. Local until the missing app decides whether the '
     'assertion applies to it'),
    ('test/walker_app_cases_test.dart',
     'cases for observables that exist only in that app: learnarabic asserts its quiz '
     'counter, which no other repo has. The shared walker_stack_test.dart carries only '
     'the shapes the fleet has in common, and an app case in it would be a case nine '
     'repos cannot run'),
]


def md5(path):
    with open(path, 'rb') as fh:
        return hashlib.md5(fh.read()).hexdigest()


def canonical_head(path):
    try:
        out = subprocess.run(['git', '-C', path, 'rev-parse', 'HEAD'],
                             capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def read_pin(repo):
    """The pinned canonical commit, or None when there is not a usable one.

    Missing and malformed are different from each other and from "in step": a pin file
    that cannot be read must never read as a repo that matches canonical, so both
    callers treat None as a hard stop rather than a default.
    """
    path = os.path.join(repo, PIN)
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if line.startswith('commit:'):
                sha = line.split(':', 1)[1].strip()
                if len(sha) >= 7 and all(c in '0123456789abcdef' for c in sha):
                    return sha
                return None
    return None


def pin_exists_in(canonical, sha):
    try:
        out = subprocess.run(['git', '-C', canonical, 'cat-file', '-e', sha + '^{commit}'],
                             capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return False
    return out.returncode == 0


def write_pin(repo, sha):
    path = os.path.join(repo, PIN)
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, 'w') as fh:
        fh.write(PIN_HEADER + '\ncommit: ' + sha + '\n')


def ahead_count(canonical, pin, head):
    try:
        out = subprocess.run(['git', '-C', canonical, 'rev-list', '--count',
                              '%s..%s' % (pin, head)], capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode', choices=['check', 'sync', 'drift', 'resolve'])
    ap.add_argument('--repo', help='path to the app repo (not needed for resolve)')
    ap.add_argument('--path', help='for resolve: the file you mean, by canonical path or '
                                  'by name')
    ap.add_argument('--canonical', default=ROOT, help='path to the canonical copies')
    ap.add_argument('--only', help='restrict check/sync/drift to one file, by canonical '
                                  'path, repo path or basename. This is how a repo that '
                                  'does not consume the whole gate set gets one gate: a '
                                  'narrow sync, not an adoption of release_gate.py and '
                                  'the CI leg that goes with it')
    ap.add_argument('--require-pin', action='store_true',
                    help='fail when the repo has no readable pin (the Gates leg uses this)')
    a = ap.parse_args(argv)

    # --only narrows the file list for this run. It is deliberately a reassignment of
    # the module-level FILES rather than a parameter threaded through every mode: the
    # three modes already read FILES, and a second path would let one of them answer
    # about a file the other wrote.
    if getattr(a, 'only', None):
        want = a.only.strip().lstrip('./')
        keep = [(c, r) for c, r in FILES
                if want in (c, r) or os.path.basename(c) == os.path.basename(want)]
        if not keep:
            print('--only matched no distributed file: %s. Distributed files are: %s'
                  % (a.only, ', '.join(sorted(c for c, _ in FILES))), file=sys.stderr)
            return 2
        globals()['FILES'] = keep

    if a.mode == 'resolve':
        # The question this answers, before a write rather than after a revert: which
        # path in the app repo does this canonical file actually live at? Three times
        # in one night a file was written where it looked right and the tool read
        # somewhere else, because a name exists twice: tool/release_gate.py is a shim
        # and tools/release_gate.py is the gate.
        if not a.path:
            print('resolve needs --path', file=sys.stderr)
            return 2
        want = a.path.strip().lstrip('./')
        mapped = dict(FILES)
        target = mapped.get(want)
        if target is None:
            by_name = {c: r for c, r in FILES if os.path.basename(c) == os.path.basename(want)}
            if len(by_name) == 1:
                (canon, repo_rel), = by_name.items()
                print('canonical %s -> repo %s' % (canon, repo_rel))
                target, want = repo_rel, canon
            elif len(by_name) > 1:
                print('ambiguous: %s matches %s; give the canonical path'
                      % (a.path, ', '.join(sorted(by_name))), file=sys.stderr)
                return 2
            else:
                local = {n for n, _ in NOT_DISTRIBUTED}
                if want in local:
                    print('not distributed: %s is local to the app repo by design' % want)
                    return 1
                print('not in the kit map: %s. Distributed files are: %s'
                      % (a.path, ', '.join(sorted(mapped))), file=sys.stderr)
                return 2
        if a.repo:
            # A same-named file at another path in the repo is the trap. Name it.
            for dirpath, _dirnames, filenames in os.walk(a.repo):
                if '/.git' in dirpath or dirpath.endswith('/.git'):
                    continue
                for name in filenames:
                    if name != os.path.basename(target):
                        continue
                    found = os.path.relpath(os.path.join(dirpath, name), a.repo)
                    if found != target and found.split(os.sep)[0] in ('tool', 'tools', 'lib', 'test'):
                        print('careful: %s also exists in this repo and is NOT the copy the '
                              'gate reads; write %s' % (found, target), file=sys.stderr)
        print(target)
        return 0

    if not a.repo:
        print('--repo is required for %s' % a.mode, file=sys.stderr)
        return 2

    pin = read_pin(a.repo)
    head = canonical_head(a.canonical)

    if a.mode == 'drift':
        # Exit codes mean one thing each, so a caller can tell a repo that is behind
        # from a question that could not be answered: 0 in step, 1 behind,
        # 2 could not determine. A pin that cannot be read is never "in step".
        if not pin:
            print('could not determine: no readable pin at %s; this repo has never been '
                  'synced, or its pin is malformed' % PIN)
            return 2
        if not head:
            print('could not determine: cannot read the canonical commit at %s' % a.canonical)
            return 2
        if not pin_exists_in(a.canonical, pin):
            print('could not determine: the pinned commit %s is not in canonical here; '
                  'a shallow or partial checkout cannot answer this' % pin[:12])
            return 2
        # The verdict is the bytes, not the distance. Counting commits manufactured
        # failures: b42f817 to 2a978a1 touched only this file, which no app repo
        # carries, and every pinned repo was reported BEHIND for a day with identical
        # gate files. A pin says "these files are these bytes"; ask that question.
        differ = []
        for rel, repo_rel in FILES:
            c = os.path.join(a.canonical, rel)
            r = os.path.join(a.repo, repo_rel)
            if not os.path.exists(c):
                differ.append(rel + ' (missing in canonical)')
            elif not os.path.exists(r):
                differ.append(repo_rel + ' (missing in repo)')
            elif md5(c) != md5(r):
                differ.append(repo_rel)
        # Commit distance stays in the output as information: it says how far canonical
        # has moved, which is worth seeing, but it is not the verdict.
        apart = None if pin == head else ahead_count(a.canonical, pin, head)
        apart_text = ('' if pin == head
                      else '; pinned %s, %s commit(s) apart'
                      % (pin[:12], apart if apart is not None else 'unknown'))
        if differ:
            print('BEHIND: %d file(s) differ from canonical %s%s. Sync to advance the pin.'
                  % (len(differ), head[:12], apart_text))
            for rel in differ:
                print('  differs: %s' % rel)
            return 1
        print('in step: the distributed files match canonical %s%s%s'
              % (head[:12], apart_text,
                 '' if pin == head else ', and no file differs'))
        return 0

    print('pin: %s' % (pin[:12] if pin else 'none yet'))
    if a.require_pin and not pin:
        print('FAIL: no readable pin at %s, so this repo cannot be compared against the '
              'shape it was built on. Run sync to write one.' % PIN)
        return 1
    if pin and head and pin != head:
        # Not a failure: the Gates leg checks out the pinned commit, so a checkout of
        # main here is a local or manual run. Say it, because comparing against the
        # wrong bytes is how a drift gets reported as a divergence.
        print('note: this canonical checkout is at %s, not the pinned %s; the Gates leg '
              'checks out the pin, so a difference here is a local run' % (head[:12], pin[:12]))
    bad = 0
    for rel, repo_rel in FILES:
        c = os.path.join(a.canonical, rel)
        r = os.path.join(a.repo, repo_rel)
        if not os.path.exists(c):
            print('MISSING canonical %s' % rel)
            bad += 1
            continue
        if not os.path.exists(r):
            # sync installs a file the repo has never had; check reports it. Without
            # this branch sync printed MISSING, copied nothing and exited 0, so the
            # install path reported success while the repo stayed diverged.
            if a.mode == 'sync':
                d = os.path.dirname(r)
                if d and not os.path.isdir(d):
                    os.makedirs(d)
                with open(c, 'rb') as src, open(r, 'wb') as dst:
                    dst.write(src.read())
                print('%-26s wrote canonical %s to %s (repo had no copy)'
                      % (rel, md5(c), repo_rel))
                continue
            # Name both paths. check used to print only the canonical source path,
            # so it said tools/dart/walker_stack_test.dart MISSING while the file it
            # wanted was test/walker_stack_test.dart, and the reader went looking in a
            # directory that never holds it.
            print('%-26s MISSING in repo %s (canonical source %s)'
                  % (rel, repo_rel, rel))
            bad += 1
            continue
        cm, rm = md5(c), md5(r)
        if a.mode == 'check':
            print('%-26s %s  canonical %s  repo %s  %s'
                  % (rel, repo_rel, cm, rm, 'same' if cm == rm else 'DIVERGED'))
            if cm != rm:
                bad += 1
        elif cm != rm:
            with open(c, 'rb') as src, open(r, 'wb') as dst:
                dst.write(src.read())
            print('%-26s wrote canonical %s over repo %s in %s'
                  % (rel, cm, rm, repo_rel))
        else:
            print('%-26s already canonical %s' % (rel, cm))
    for rel, why in NOT_DISTRIBUTED:
        print('%-34s local, not distributed: %s' % (rel, why))
    if bad:
        print('FAIL: %d file(s) could not be brought to the canonical copy in %s'
              % (bad, a.canonical))
        return 1
    if a.mode == 'sync':
        if not head:
            print('no pin written: %s is not a git checkout, so there is no commit to pin'
                  % a.canonical)
            return 0
        write_pin(a.repo, head)
        print('pinned %s in %s' % (head[:12], PIN))
    return 0


if __name__ == '__main__':
    sys.exit(main())
