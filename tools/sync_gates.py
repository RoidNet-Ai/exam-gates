#!/usr/bin/env python3
"""Check or write the canonical gate files into an app repo.

usage:
  sync_gates.py check --repo PATH [--canonical PATH]
  sync_gates.py sync  --repo PATH [--canonical PATH]

check prints the canonical md5 and the repo's md5 for every file this repository owns,
and exits 1 when any of them differ. sync writes the canonical bytes into the repo and
says what it replaced.

The canonical bytes are the copies in this repository. No app repo edits its own copy:
a shared rule with no shared source is one rule per repo that happens to agree today.
"""
import argparse
import hashlib
import os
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
]


# Files an app repo keeps for itself. Listed here so the next person does not try to
# spread them: sync never writes them and check never fails on them. Each entry says
# why the file is local, because an unexplained exception is how a fleet rule quietly
# becomes ten rules again.
NOT_DISTRIBUTED = [
    ('test/walker_app_cases_test.dart',
     'cases for observables that exist only in that app: learnarabic asserts its quiz '
     'counter, which no other repo has, and a byte sync of the fleet test would '
     'otherwise delete them'),
]


def md5(path):
    with open(path, 'rb') as fh:
        return hashlib.md5(fh.read()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode', choices=['check', 'sync'])
    ap.add_argument('--repo', required=True, help='path to the app repo')
    ap.add_argument('--canonical', default=ROOT, help='path to the canonical copies')
    a = ap.parse_args(argv)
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
    return 0


if __name__ == '__main__':
    sys.exit(main())
