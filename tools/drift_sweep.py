#!/usr/bin/env python3
"""One table: every repo that carries a gate pin, and how far behind canonical it is.

usage:
  drift_sweep.py [--canonical PATH] [--org ORG] [--repos a,b,c] [--token T] [--json]

Why this exists. The per-repo Gates drift job fails once per repo per day, and a
failing job in a repo nobody is working in is a wall, not a report: nine runs,
nine failures, four repos, four days, read by no one. This asks the same question
from one place and answers it as a list, so the shape of the problem - how many
repos, how far behind, which ones have nothing watching them at all - is visible
in one screen instead of arriving one red run at a time.

The last column says what reads the pin. A repo can hold a pin and all four canonical
files with no workflow consuming either, which is a copy nobody is watching: those are
named here as inert rather than left to look like the repos that are checked daily.

It is a report, not a gate. It exits 0 when it read every repo, and 2 when it
could not read one, because a silent repo must not look like a clean one.

Two columns, deliberately. BEHIND counts commits, which is what "is this repo
behind" means literally, and it is also the noisy answer: a commit that touches
only tools/sync_gates.py moves every pin one behind without changing a single
file an app carries. GATE FILES compares the distributed bytes, which is the
answer that matters. When the two disagree, the bytes are the truth and the
commit count is arithmetic.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

DEFAULT_ORG = 'RoidNet-Ai'
PIN = 'tool/exam-gates-pin.txt'
GATES_WORKFLOW = '.github/workflows/gates.yml'
DRIFT_WORKFLOW = '.github/workflows/gates-drift.yml'

# The distributed files, canonical path -> app path. Kept here rather than imported
# from sync_gates.py so the sweep can run against any checkout of canonical,
# including one where that module has moved.
FILES = [
    ('tools/release_gate.py', 'tools/release_gate.py'),
    ('tools/dart/text_direction.dart', 'lib/core/l10n/text_direction.dart'),
    ('tools/verify_shots.sh', 'tool/verify_shots.sh'),
    ('tools/dart/walker_stack_test.dart', 'test/walker_stack_test.dart'),
]


def gh(path, token=None, raw=False):
    """GET a GitHub URL. raw=True reads a file from a repo's default branch."""
    req = urllib.request.Request(path if path.startswith('http')
                                 else 'https://api.github.com' + path)
    req.add_header('Accept', 'application/vnd.github+json')
    req.add_header('User-Agent', 'drift-sweep')
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def raw_file(org, repo, branch, path, token=None, local_root=None):
    # A local checkout wins over the network, so a sync can be judged before it is
    # pushed: the same table, the same comparison, against the bytes about to land.
    if local_root:
        p = os.path.join(local_root, repo, path)
        if os.path.isfile(p):
            return open(p, 'rb').read()
    url = 'https://raw.githubusercontent.com/%s/%s/%s/%s' % (org, repo, branch, path)
    req = urllib.request.Request(url)
    req.add_header('User-Agent', 'drift-sweep')
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def git(canonical, *args):
    return subprocess.run(['git', '-C', canonical] + list(args),
                          capture_output=True, text=True)


def canonical_head(canonical):
    r = git(canonical, 'rev-parse', 'HEAD')
    if r.returncode != 0:
        sys.exit('not a git checkout: %s' % canonical)
    return r.stdout.strip()


def canonical_blob_md5(canonical, rev, path):
    r = git(canonical, 'show', '%s:%s' % (rev, path))
    if r.returncode != 0:
        return None
    return hashlib.md5(r.stdout.encode()).hexdigest()


def list_repos(org, token):
    repos, page = [], 1
    while True:
        body = gh('/orgs/%s/repos?per_page=100&type=public&page=%d' % (org, page), token)
        batch = json.loads(body)
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--canonical', default=os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), help='a checkout of the canonical repo')
    ap.add_argument('--org', default=DEFAULT_ORG)
    ap.add_argument('--repos', default='', help='extra repos, comma separated (private ones)')
    ap.add_argument('--token', default=os.environ.get('GITHUB_TOKEN')
                    or os.environ.get('GH_TOKEN'))
    ap.add_argument('--local-root', default='',
                    help='directory holding local checkouts as <root>/<repo>; '
                         'their files win over GitHub, for checking a sync before it is pushed')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    head = canonical_head(args.canonical)
    head_short = head[:12]
    want = {p: canonical_blob_md5(args.canonical, head, c) for c, p in FILES}

    try:
        repos = [(r['name'], r.get('default_branch') or 'main')
                 for r in list_repos(args.org, args.token)]
    except urllib.error.HTTPError as e:
        sys.exit('could not list %s repos: HTTP %s' % (args.org, e.code))
    for name in [r.strip() for r in args.repos.split(',') if r.strip()]:
        if name not in [n for n, _ in repos]:
            repos.append((name, 'main'))

    rows, unreadable = [], []
    for name, branch in sorted(repos):
        try:
            pin_raw = raw_file(args.org, name, branch, PIN, args.token, args.local_root)
        except urllib.error.HTTPError as e:
            unreadable.append((name, 'HTTP %s' % e.code))
            continue
        if pin_raw is None:
            continue  # no pin: the gate question does not apply
        pin = ''
        for line in pin_raw.decode('utf-8', 'replace').splitlines():
            if line.startswith('commit: '):
                pin = line[len('commit: '):].strip()
                break
        if not pin:
            unreadable.append((name, 'pin file has no commit line'))
            continue

        if git(args.canonical, 'cat-file', '-e', pin + '^{commit}').returncode != 0:
            behind = 'unknown'
        elif git(args.canonical, 'merge-base', '--is-ancestor', pin, head).returncode != 0:
            behind = 'diverged'
        else:
            behind = git(args.canonical, 'rev-list', '--count', pin + '..' + head
                         ).stdout.strip()

        differing = []
        for canon_path, app_path in FILES:
            try:
                blob = raw_file(args.org, name, branch, app_path, args.token, args.local_root)
            except urllib.error.HTTPError as e:
                unreadable.append((name, '%s: HTTP %s' % (app_path, e.code)))
                blob = None
            if blob is None:
                differing.append(app_path + ' (missing)')
            elif want[app_path] and hashlib.md5(blob).hexdigest() != want[app_path]:
                differing.append(app_path)

        # What consumes the pin, if anything. A repo can carry a pin and all four
        # canonical files with no workflow reading either, which is a copy nobody is
        # watching: the files go stale in silence and nothing ever says so.
        has_gates = raw_file(args.org, name, branch, GATES_WORKFLOW, args.token,
                             args.local_root) is not None
        has_drift = raw_file(args.org, name, branch, DRIFT_WORKFLOW, args.token,
                             args.local_root) is not None
        if has_gates and has_drift:
            consumer = 'gates+drift'
        elif has_gates:
            consumer = 'gates only'
        else:
            consumer = 'none (pin inert)'
        rows.append({'repo': name, 'pinned': pin[:12], 'behind': behind,
                     'gate_files': 'same' if not differing else '%d differ' % len(differing),
                     'differing': differing, 'consumer': consumer})

    def rank(r):
        content = 0 if r['gate_files'] == 'same' else 1
        n = int(r['behind']) if str(r['behind']).isdigit() else 999
        return (-content, -n, r['repo'])

    rows.sort(key=rank)
    moved = sum(1 for r in rows if r['gate_files'] != 'same')
    silent = sum(1 for r in rows if r['consumer'] == 'none (pin inert)')
    commit_only = sum(1 for r in rows if r['gate_files'] == 'same'
                      and str(r['behind']) != '0')

    if args.json:
        print(json.dumps({'canonical': head, 'rows': rows,
                          'unreadable': unreadable}, indent=2))
    else:
        print('canonical %s   %d repos pinned   %d differ in content   %d behind in commits only   %d with a pin nothing consumes'
              % (head_short, len(rows), moved, commit_only, silent))
        print()
        print('%-28s %-13s %-9s %-11s %s' % ('REPO', 'PINNED', 'COMMITS', 'GATE FILES', 'CONSUMER'))
        for r in rows:
            print('%-28s %-13s %-9s %-11s %s' % (r['repo'], r['pinned'], r['behind'],
                                                 r['gate_files'], r['consumer']))
        for name, why in unreadable:
            print('UNREADABLE %s: %s' % (name, why))
        if moved:
            worst = [r for r in rows if r['gate_files'] != 'same'][0]
            print()
            print('%d repo(s) carry gate files that are not canonical; worst is %s (%s).'
                  % (moved, worst['repo'], worst['gate_files']))

    return 2 if unreadable else 0


if __name__ == '__main__':
    sys.exit(main())
