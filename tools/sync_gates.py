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
FILES = ['tools/release_gate.py']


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
    for rel in FILES:
        c = os.path.join(a.canonical, rel)
        r = os.path.join(a.repo, rel)
        if not os.path.exists(c):
            print('MISSING canonical %s' % rel)
            bad += 1
            continue
        if not os.path.exists(r):
            print('MISSING in repo %s' % rel)
            bad += 1
            continue
        cm, rm = md5(c), md5(r)
        if a.mode == 'check':
            print('%-26s canonical %s  repo %s  %s'
                  % (rel, cm, rm, 'same' if cm == rm else 'DIVERGED'))
            if cm != rm:
                bad += 1
        elif cm != rm:
            with open(c, 'rb') as src, open(r, 'wb') as dst:
                dst.write(src.read())
            print('%-26s wrote canonical %s over repo %s' % (rel, cm, rm))
        else:
            print('%-26s already canonical %s' % (rel, cm))
    if a.mode == 'check' and bad:
        print('FAIL: %d file(s) diverge from the canonical copy in %s' % (bad, a.canonical))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
