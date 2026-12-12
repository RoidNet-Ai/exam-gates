#!/usr/bin/env python3
"""Release gate: one command, one pass/fail line per rule, for any app checkout.

Usage:  python3 release_gate.py --app-dir /path/to/checkout [--skip-tests] [--json]

Exit code 0 only when every rule passes. Wire it into a release workflow before
the build step so a failing rule blocks the upload.
"""
import argparse, hashlib, json, os, re, subprocess, sys

TURKISH_CHARS = set('ıİşŞğĞçÇöÖüÜâ')
ARABIC_RE = re.compile(r'[\u0600-\u06FF]')


def read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def walk(root, exts=('.dart',)):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('.git', 'build', '.dart_tool')]
        for f in files:
            if f.endswith(exts):
                yield os.path.join(base, f)


def lib_files(app):
    return list(walk(os.path.join(app, 'lib')))


def table_block(text, code):
    m = re.search(r"'%s'\s*:\s*\{" % code, text)
    if not m:
        m = re.search(r"(?:_%s|%s)\s*=\s*(?:const\s*)?(?:<[^>]*>)?\{" % (code, code), text)
    if not m:
        return ''
    i, depth = m.end(), 1
    while i < len(text) and depth:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
        i += 1
    return text[m.end():i]


def check_screen(app):
    """G1 free count in words, G2 rewarded entry, G3 lock row.

    Shape-agnostic: question-bank apps and lesson apps lay these out in
    different files, so the rules look at what the screens call rather than at
    one file name.
    """
    files = lib_files(app)
    texts = {p: read(p) for p in files}
    free_key = None
    for p, t in texts.items():
        m = re.search(r"tr\('([a-zA-Z]*(?:free|Free)[a-zA-Z]*)'", t)
        if m:
            free_key = (p, m.group(1))
            break
    if not free_key:
        for p, t in texts.items():
            if re.search(r"freeCountFor|kFreeQuestionsPerBank|freeLessons", t) and 'Text(' in t:
                free_key = (p, 'computed free count')
                break
    sites = sorted({os.path.relpath(p, app) for p, t in texts.items()
                    if 'showRewarded' in t and 'fullscreen_ads' not in os.path.basename(p)})
    lock = sorted({os.path.relpath(p, app) for p, t in texts.items()
                   if ('lock_outline' in t or 'lock_rounded' in t)
                   and 'fullscreen_ads' not in os.path.basename(p)})
    return [
        ('G1', bool(free_key),
         ('free count in words: %s (%s)' % (free_key[1], os.path.relpath(free_key[0], app)))
         if free_key else 'no free count rendered in words'),
        ('G2', len(sites) >= 2,
         ('rewarded entry on %d screens: %s' % (len(sites), ', '.join(sites[:3])))
         if sites else 'no rewarded call site'),
        ('G3', bool(lock),
         ('lock row in %s' % ', '.join(lock[:2])) if lock else 'no lock row'),
    ]


def check_banner(app):
    files = [p for p in lib_files(app) if 'banner' in os.path.basename(p) or 'ad_bar' in os.path.basename(p)]
    if not files:
        return [('G4', False, 'no banner widget found')]
    bad = []
    for p in files:
        t = read(p)
        if 'reservedHeight' in t:
            bad.append('%s reserves height' % os.path.relpath(p, app))
        if re.search(r'height:\s*loaded\s*\?\s*[^:]+:\s*reserved', t):
            bad.append('%s falls back to a reserved height' % os.path.relpath(p, app))
    if bad:
        return [('G4', False, '; '.join(bad))]
    # Honest scope: catches a reserved-height constant and a fallback to one.
    # A widget that reserves space another way would pass this rule.
    return [('G4', True, 'no reserved-height constant or fallback (%s); pattern check only, fixed height or padding elsewhere is not caught' % ', '.join(os.path.relpath(p, app) for p in files))]


# Language self-names, which are content in any table: a language picker has to
# say "Urdu" in Urdu, and that is not a cross-locale leak.
LANG_NAMES = {'العربية', 'Türkçe', 'English', 'Türkçe (Türkiye)', 'اردو', 'اردو (Urdu)',
              'Босански', 'Español', 'Deutsch', 'Français', 'Bahasa Indonesia'}


def find_locale_tables(files):
    """Any file holding an Arabic table plus at least one other language.
    Apps ship different pairs (tr+ar, en+ar), so the pair is not fixed."""
    out = {}
    for p in files:
        t = read(p)
        codes = set(re.findall(r"'([a-z]{2})'\s*:", t))
        if 'ar' in codes and (codes & {'tr', 'en'}) and t.count("'") > 60:
            out[p] = (t, codes)
    if not out:
        return out
    best = sorted(out, key=lambda p: (0 if ('l10n' in p or 'strings' in os.path.basename(p)) else 1, len(p)))[0]
    return {best: out[best]}


def not_applicable(app):
    """Rules that genuinely do not apply to this app, each with the reason it does
    not: .release_gate.json {"not_applicable": [{"rule": "G9", "why": "..."}]}.
    The rule still runs and still prints, as SKIP with the reason, so a rule that
    is switched off is never invisible."""
    import json as _json
    path = os.path.join(app, '.release_gate.json')
    if not os.path.exists(path):
        return {}
    try:
        data = _json.loads(read(path))
    except ValueError:
        return {}
    return {e['rule']: e.get('why', '') for e in data.get('not_applicable', []) if e.get('rule')}


def allowlist(app):
    """Documented exceptions: .release_gate.json {"allow": [{"file": "...",
    "why": "..."}]}. A file listed there is skipped by the literal scan and the
    reason is printed, so an exception can never be silent."""
    import json as _json
    path = os.path.join(app, '.release_gate.json')
    if not os.path.exists(path):
        return {}
    try:
        data = _json.loads(read(path))
    except ValueError:
        return {}
    return {e['file']: e.get('why', '') for e in data.get('allow', []) if e.get('file')}


def check_locales(app, files):
    tables = find_locale_tables(files)
    if not tables:
        return [('G5', None, 'no second-language string table: this app ships Turkish only, so the rule does not apply')]
    path, (text, codes) = next(iter(tables.items()))
    others = sorted(codes - {'ar'})
    ar = table_block(text, 'ar')
    problems = []
    turk = [w for w in re.findall(r"'([^']{2,60})'", ar)
            if any(c in TURKISH_CHARS for c in w) and w not in LANG_NAMES]
    if turk:
        problems.append('Turkish in the ar table: %s' % ', '.join(sorted(set(turk))[:4]))
    for code in others:
        blk = table_block(text, code)
        bad = [w for w in re.findall(r"'([^']{2,60})'", blk)
               if ARABIC_RE.search(w) and w not in LANG_NAMES]
        if bad:
            problems.append('Arabic in the %s table: %s' % (code, ', '.join(sorted(set(bad))[:3])))
    allowed = allowlist(app)
    leaks = []
    for p in files:
        rel = os.path.relpath(p, app)
        if rel in allowed:
            continue
        if p == path:
            continue
        # Only UI chrome is judged: screens and widgets. Course content, word
        # lists and the app title are content, not labels.
        if not rel.startswith(os.path.join('lib', 'features')):
            continue
        base = os.path.basename(p)
        if base in ('app_config.dart', 'main.dart'):
            continue
        t = read(p)
        for m in re.finditer(r"'([^'\n]{3,80})'", t):
            lit = m.group(1)
            if lit in LANG_NAMES:
                continue
            if ARABIC_RE.search(lit):
                leaks.append('%s: Arabic literal' % rel)
                break
            if any(c in TURKISH_CHARS for c in lit) and 'context.tr' not in t[max(0, m.start() - 30):m.start()]:
                leaks.append('%s: Turkish literal "%s"' % (rel, lit))
                break
    if leaks:
        problems.append('; '.join(leaks[:4]))
    note = 'no cross-locale literal (%s)' % path.split('/lib/')[-1]
    if allowed:
        note += '; %d documented exception(s)' % len(allowed)
    return [('G5', not problems, '; '.join(problems) if problems else note)]


REVIEWER = ('متحدث أصلي', 'ناطق بالعربية', 'متحدث', 'native speaker', 'native-speaker')
REVIEW_VERB = ('راجع', 'review')


def check_no_native_note(app, files):
    """The "not reviewed by a native speaker" claim is gone from the product.

    It shipped in three apps in three different sentences, so the rule reads the
    sentence rather than one exact phrase: a string literal that names a native
    speaker AND carries a review verb is refused, in either language, whatever
    the wording around it. A lesson that merely mentions native speakers, or an
    Arabic speaker in course content, carries no review verb and is left alone.
    """
    hits = []
    for p in files:
        text = read(p)
        for m in re.finditer(r"'([^'\n]{5,600})'", text):
            lit = m.group(1)
            low = lit.lower()
            if any(w.lower() in low for w in REVIEWER) and any(v in low for v in REVIEW_VERB):
                hits.append('%s: "%s"' % (os.path.relpath(p, app), lit[:70]))
                break
    return [('G11', not hits,
             'native-speaker review claim in: ' + '; '.join(hits[:3]) if hits
             else 'no native-speaker review claim in any file under lib')]


TABLE_RE = re.compile(r"Map<\s*String\s*,\s*(?:Map<\s*String\s*,\s*String\s*>|String)\s*>")


def string_tables(files):
    """String tables found by what they are, not by what the file is called.

    A table moved to lib/core/l10n.dart used to disappear from this check, and a
    missing key then passed untouched.
    """
    out = {}
    for p in files:
        text = read(p)
        # A typed map, or an untyped one: `const extraEn = {` with string keys is
        # a table too, and that is where one app keeps half of its strings.
        pairs = len(re.findall(r"^\s*'[A-Za-z0-9_]+'\s*:\s*'", text, re.M))
        if TABLE_RE.search(text) or pairs >= 3:
            out[p] = text
    return out


def check_key_parity(app, files):
    """Every string key the code asks for must exist in a table.

    t('close') with no 'close' key renders the word close in every language, in
    a dialog nobody reads until a user opens it. When the code calls t() and no
    table can be found at all, that is a failure and not a skip: a skip meaning
    "I could not find it" is how a missing key survives.
    """
    tables = string_tables(files)
    called = {}
    for p in files:
        text = read(p)
        for m in re.finditer(r"\b(?:t|tr|S\.t)\(\s*'([A-Za-z0-9_]+)'", text):
            called.setdefault(m.group(1), os.path.relpath(p, app))
    if not tables:
        if called:
            return [('G12', False, 'the code asks for %d string keys but no string table was found '
                     'under lib, so none of them can be checked' % len(called))]
        return [('G12', True, 'this app builds its text without a keyed string table and calls no '
                 't() key lookup, so there is no key to check')]
    defined = set()
    for text in tables.values():
        for m in re.finditer(r"'([A-Za-z0-9_]+)'\s*:", text):
            defined.add(m.group(1))
    missing = sorted(k for k in called if k not in defined)
    if missing:
        return [('G12', False, 'keys asked for but defined in no table: %s'
                 % ', '.join('%s (%s)' % (k, called[k]) for k in missing[:6]))]
    return [('G12', True, 'every one of the %d keys the code asks for exists in the %d table files '
             'found' % (len(called), len(tables)))]


def check_topic_labels(app, files):
    """G8: every topic name rendered on screen needs an Arabic label.

    Topic names are labels, so they must not stay Turkish in Arabic mode. The
    question stems, options and explanations are exam content and may stay
    Turkish. This lists what is missing instead of passing it silently.
    """
    data = [p for p in files if p.endswith('topics.dart')]
    if not data:
        return [('G8', None, 'no topics.dart, app has no topic tracker')]
    t = read(data[0])
    names = set(re.findall(r"TopicRule\('([^']+)'", t))
    gen = re.search(r"const _general = '([^']+)'", t)
    if gen:
        names.add(gen.group(1))
    mapm = re.search(r"topicNamesAr\s*=\s*\{(.*?)\n\};", t, re.S)
    have = set(re.findall(r"'([^']+)'\s*:", mapm.group(1))) if mapm else set()
    missing = sorted(names - have)
    if missing:
        return [('G8', False, '%d topic names have no Arabic label: %s'
                 % (len(missing), ', '.join(missing[:6])))]
    return [('G8', True, 'all %d topic names have an Arabic label' % len(names))]


def check_ads(app, files):
    """G6 app-open preloads in the foreground, interstitial is capped, a
    rewarded unit exists. Apps keep this in fullscreen_ads.dart or
    ad_service.dart, so the file name is not fixed."""
    texts = {p: read(p) for p in files}
    ads = [p for p, t in texts.items()
           if 'AppOpenAd' in t or 'preloadAppOpen' in t or 'InterstitialAd' in t]
    if not ads:
        return [('G6', False, 'no ads file found')]
    a = texts[ads[0]]
    fg_callers = [os.path.relpath(p, app) for p, t in texts.items()
                  if p not in ads and ('preloadAppOpen(' in t or 'FullScreenAds.start(' in t)]
    if not fg_callers and re.search(r'initialize\(\)[\s\S]{0,600}?_load\w*\(', a):
        fg_callers = ['%s: load after initialize' % os.path.relpath(ads[0], app)]
    cap = ('_underCap' in a or ('minGap' in a and 'maxPerDay' in a) or 'perDay' in a
           or ('Interstitial' in a and ('_lastInterstitial' in a or 'Duration(' in a)))
    show = 'showRewarded' in a or 'RewardedAd' in a
    ok = bool(fg_callers) and cap and show
    return [('G6', ok, 'ads in %s; foreground preload=%s, capped interstitial=%s, rewarded=%s'
             % (os.path.relpath(ads[0], app), ', '.join(fg_callers[:2]) or 'none', cap, show))]


def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


GOLDEN_TESTS = ('screenshot_test.dart', 'shots_test.dart', 'review_shots_test.dart')


def check_build(app, skip):
    """G7 analyze and the assertion tests. Golden-screenshot tests only render
    store images and compare against files that are not in the repo, so they
    are excluded here and stay a separate, deliberate command."""
    if skip:
        return [('G7', None, 'skipped (--skip-tests)')]
    rc_a, out_a = run('flutter analyze', app)
    ok_a = rc_a == 0 and 'No issues found' in out_a
    test_dir = os.path.join(app, 'test')
    files = []
    if os.path.isdir(test_dir):
        for f in sorted(os.listdir(test_dir)):
            if f.endswith('_test.dart') and f not in GOLDEN_TESTS:
                files.append(os.path.join('test', f))
    cmd = ('flutter test ' + ' '.join(files)) if files else 'flutter test'
    rc_t, out_t = run(cmd, app)
    ok_t = rc_t == 0
    ok = ok_a and ok_t
    detail = 'analyze=%s test=%s (%d files)' % (
        'clean' if ok_a else 'FAILED', 'clean' if ok_t else 'FAILED', len(files))
    if not ok:
        tail = '\n'.join((out_a if not ok_a else out_t).strip().splitlines()[-12:])
        detail += '\n' + tail
    return [('G7', ok, detail)]



def check_g9_admob_id(app):
    """The AdMob app id must survive an empty secret, and a release build must refuse
    to be produced with an empty or Google-test id.

    Scope: this reads android/app/build.gradle.kts and checks the guard and the
    refusal are present, and when the environment it runs in carries the id it
    checks that value too. It cannot see a gradle -P property that is only on the
    build command line, and it does not run gradle; the refusal inside the gradle
    file is what actually stops a bad release build.
    """
    g = os.path.join(app, 'android', 'app', 'build.gradle.kts')
    if not os.path.exists(g):
        return [('G9', None, 'no android/app/build.gradle.kts')]
    src = open(g, encoding='utf-8').read()
    test_id = 'ca-app-pub-3940256099942544~3347511713'
    problems = []
    if 'takeIf { it.isNotEmpty() }' not in src:
        problems.append('no takeIf { it.isNotEmpty() } guard on the id resolution')
    if 'Release build refused' not in src or 'GradleException' not in src:
        problems.append('no release-time refusal for an empty or test id')
    env = re.search(r'(?:System\.getenv|findProperty)\("([A-Z0-9_]+)"\)', src)
    seen = None
    if env:
        val = os.environ.get(env.group(1))
        if val is not None:
            seen = val
            if val.strip() == '':
                problems.append('%s is set but empty in this build environment' % env.group(1))
            elif val == test_id:
                problems.append('%s is Google\'s test id in this build environment' % env.group(1))
    if problems:
        return [('G9', False, '; '.join(problems))]
    detail = 'guard and release refusal present'
    detail += ('; %s=%s checked' % (env.group(1), seen)) if seen else ('; %s not in this environment, shape only' % env.group(1) if env else '; no id variable found')
    return [('G9', True, detail)]


def app_package_id(app):
    """The applicationId this app declares, from whichever gradle file it uses."""
    for name in ('build.gradle.kts', 'build.gradle'):
        path = os.path.join(app, 'android', 'app', name)
        if not os.path.exists(path):
            continue
        m = re.search(r'applicationId\s*=?\s*"([^"]+)"', read(path))
        if m:
            return m.group(1)
    return ''


def _g10_behaviour(app):
    """Run tool/verify_shots.sh on synthetic captures and require it to refuse.

    The fixtures are built from the guard's own contract - REQUIRED_IDS, OPTIONAL_IDS,
    MIN_DISTINCT, MIN_SCREENS, and the coarse-hash marker it stamps - so one rig serves
    every repo that carries this guard, and a repo whose contract names more screens is
    not failed for having them.
    """
    import shutil
    import subprocess
    import tempfile
    vs = os.path.join(app, 'tool', 'verify_shots.sh')
    if not os.path.exists(vs):
        return ['tool/verify_shots.sh is missing, so its behaviour cannot be probed']
    problems = []
    guard_src = open(vs, encoding='utf-8').read()

    def setting(name, default):
        m = re.search(r'%s=\$\{%s:-"?([^"}]*)"?\}' % (name, name), guard_src)
        return m.group(1).split() if m else list(default)

    def number(name, default):
        m = re.search(r'%s=\$\{%s:-(\d+)\}' % (name, name), guard_src)
        return int(m.group(1)) if m else default

    REQ = setting('REQUIRED_IDS', ['main', 'tab', 'scroll'])
    OPT = setting('OPTIONAL_IDS', [])
    FLOOR = number('MIN_DISTINCT', 5)
    SCREENS = number('MIN_SCREENS', 5)
    # A table this guard wrote carries the coarse-hash marker; a fixture without it
    # is a table from before the marker and the guard says so (UNMEASURED) instead of
    # comparing, which would make every case look refused for the wrong reason.
    MARK = '# coarse: tiff16' if 'coarse: tiff16' in guard_src else None

    # Every surface the rig photographs: the contract's ids, with the tab family
    # expanded to the two tabs a phone layout shows.
    def expand(ids):
        out = []
        for sid in ids:
            out += ['tab1', 'tab2'] if sid == 'tab' else [sid]
        return out

    TABLE = list(REQ)
    FRAMES = expand(REQ)
    # One frame above the distinctness floor, so the "two ids share one image" case can
    # keep the floor satisfied while it breaks exactly one rule.
    for o in OPT:
        if len(FRAMES) >= FLOOR + 1:
            break
        if o not in TABLE:
            TABLE.append(o)
            FRAMES.append(o)
    if len(FRAMES) < FLOOR + 1:
        return ['the guard contract names only %d surfaces (required %s, optional %s), fewer '
                'than the %d its own distinctness floor needs, so no fixture can satisfy it'
                % (len(FRAMES), ' '.join(REQ), ' '.join(OPT) or 'none', FLOOR + 1)]
    KIND = 'phone'

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    def header(pkg='com.example.probe'):
        return '# package: %s\n' % pkg + (MARK + '\n' if MARK else '')

    # A translated capture is not the English capture: different text, mirrored
    # layout. The fixture keeps them apart on purpose, which is what the old
    # id-to-hash check got wrong.
    def marker_of(sid):
        # One marker per screen, the way the walker reads it off the widget tree: two
        # ids photographed on one screen carry the same marker and are refused, two
        # screens carry different ones. The rig has a case for each.
        return 'title:' + sid

    def manifest_text(rows):
        # The walker names the device kind in the manifest header ("# kind: phone|pad"),
        # and the guard refuses a set that does not name it, because the screen table is
        # per kind. A rig that leaves the line out asks the guard a question no real
        # capture asks, so every case dies at the kind check before its own assertion.
        return '# kind: %s\n' % KIND + '\n'.join(rows) + '\n'

    def fixture(root, labels=None, base_pkg='com.example.probe', live=0,
                extra_line=None, lang='ar', write_table=True, extra_frame=None,
                extra_table_id=None, occ=None):
        shots = os.path.join(root, 'shots')
        os.makedirs(shots, exist_ok=True)
        for i, sid in enumerate(FRAMES, 1):
            with open(os.path.join(shots, '%02d.png' % i), 'wb') as fh:
                fh.write(('%s-frame-%s' % (lang, sid)).encode())
        # The manifest rows look like the walker's own: the frame's path, the id, its
        # occurrence number, and the marker the walker read off the screen. The guard
        # resolves a row's path against the manifest's directory, so the path here is
        # absolute - a fixture that wrote "shots/01.png" asked the guard to look for
        # shots/shots/01.png and every case died before its assertion.
        rows = []
        for i, sid in enumerate(FRAMES, 1):
            claim = labels[i - 1] if labels else sid
            n = occ[i - 1] if occ else 1
            rows.append('%s %s#%d marker=%s'
                        % (os.path.join(shots, '%02d.png' % i), claim, n,
                           marker_of(claim)))
        if extra_frame:
            with open(os.path.join(shots, '%02d.png' % (len(FRAMES) + 1)), 'wb') as fh:
                fh.write(b'extra-frame')
            rows.append('%s %s#2 marker=%s'
                        % (os.path.join(shots, '%02d.png' % (len(FRAMES) + 1)),
                           extra_frame, marker_of(extra_frame)))
        if extra_line:
            rows.append(extra_line)
        with open(os.path.join(shots, 'manifest.txt'), 'w') as fh:
            fh.write(manifest_text(rows))
        if live:
            os.makedirs(os.path.join(shots, 'live'), exist_ok=True)
            for i in range(live):
                with open(os.path.join(shots, 'live', 'phone_%02d.png' % i), 'wb') as fh:
                    fh.write(b'device-screen-%d' % i)
        base = os.path.join(root, 'baseline.txt')
        with open(base, 'w') as fh:
            fh.write(header(base_pkg))
            for sid in FRAMES:
                fh.write(sha(('en-frame-' + sid).encode()) + '\n')
        vocab = os.path.join(root, 'screens.txt')
        with open(vocab, 'w') as fh:
            fh.write(header())
            if write_table:
                for sid in TABLE:
                    fh.write('%s %s %s\n' % (sid, sha(('en-frame-' + sid).encode()), KIND))
                if extra_table_id:
                    fh.write('%s %s %s\n' % (extra_table_id, sha(b'en-frame-extra'), KIND))
        return shots, base, vocab

    def run(root, shots, base, vocab, pkg='com.example.probe', lang='ar',
            write_table=False):
        env = dict(os.environ)
        env['SCREENS_FILE'] = vocab
        env['PATH'] = bin_dir + os.pathsep + env.get('PATH', '')
        if write_table:
            # The first English run is the only run that may write rows: without this
            # the guard has nothing to compare against and says so (exit 2,
            # UNMEASURED), which would be a verdict about the rig, not about the guard.
            env['WRITE_TABLE'] = '1'
        p = subprocess.run(['bash', vs, shots, lang, base, pkg], cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode

    def run_out(root, shots, base, vocab, pkg='com.example.probe', lang='ar',
                write_table=False):
        env = dict(os.environ)
        env['SCREENS_FILE'] = vocab
        env['PATH'] = bin_dir + os.pathsep + env.get('PATH', '')
        if write_table:
            env['WRITE_TABLE'] = '1'
        p = subprocess.run(['bash', vs, shots, lang, base, pkg], cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode('utf-8', 'replace')

    work = tempfile.mkdtemp(prefix='g10-')
    try:
        bin_dir = os.path.join(work, 'bin')
        os.makedirs(bin_dir)
        # The guard asks sips for each frame's pixel size to learn the device kind, and
        # shells out to it again to downscale. A stub that answers only the downscale
        # call leaves the size empty, and then every case dies before its assertion: a
        # rig that cannot reach its own verdicts reports a broken rule, not a broken rig.
        stub = os.path.join(bin_dir, 'sips')
        with open(stub, 'w') as fh:
            fh.write('#!/bin/sh\n'
                     'if [ "$1" = "-g" ]; then\n'
                     '  echo "  pixelWidth: 727"\n'
                     '  echo "  pixelHeight: 1580"\n'
                     '  exit 0\n'
                     'fi\n'
                     'out=""\nprev=""\nfor a in "$@"; do\n'
                     '  if [ "$prev" = "--out" ]; then out=$a; fi\n  prev=$a\ndone\n'
                     'cp "$4" "$out"\n')
        os.chmod(stub, 0o755)

        def case(name, **kw):
            root = os.path.join(work, name)
            os.makedirs(root, exist_ok=True)
            shots, base, vocab = fixture(root, **kw)
            return root, shots, base, vocab

        def english_case(name, ids, table_ids, na=None, base_pkg='com.example.probe'):
            root, shots, base, vocab = case(name, lang='en')
            for f in os.listdir(shots):
                if f.endswith('.png'):
                    os.remove(os.path.join(shots, f))
            rows = []
            for i, sid in enumerate(ids, 1):
                with open(os.path.join(shots, '%02d.png' % i), 'wb') as fh:
                    fh.write(('en-frame-' + sid).encode())
                rows.append('%s %s#1 marker=%s'
                            % (os.path.join(shots, '%02d.png' % i), sid, marker_of(sid)))
            for sid in (na or []):
                rows.append('- %s#0 not-applicable:no-scroll-extent' % sid)
            with open(os.path.join(shots, 'manifest.txt'), 'w') as fh:
                fh.write(manifest_text(rows))
            with open(base, 'w') as fh:
                fh.write(header(base_pkg))
                for sid in FRAMES:
                    fh.write(sha(('en-frame-' + sid).encode()) + '\n')
            with open(vocab, 'w') as fh:
                fh.write(header())
                for sid in table_ids:
                    fh.write('%s %s %s\n' % (sid, sha(('en-frame-' + sid).encode()), KIND))
            return root, shots, base, vocab

        cases = []
        root, shots, base, vocab = case('pass')
        cases.append(('a correctly labelled translated capture',
                      run(root, shots, base, vocab), 0))

        # The kind line is the guard's newest requirement: the table is per device kind,
        # so a set that does not name its kind cannot be matched to a row. The rig proves
        # the rule bites rather than inferring the kind from the pixels itself.
        root, shots, base, vocab = case('no_kind')
        mpath = os.path.join(shots, 'manifest.txt')
        with open(mpath, encoding='utf-8') as fh:
            body = fh.read().split('\n', 1)[1]
        with open(mpath, 'w', encoding='utf-8') as fh:
            fh.write(body)
        cases.append(('a capture whose manifest does not name its device kind',
                      run(root, shots, base, vocab), 1))

        swapped = list(FRAMES)
        swapped[0], swapped[1] = swapped[1], swapped[0]
        root, shots, base, vocab = case('shuffled', labels=swapped)
        # Not caught in a translated pass: pixels differ from English by construction,
        # so there is no table to compare a translated id against. Asserting the pass
        # records the gap instead of hiding it.
        cases.append(('a translated manifest whose ids are swapped (known gap)',
                      run(root, shots, base, vocab), 0))

        root, shots, base, vocab = case('unknown', labels=['home'] + FRAMES[1:])
        cases.append(('a manifest naming a screen the table does not list',
                      run(root, shots, base, vocab), 1))

        root, shots, base, vocab = case('dup', labels=[FRAMES[0], FRAMES[0]] + FRAMES[2:])
        cases.append(('a translated capture stuck on one screen',
                      run(root, shots, base, vocab), 1))

        # A screen named twice is two frames of one screen, whatever occurrence number
        # each row carries: the number is decoration, and comparing the whole "id#n"
        # string lets that one false name through. Both ways, because a check that
        # refused every occurrence number would refuse a real capture whose ids simply
        # happen to be numbered differently.
        root, shots, base, vocab = case('revisit', extra_frame=FRAMES[0])
        cases.append(('a capture that names one screen twice with different occurrence numbers',
                      run(root, shots, base, vocab), 1))

        root, shots, base, vocab = case('occ_ok', occ=[1, 2] + [1] * (len(FRAMES) - 2))
        cases.append(('a capture whose screens are distinct but numbered differently',
                      run(root, shots, base, vocab), 0))

        # Losing a required screen fails; a screen this device's layout cannot produce is
        # not a regression when the run says so with a reason the guard knows.
        root, shots, base, vocab = english_case(
            'shrink_required', FRAMES[:-1], TABLE)
        cases.append(('an English capture that stopped walking a required screen',
                      run(root, shots, base, vocab, lang='en'), 1))

        root, shots, base, vocab = english_case(
            'na_optional', FRAMES[:-1], TABLE, na=FRAMES[-1:])
        code, out = run_out(root, shots, base, vocab, lang='en')
        cases.append(('an English capture that marks a surface not applicable with a known reason',
                      code, 0))
        if code == 0:
            after = open(vocab, encoding='utf-8').read()
            for kept in FRAMES[-1:]:
                if not re.search(r'^%s ' % kept, after, re.M):
                    problems.append('the table dropped %s after a run that did not photograph it; '
                                    'the table names the contract, so a run cannot shrink it' % kept)
            if 'not applicable on this device' not in out:
                problems.append('the guard accepted a not-applicable capture without saying which '
                                'surfaces it did not photograph')

        root, shots, base, vocab = case('otherpkg', base_pkg='com.example.other')
        cases.append(('a baseline written for another app', run(root, shots, base, vocab), 1))

        root, shots, base, vocab = case('extras', live=30)
        cases.append(('thirty device screens outside the manifest',
                      run(root, shots, base, vocab), 0))

        root, shots, base, vocab = case('missing',
                                        extra_line='shots/99.png ghost#1')
        cases.append(('a manifest naming a frame that is not there',
                      run(root, shots, base, vocab), 1))

        root, shots, base, vocab = case('nobase')
        os.remove(base)
        cases.append(('a translated pass with no English baseline',
                      run(root, shots, base, vocab), 1))

        # English writes the table, so the id binding is proved the only way it can be: a
        # first English run defines it, a second run with two ids swapped is checked
        # against it. The first run records and says it had nothing to compare with
        # (UNMEASURED, exit 2) - a first run that reported a pass would be a gate that has
        # never checked anything.
        root, shots, base, vocab = case('en1', lang='en', write_table=False)
        first = run(root, shots, base, vocab, lang='en', write_table=True)
        if first != 2:
            problems.append('the first English run returned %d; it should record the table and '
                            'report UNMEASURED (2), not a verdict' % first)
        elif not re.search(r'^%s .* %s$' % (TABLE[0], KIND), open(vocab, encoding='utf-8').read(), re.M):
            problems.append('the first English run wrote no %s row for %s, so it defined no table'
                            % (KIND, TABLE[0]))
        root2 = os.path.join(work, 'en2')
        os.makedirs(root2, exist_ok=True)
        shots2, base2, vocab2 = fixture(root2, labels=swapped, lang='en', write_table=False)
        open(vocab2, 'w').write(open(vocab).read())
        cases.append(('an English manifest whose ids are swapped, against the table the last run wrote',
                      run(root2, shots2, base2, vocab2, lang='en'), 1))

        # The gate's own synthetic captures produce these hashes. A committed table
        # carrying one refuses the first real run and blames the walker for a shuffled
        # manifest, so the guard refuses it. The check is limited to a file under a tool/
        # directory, which is where the committed table and baseline live; a scratch
        # table outside tool/ is left alone.
        listed = re.search(r'FIXTURE_HASHES="([^"]*)"', guard_src, re.S)
        known = re.findall(r'\b[0-9a-f]{64}\b', listed.group(1)) if listed else []
        if not known:
            return problems + ['the guard lists no fixture hashes, so a poisoned committed table '
                               'cannot be told apart from a real one']
        fixture_hash = known[0]
        root, shots, base, vocab = case('fixture_committed')
        os.makedirs(os.path.join(root, 'tool'), exist_ok=True)
        poisoned = os.path.join(root, 'tool', 'screens.txt')
        with open(poisoned, 'w') as fh:
            # Otherwise a valid table, so the fixture check is the only thing that can
            # refuse it: a translated pass skips the id-to-hash comparison.
            fh.write(header())
            for i, sid in enumerate(TABLE):
                fh.write('%s %s %s\n' % (sid, fixture_hash if i == 0
                                         else sha(('en-frame-' + sid).encode()), KIND))
        cases.append(("a committed screen table carrying the gate's own fixture hashes",
                      run(root, shots, base, poisoned), 1))

        # The same poisoned row in a scratch table outside tool/: the fixture check is
        # scoped to the committed table, so this must pass. The row replaces a hash the
        # table already had, because adding a new id would add a surface the capture is
        # then refused for not photographing - a refusal for the wrong reason proves
        # nothing about the fixture check.
        root, shots, base, vocab = case('fixture_scratch')
        os.makedirs(os.path.join(root, 'scratch'), exist_ok=True)
        scratch_tbl = os.path.join(root, 'scratch', 'screens.txt')
        with open(scratch_tbl, 'w') as fh:
            fh.write(header())
            for i, sid in enumerate(TABLE):
                fh.write('%s %s %s\n' % (sid, fixture_hash if i == 0
                                         else sha(('en-frame-' + sid).encode()), KIND))
        cases.append(("the same fixture hash in a scratch table outside tool/",
                      run(root, shots, base, scratch_tbl), 0))

        if 'tab' in REQ:
            root, shots, base, vocab = english_case(
                'tab_grows', FRAMES + ['tab3'], TABLE)
            code = run(root, shots, base, vocab, lang='en', write_table=True)
            cases.append(('an English capture that grew a tab the table records only through its family',
                          code, 0))
            if code == 0 and not re.search(r'^tab3 ', open(vocab, encoding='utf-8').read(), re.M):
                problems.append('the table did not record tab3, which this run reached')

        # The distinctness floor: a complete set with one image too few is refused, one
        # image each is the pass case above, and a set where two ids carry one image is
        # refused for that reason rather than for its count.
        def images_case(name, contents):
            root, shots, base, vocab = case(name)
            for f in os.listdir(shots):
                if f.endswith('.png'):
                    os.remove(os.path.join(shots, f))
            rows = []
            for i, (data, sid) in enumerate(zip(contents, FRAMES), 1):
                with open(os.path.join(shots, '%02d.png' % i), 'wb') as fh:
                    fh.write(data)
                rows.append('shots/%02d.png %s#1' % (i, sid))
            with open(os.path.join(shots, 'manifest.txt'), 'w') as fh:
                fh.write(manifest_text(rows))
            return root, shots, base, vocab

        root, shots, base, vocab = images_case(
            'below_floor', [b'f%d' % min(i, FLOOR - 2) for i in range(len(FRAMES))])
        code, out = run_out(root, shots, base, vocab)
        cases.append(('a capture with fewer distinct images than the floor allows', code, 1))
        if code != 0 and 'distinct images' not in out:
            problems.append('a set below the distinct-image floor was refused without naming the '
                            'floor as the reason')

        root, shots, base, vocab = images_case('stuck', [b'f1'] * len(FRAMES))
        cases.append(('a walker stuck on one screen', run(root, shots, base, vocab), 1))

        # Two different screens carrying one image is the walker naming frames it never
        # reached. The refusal has to name the pair, because a refusal that names nothing
        # cannot be told from a refusal for some other reason.
        collide = [b'img-%d' % i for i in range(len(FRAMES))]
        collide[1] = collide[0]
        root, shots, base, vocab = images_case('id_collision', collide)
        code, out = run_out(root, shots, base, vocab)
        cases.append(('two ids carrying one image', code, 1))
        if code != 0:
            tail = out.split('share one image:')[-1].split(';')[0]
            named = tail.split()
            if len(named) < 2:
                problems.append('the refusal for two ids sharing one image named fewer than two '
                                'ids: %r' % tail)

        # The guard's three codes mean three different things - 0 verified, 1 refused,
        # 2 unmeasured - so every case asserts its own code exactly. Comparing "0" with
        # "not 0" flattens 2 into 1, and a guard that stops comparing would then look
        # identical to one that refuses.
        # The contract itself, pinned. Every fixture above is derived from the guard's
        # own REQUIRED_IDS and OPTIONAL_IDS, which is what makes the rig blind to a
        # contract change: a guard that quietly re-added a retired surface would simply
        # be handed that surface and pass. scroll stopped being a surface at 9ecd72b2 -
        # the scrolled state is the screen main already is, and the walker checks that
        # the drag moved the offset - so the vocabulary is pinned here and a guard that
        # drifts back fails the rig rather than reshaping it.
        # An app's vocabulary is its own - ehliyetsinav requires thirteen surfaces and
        # that is correct for it - so the pin is on the contract's shape rather than on
        # one app's list: scroll is retired and must not come back, and every app
        # requires main and tab. Anything else is the app's business.
        if 'scroll' in REQ or 'scroll' in OPT:
            problems.append('scroll is back in the surface vocabulary (REQUIRED_IDS=%r '
                            'OPTIONAL_IDS=%r); it stopped being a surface at 9ecd72b2 - '
                            'the scrolled state is the screen main already is, and the '
                            'walker checks that the drag moved the offset' % (REQ, OPT))
        if 'main' not in REQ or 'tab' not in REQ:
            problems.append('the contract requires neither main nor tab: REQUIRED_IDS=%r; '
                            'every app in this fleet has both' % (REQ,))
        CODES = {0: 'verified', 1: 'refused', 2: 'unmeasured'}
        for what, code, want in cases:
            if code != want:
                problems.append('%s returned %d (%s), and the case asserts %d (%s)'
                                % (what, code, CODES.get(code, 'unknown'),
                                   want, CODES.get(want, 'unknown')))

        # The rig has to be able to fail. Three doctors, each a mutation of the guard
        # under test that deletes one rule the rig claims to prove; each doctor must
        # flip exactly the case that rule protects. A rig that still passes a guard with
        # the rule cut out is a rig that would pass anything, so a doctor that does not
        # bite is reported as a problem rather than trusted.
        def doctor(name, old, new):
            if not old or old not in guard_src:
                problems.append('doctor %s: the guard no longer carries the text this doctor '
                                'removes, so the proof cannot run: %r' % (name, (old or '')[:70]))
                return None
            if old == new:
                problems.append('doctor %s: the doctor would change nothing' % name)
                return None
            path = os.path.join(work, 'doctor-%s.sh' % name)
            with open(path, 'w') as fh:
                fh.write(guard_src.replace(old, new, 1))
            return path

        def run_doctor(script, root, shots, base, vocab, lang='ar', write_table=False):
            env = dict(os.environ)
            env['SCREENS_FILE'] = vocab
            env['PATH'] = bin_dir + os.pathsep + env.get('PATH', '')
            if write_table:
                env['WRITE_TABLE'] = '1'
            p = subprocess.run(['bash', script, shots, lang, base, 'com.example.probe'],
                               cwd=root, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
            return p.returncode

        def guard_line(prefix):
            return next((l for l in guard_src.split('\n') if l.startswith(prefix)), '')

        # 1. The occurrence strip: with it removed, main#1 and main#2 become one screen
        #    and the capture that names one screen twice must pass instead of failing.
        dup_line = guard_line('DUP=')
        root, shots, base, vocab = case('doctor_revisit', extra_frame=FRAMES[0])
        d = doctor('occurrence', dup_line, dup_line.replace(" | cut -d'#' -f1", '', 1))
        if d:
            code = run_doctor(d, root, shots, base, vocab)
            if code != 0:
                problems.append('doctor occurrence: with the occurrence number no longer stripped '
                                'the guard still refused a capture naming one screen twice (exit '
                                '%d), so the case that proves the strip cannot fail' % code)

        # 2. The fixture-hash scope: applied to every file instead of the committed ones,
        #    the scratch table that must be left alone is refused.
        root, shots, base, vocab = case('doctor_fixture_scratch')
        os.makedirs(os.path.join(root, 'scratch'), exist_ok=True)
        scratch_tbl = os.path.join(root, 'scratch', 'screens.txt')
        with open(scratch_tbl, 'w') as fh:
            fh.write(header())
            for i, sid in enumerate(TABLE):
                fh.write('%s %s %s\n' % (sid, fixture_hash if i == 0
                                         else sha(('en-frame-' + sid).encode()), KIND))
        d = doctor('fixture_scope',
                   '[ "$(basename "$(dirname "$f")")" = "tool" ] || return 0', '')
        if d:
            code = run_doctor(d, root, shots, base, scratch_tbl)
            if code == 0:
                problems.append('doctor fixture_scope: with the fixture check applied to every '
                                'file the guard still passed a scratch table carrying a fixture '
                                'hash, so the case that proves the scope cannot fail')

        # 3. The not-applicable rows: ignored, a surface the run did not photograph counts
        #    as missing, and the capture that marked it with a known reason must be refused.
        root, shots, base, vocab = english_case('doctor_na', FRAMES[:-1], TABLE, na=FRAMES[-1:])
        d = doctor('na', guard_line('NA_IDS='), 'NA_IDS=""')
        if d:
            code = run_doctor(d, root, shots, base, vocab, lang='en')
            if code == 0:
                problems.append('doctor na: with not-applicable rows ignored the guard still '
                                'passed a capture that did not photograph a required surface, so '
                                'the case that proves the not-applicable path cannot fail')
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return problems

def check_g10_capture(app):
    """A capture run must fail when it produced nothing, produced one screen
    over and over, produced frames the app cannot show, or produced a
    non-English pass that is really the English one.

    Scope: this reads tool/verify_shots.sh and requires the behaviours that
    enforce those, then checks the workflow calls it. It cannot run the
    workflow; the script is what stops a silent capture.
    """
    p = os.path.join(app, '.github', 'workflows', 'ios-screenshots.yml')
    if not os.path.exists(p):
        return [('G10', None, 'no .github/workflows/ios-screenshots.yml')]
    src = open(p, encoding='utf-8').read()
    problems = []
    if 'if-no-files-found: error' not in src:
        problems.append('the shots upload does not fail when it has no files')
    if 'tool/verify_shots.sh' not in src:
        problems.append('the shots step does not run tool/verify_shots.sh')
    if re.search(r'continue-on-error:\s*true', src):
        problems.append('continue-on-error lets the capture pass while doing nothing')
    if 'tool/shots_screens.txt' not in src:
        problems.append('the shot-baseline artifact does not carry tool/shots_screens.txt, so the table dies with the runner')
    if '!/tmp/shots/live' not in src:
        problems.append('the shots artifact still uploads the live device screens')
    m = re.search(r'PKG=\$\((.*)\)[ \t]*$', src, re.M)
    if not m:
        problems.append('the shots step has no package lookup, so the baseline is not bound to the app')
    else:
        got = subprocess.run(['bash', '-c', m.group(1)], cwd=app,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode().strip()
        want = app_package_id(app)
        if not got or got == 'unknown':
            problems.append('the package lookup resolves to %r, so the guard would fall back to "unknown"' % got)
        elif want and got != want:
            problems.append('the package lookup resolves to %s, not %s' % (got, want))
    if 'shot_baseline_en.txt "$PKG"' not in src:
        problems.append('the shots step does not pass the package, so the baseline is not bound to the app')

    vs = os.path.join(app, 'tool', 'verify_shots.sh')
    if not os.path.exists(vs):
        problems.append('tool/verify_shots.sh is missing')
    else:
        body = open(vs, encoding='utf-8').read()
        for need, why in [
            ('MIN_SHOTS', 'the guard has no floor on the number of shots'),
            ('MIN_DISTINCT', 'the guard has no distinctness floor'),
            ('distinct images', 'the guard does not count distinct images'),
            ('manifest.txt', 'the guard does not read the walker manifest'),
            ('MIN_SCREENS', 'the guard has no floor on distinct screens'),
            ('shots_screens.txt', 'the guard does not check the screen ids against the app'),
            ('no English baseline', 'the guard lets a missing baseline pass'),
            ('holds $BHASHES hashes', 'the guard does not require a real baseline'),
            ('# package: ', 'the guard does not bind the baseline to its app'),
            ('belongs to', 'the guard does not fail a baseline from another app'),
            ('tolerance $TOLERANCE', 'the guard does not state its match tolerance'),
            ('the package id did not resolve', 'the guard does not refuse an unresolved package id'),
            # The table went per device kind in the guard's per-kind rewrite: the bootstrap
            # message now names the kind, so the needle has to carry it too. A needle that
            # cannot match any guard in the fleet is a rule that is red on every clean checkout.
            ('no committed screen table yet for $KIND; this English run defines it',
             'the guard cannot bootstrap the first English run for a device kind, which defines that kind\'s table'),
            ('no committed rows for $KIND yet',
             'the guard has no per-kind comparison bootstrap, so a first run for a kind cannot be compared'),
            ('names surface(s) this walker no longer walks',
             'the guard does not report a screen table that names surfaces the walker no longer walks'),
            ('English frames whose id does not match the committed screen table',
             'the guard does not check an English manifest against the committed screen table'),
            ('tab[0-9]+', 'the guard does not treat tab1..tabN as the tab family the table names'),
            ('screen ids appear more than once',
             'the guard does not refuse a manifest that names the same screen twice'),
            ('must not shrink the table',
             'the guard lets an English run shrink the screen table to what it happened to capture'),
            ('a translated frame swapped between two ids is not caught here',
             'the guard does not say what a translated pass cannot catch'),
            ('from the manifest', 'the guard counts the png files it finds instead of the frames the manifest names'),
            ("-not -path '*/live/*'", 'the guard does not exclude a live device preview directory'),
            ('comm -12', 'the guard does not compare the non-English pass with English'),
            ('nothing was compared', 'the guard lets an empty comparison pass'),
            ('FIXTURE_HASHES', 'the guard does not know the hashes its own synthetic captures produce'),
            ("carries the gate's own synthetic fixture hash",
             'the guard does not refuse a committed table or baseline carrying the gate\'s fixture hashes'),
            ('basename "$(dirname "$f")"', 'the guard does not keep the fixture check to the committed files'),
            ('REQUIRED_IDS', 'the guard does not say which screens every walker must reach'),
            ('OPTIONAL_IDS', 'the guard does not say which screens may come and go'),
            ('is_optional', 'the guard cannot tell an optional screen from a required one'),
            ('MIN_DISTINCT:-5', 'the distinctness floor is not the five a store set ships'),
            ('MIN_SCREENS:-5', 'the screen floor is not the five a store set ships'),
            # HOUSE_TARGET:-8 and 'short of target' are gone by design, not by accident: the
            # count target was replaced by the contract - every surface the screen table and
            # REQUIRED_IDS name, photographed or marked not applicable with a reason. Asserting
            # the removed constant would make the rule demand the design it replaced.
            ('share one image', 'the guard does not refuse two ids that carry the same image'),
            ('records the family as', 'the guard does not look a grown tab up through its family'),
        ]:
            if need not in body:
                problems.append(why)
        # die() is the script's only exit path; it must exit non-zero.
        m = re.search(r'die\(\)\s*\{[^}]*exit 1', body, re.S)
        if not m:
            problems.append('the guard has no failing exit path')
        # A floor on the list itself: an emptied or truncated list would let a
        # committed table carrying a fixture hash through.
        listed = re.search(r'FIXTURE_HASHES="([^"]*)"', body, re.S)
        known = re.findall(r'\b[0-9a-f]{64}\b', listed.group(1)) if listed else []
        if len(set(known)) < 6:
            problems.append('the guard lists %d fixture hashes; at least 6 are needed to cover '
                            'the synthetic set a poisoned table carries' % len(set(known)))
        for anchor, why in [
            ('at least $MIN_SHOTS are required', 'an empty capture does not fail the run'),
            ('no English baseline at', 'a missing baseline does not fail the run'),
            ('belongs to', 'a baseline from another app does not fail the run'),
            ('nothing was compared', 'an empty comparison does not fail the run'),
            ('screen ids appear more than once', 'a manifest naming one screen twice does not fail the run'),
            ("carries the gate's own synthetic fixture hash",
             'a committed table carrying the gate\'s fixture hashes does not fail the run'),
        ]:
            line = next((l for l in body.split('\n') if anchor in l), '')
            if not line or 'die ' not in line:
                problems.append(why)
    if not os.path.exists(os.path.join(app, 'tool', 'shot_baseline_en.txt')):
        problems.append('tool/shot_baseline_en.txt is missing; run an English capture and commit it')
    if not os.path.exists(os.path.join(app, 'tool', 'shots_screens.txt')):
        problems.append('tool/shots_screens.txt is missing; the expected screens must be listed')
    problems += _g10_behaviour(app)
    if problems:
        return [('G10', False, '; '.join(problems))]
    return [('G10', True,
             'run against synthetic captures built from the guard\'s own contract '
             '(REQUIRED_IDS, OPTIONAL_IDS, MIN_DISTINCT, MIN_SCREENS): a genuine translated '
             'capture passes; a stuck screen, a missing frame, another app\'s baseline, a '
             'missing baseline and a manifest naming a screen the table lacks are refused; '
             'thirty device screens outside the manifest do not change the verdict. The first '
             'English run records the table and reports UNMEASURED rather than a pass, and the '
             'next English run is refused when two ids are swapped; a translated swap is not '
             'caught, and the guard says so. A screen named twice is refused whatever '
             'occurrence number its rows carry, while distinct screens numbered differently are '
             'accepted. An English capture that stopped walking a required screen is refused '
             'rather than shrinking the table, and a surface the run marks not applicable with '
             'a reason the guard knows passes while the table keeps naming it. The workflow\'s '
             'own package command resolves to this app\'s id, not to "unknown", and the '
             'artifact carries both files the English run writes. A committed table or baseline '
             'carrying the gate\'s own fixture hashes is refused, while a scratch table outside '
             'tool/ is left alone. A complete set is judged on the contract rather than on a '
             'fixed count, and a set below the guard\'s distinct-image floor is refused naming '
             'that floor. A run where two different ids carry the same image is refused and both '
             'ids are named. A capture whose manifest does not name its device kind is '
             'refused rather than inferred. The rig itself is proved able to fail: three doctors, each a '
             'mutation of this guard that deletes one rule, flip exactly the case that rule '
             'protects - no occurrence strip passes a capture naming one screen twice, an '
             'unscoped fixture check refuses a scratch table, and ignored not-applicable rows '
             'refuse a capture that skipped a required surface')]


def check_bank_content(app):
    """Bank content: every question row must survive a structural read, and the gate must run.

    Exit 0 is the only pass. A missing tool/bank_content_gate.py is a FAIL rather than a SKIP,
    because a rule that quietly disappears from the run is coverage that is not there. UNMEASURED
    (exit 2) is a FAIL for the same reason: a repo that ships a bank and cannot be read has an
    unmeasured bank, not a clean one.
    """
    path = os.path.join(app, 'tool', 'bank_content_gate.py')
    if not os.path.isfile(path):
        return [('G13', False, 'tool/bank_content_gate.py is missing, so the bank was not checked')]
    rc, out = run('%s %s .' % (sys.executable, path), app)
    lines = [l for l in out.strip().splitlines() if l.strip()]
    detail = lines[-1] if lines else 'the bank content gate printed nothing'
    return [('G13', rc == 0, detail)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--app-dir', required=True)
    ap.add_argument('--skip-tests', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    app = os.path.abspath(args.app_dir)
    files = lib_files(app)
    rows = []
    rows += check_g9_admob_id(app)
    rows += check_g10_capture(app)
    rows += check_screen(app)
    rows += check_banner(app)
    rows += check_locales(app, files)
    rows += check_no_native_note(app, files)
    rows += check_key_parity(app, files)
    rows += check_topic_labels(app, files)
    rows += check_ads(app, files)
    rows += check_bank_content(app)
    rows += check_build(app, args.skip_tests)
    REQUIRED = {'G1', 'G2', 'G3', 'G4', 'G6', 'G10'}
    for i, (rid, ok, detail) in enumerate(rows):
        if ok is None and rid in REQUIRED:
            rows[i] = (rid, False, 'required check skipped: ' + detail)
    # A rule declared not applicable to this app is turned into a visible SKIP
    # with its reason, after the required check, so switching a rule off can
    # never be silent and never counts as a pass.
    na = not_applicable(app)
    if na:
        rows = [(rid, None, 'not applicable to this app: ' + na[rid])
                if (rid in na and ok is not True) else (rid, ok, detail)
                for (rid, ok, detail) in rows]
    failed = [r for r in rows if r[1] is False]
    skipped = [r for r in rows if r[1] is None]
    if args.json:
        print(json.dumps({'app': os.path.basename(app), 'passed': len(rows) - len(failed),
                          'failed': len(failed),
                          'rows': [{'id': r[0], 'ok': r[1], 'detail': r[2]} for r in rows]}, indent=2))
    else:
        print('release gate: %s' % os.path.basename(app))
        for rid, ok, detail in rows:
            label = 'SKIP' if ok is None else ('PASS' if ok else 'FAIL')
            print('%-4s %-3s %s' % (label, rid, detail))
        print('%d/%d passed, %d failed, %d skipped' % (
            len(rows) - len(failed) - len(skipped), len(rows), len(failed), len(skipped)))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
