#!/usr/bin/env bash
# Cases for tools/locale_distinct.sh. Exact exit codes, never "non-zero":
# 0 pass, 1 refused, 2 unmeasured. A case that cannot fail is not a case.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
T="$HERE/locale_distinct.sh"
R="$HERE/rig/locale_distinct"
fail=0
case_() { # name expected actual
  if [ "$2" = "$3" ]; then echo "ok   $1 (exit $3)"; else echo "FAIL $1 expected exit $2, got $3"; fail=1; fi
}
bash "$T" "$R/pass" 5 >/dev/null 2>&1; case_ "two different locales pass" 0 $?
bash "$T" "$R/same" 5 >/dev/null 2>&1; case_ "two identical locales refused" 1 $?
bash "$T" "$R/reenc" 5 >/dev/null 2>&1; case_ "re-encoded identical frames refused" 1 $?
bash "$T" "$R/short" 5 >/dev/null 2>&1; case_ "locale below the floor refused" 1 $?
bash "$T" "$R/nonexistent" 5 >/dev/null 2>&1; case_ "missing directory is unmeasured" 2 $?
mkdir -p "$R/empty/phone_en"; bash "$T" "$R/empty" 5 >/dev/null 2>&1; case_ "empty locale refused" 1 $?
out=$(bash "$T" "$R/same" 5 2>&1)
case "$out" in *"phone en and tr"*) echo "ok   refusal names both locales";; *) echo "FAIL refusal does not name both locales: $out"; fail=1;; esac
[ "$fail" -eq 0 ] && { echo "RESULT: PASS"; exit 0; }
echo "RESULT: FAIL"; exit 1
