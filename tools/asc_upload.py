#!/usr/bin/env python3
"""Upload a locale's screenshots to App Store Connect - after refusing a wrong set.

The guard lives here, inside the thing that uploads, rather than in a workflow that
schedules it: an upload cannot happen without locale_distinct.sh passing first, and
there is no flag that skips it. That is the whole reason this file exists. The key
stays in the vault and is copied into the sandbox for the run; it is never a repo
secret, because a key in ten repos is how today's leak happened.

Usage:
  asc_upload.py --bundle com.roidnet.x --shots /tmp/shots [--floor 5] [--upload]

Default is a dry run: it resolves the app, checks the version is a draft, runs the
guard, and prints exactly what it would replace. --upload performs it.
"""
import argparse, json, os, re, subprocess, sys, time, base64, hashlib, urllib.request, urllib.error

KEYDIR = os.environ.get("ASC_KEYDIR", "/home/sandbox/.vault/app-store-connect-api-key-p8-079b3a")
BASE = "https://api.appstoreconnect.apple.com"
DEVICE_TYPE = {"phone": "APP_IPHONE_67", "pad": "APP_IPAD_PRO_3GEN_129"}

# The capture writes short codes (phone_en), the listing publishes full locales
# (en-US, en-GB, ar-SA). A short code that matches more than one published locale
# is refused rather than guessed: ehliyetsinav publishes both en-GB and en-US, and
# picking one silently is how a set lands in the wrong slot.
def match_locale(short, published):
    exact = [l for l in published if l == short]
    if exact:
        return exact, []
    lang = short.split("-")[0]
    cands = [l for l in published if l.split("-")[0] == lang]
    if len(cands) == 1:
        return cands, []
    return [], cands


def token():
    from cryptography.hazmat.primitives import serialization, hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = open(KEYDIR + "/username").read()
    keyid = re.search(r"Key ID:\s*([A-Z0-9]{10})", u).group(1)
    iss = re.search(r"Issuer ID:\s*([0-9a-f-]{36})", u).group(1)
    k = serialization.load_pem_private_key(open(KEYDIR + "/password", "rb").read().strip(), password=None)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    now = int(time.time())
    hdr = {"alg": "ES256", "kid": keyid, "typ": "JWT"}
    pl = {"iss": iss, "iat": now, "exp": now + 900, "aud": "appstoreconnect-v1"}
    si = (b64(json.dumps(hdr, separators=(",", ":")).encode()) + "." +
          b64(json.dumps(pl, separators=(",", ":")).encode())).encode()
    der = k.sign(si, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    return si.decode() + "." + b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def api(path, method="GET", body=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": "Bearer " + token(),
                                          "Content-Type": "application/json"})
    try:
        r = urllib.request.urlopen(req, timeout=60)
        raw = r.read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return {"_err": e.code, "_body": e.read().decode()[:400]}


def resolve(bundle):
    apps = api("/v1/apps?limit=200&filter[bundleId]=" + bundle)
    if "_err" in apps or not apps.get("data"):
        sys.exit("asc_upload: cannot resolve %s: %s" % (bundle, apps.get("_body", apps)))
    app = apps["data"][0]
    vs = api("/v1/apps/%s/appStoreVersions?limit=20" % app["id"])["data"]
    draft = [v for v in vs if v["attributes"]["appStoreState"] == "PREPARE_FOR_SUBMISSION"]
    if not draft:
        # The one thing this tool must never do is touch a version that is live or
        # in review: that is a listing change, and those are the owner's.
        sys.exit("asc_upload: %s has no PREPARE_FOR_SUBMISSION version (states: %s); refusing"
                 % (bundle, [v["attributes"]["appStoreState"] for v in vs]))
    v = draft[0]
    locs = api("/v1/appStoreVersions/%s/appStoreVersionLocalizations?limit=50" % v["id"])["data"]
    return app, v, {L["attributes"]["locale"]: L["id"] for L in locs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--shots", required=True)
    ap.add_argument("--floor", default="5")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args()

    # The guard runs first and there is no way past it.
    guard = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale_distinct.sh")
    rc = subprocess.call(["bash", guard, a.shots, a.floor])
    if rc != 0:
        sys.exit("asc_upload: the guard refused this set (exit %d); nothing was uploaded" % rc)

    app, version, locs = resolve(a.bundle)
    plan = []
    ambiguous = {}
    for d in sorted(os.listdir(a.shots)):
        p = os.path.join(a.shots, d)
        if not os.path.isdir(p):
            continue
        dev, loc = d.split("_", 1)
        frames = sorted(f for f in os.listdir(p) if f.endswith(".png"))
        matched, cands = match_locale(loc, list(locs))
        if not matched and len(cands) > 1:
            ambiguous[loc] = cands
        plan.append({"device": dev, "locale": loc, "frames": len(frames),
                     "display_type": DEVICE_TYPE.get(dev),
                     "localization": matched[0] if matched else None,
                     "candidates": cands})
    if ambiguous:
        sys.exit("asc_upload: %s publishes more than one locale for %s; name it explicitly "
                 "rather than letting this guess: %s" % (a.bundle, sorted(ambiguous), ambiguous))
    missing = [p for p in plan if not p["localization"]]
    print(json.dumps({"bundle": a.bundle, "version": version["attributes"]["versionString"],
                      "state": version["attributes"]["appStoreState"],
                      "upload": bool(a.upload), "plan": plan,
                      "locales_not_published": sorted({p["locale"] for p in missing})}, indent=1))
    if missing:
        sys.exit("asc_upload: %s publishes no locale %s; refusing"
                 % (a.bundle, sorted({p["locale"] for p in missing})))
    if not a.upload:
        print("asc_upload: dry run, nothing sent")
        return
    sys.exit("asc_upload: the upload path is not implemented yet and refuses rather than "
             "pretending; nothing was uploaded")


if __name__ == "__main__":
    main()
