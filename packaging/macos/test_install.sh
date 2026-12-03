#!/usr/bin/env bash
# `ok` never fails, so `test && ok || ko` is a safe if/else here.
# shellcheck disable=SC2015
# Tests for install.sh and the clodia-app shim (clodia-platform#756).
# Run: bash packaging/macos/test_install.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT
FAIL=0
ok() { echo "ok   $1"; }
ko() { echo "FAIL $1"; FAIL=1; }

# 1. A missing tool: one actionable message, exit 1, nothing downloaded.
out="$(env -i HOME="$TMP/home" PATH="/usr/bin:/bin:/usr/sbin:/sbin:$(dirname "$(command -v rustup 2>/dev/null || echo /nonexistent/x)")" \
  CLODIA_SRC_DIR="$TMP/src" CLODIA_LOG_DIR="$TMP/logs" CLODIA_DATA_DIR="$TMP/data" \
  bash "$HERE/install.sh" --ref main 2>&1)"
code=$?
if [ "$code" = 1 ] && grep -q "node is missing" <<<"$out" && [ ! -e "$TMP/src" ] && [ ! -e "$TMP/data" ]; then
  ok "missing node: exit 1, names node, nothing cloned or written"
else
  ko "missing node (exit $code): $out"
fi

# Load the functions alone.
# shellcheck source=packaging/macos/install.sh
CLODIA_INSTALL_LIB=1 source "$HERE/install.sh"
set +e

# 2. Release tag selection ignores the imported prefixed tags.
repo="$TMP/repo"
git init -q "$repo"
git -C "$repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
for t in logic-v9.12 tools-v9.0-rc3 web-apache2-final v0.2.0 v0.10.0 v0.9.1 v1.0.0-rc1; do
  git -C "$repo" tag "$t"
done
got="$(latest_release_tag "$repo")"
[ "$got" = "v0.10.0" ] && ok "latest release tag is v0.10.0, prefixed and rc tags ignored" || ko "latest tag: got '$got'"
git init -q "$TMP/empty" && git -C "$TMP/empty" -c user.name=t -c user.email=t@t commit -q --allow-empty -m i
[ -z "$(latest_release_tag "$TMP/empty")" ] && ok "no release tag: empty answer" || ko "empty repo tag"

# 3. Atomic install: a fresh install, an upgrade, and a failing move.
mkapp() { mkdir -p "$1/Contents"; echo "$2" > "$1/Contents/marker"; }
mkapp "$TMP/built-v1.app" v1
mkapp "$TMP/built-v2.app" v2
mkdir -p "$TMP/apps"
( install_bundle "$TMP/built-v1.app" "$TMP/apps/Clodia.app" )
[ "$(cat "$TMP/apps/Clodia.app/Contents/marker")" = v1 ] && ok "fresh install" || ko "fresh install"
( install_bundle "$TMP/built-v2.app" "$TMP/apps/Clodia.app" )
[ "$(cat "$TMP/apps/Clodia.app/Contents/marker")" = v2 ] && [ ! -e "$TMP/apps/Clodia.app.old" ] \
  && ok "upgrade replaces and cleans up" || ko "upgrade"

# The move of the new bundle fails: simulate it with a `mv` that refuses the
# final step, then check the old app is back.
out="$( mv() { if [ "${2:-}" = "$TMP/apps/Clodia.app" ] && [ "${1:-}" = "$TMP/apps/Clodia.app.new" ]; then return 1; fi; command mv "$@"; }
        install_bundle "$TMP/built-v1.app" "$TMP/apps/Clodia.app" 2>&1 )"
if [ "$(cat "$TMP/apps/Clodia.app/Contents/marker" 2>/dev/null)" = v2 ] && [ ! -e "$TMP/apps/Clodia.app.new" ]; then
  ok "failed move: the previous app is restored"
else
  ko "failed move: $out"
fi

# A read-only destination: the install fails and nothing is lost.
mkdir -p "$TMP/ro"
( install_bundle "$TMP/built-v1.app" "$TMP/ro/Clodia.app" ) >/dev/null 2>&1
chmod a-w "$TMP/ro"
( install_bundle "$TMP/built-v2.app" "$TMP/ro/Clodia.app" ) >/dev/null 2>&1
code=$?
chmod u+w "$TMP/ro"
if [ "$code" != 0 ] && [ "$(cat "$TMP/ro/Clodia.app/Contents/marker")" = v1 ]; then
  ok "read-only destination: refused, old app intact"
else
  ko "read-only destination (exit $code)"
fi

# 4. Config is written once and never rewritten.
DATA="$TMP/data2"
write_config "terra" "" ""
grep -q 'ssh_host = "terra"' "$DATA/app.toml" && grep -q "orchestrator_port = 7842" "$DATA/app.toml" \
  && ok "config seeded with the flags" || ko "config seed"

# 4b. Native mode (#749): mode and source written, and recognised.
DATA="$TMP/data3"
# shellcheck disable=SC2034  # read by write_config from install.sh
SRC="$TMP/src3"
write_config "" "" "" 1
grep -q 'mode = "native"' "$DATA/app.toml" && grep -q "source_dir = \"$TMP/src3\"" "$DATA/app.toml" \
  && native_config "$DATA/app.toml" && ok "native config written and recognised" || ko "native config"
! native_config "$TMP/data2/app.toml" && ok "a containers config is not native" || ko "containers config read as native"

# 5. The shim: version comparison and the help text.
shim="$TMP/clodia-app"
sed -e "s#@CLODIA_SRC@#$repo#g" -e "s#@CLODIA_REPO@#$repo#g" "$HERE/clodia-app" > "$shim"
out="$(bash "$shim" 2>&1)"; code=$?
[ "$code" = 2 ] && grep -q "clodia-app update" <<<"$out" && ok "shim usage" || ko "shim usage ($code)"
out="$(CLODIA_APP_DIRS="$TMP/noapps" bash "$shim" version 2>&1)"
grep -q "not installed" <<<"$out" && ok "shim version without an app" || ko "shim version: $out"
mkapp "$TMP/apps2/Clodia.app" x
out="$(CLODIA_APP_DIRS="$TMP/noapps:$TMP/apps2" bash "$shim" version 2>&1)"
grep -q "$TMP/apps2/Clodia.app" <<<"$out" && ok "shim finds the app in the configured dirs" || ko "shim dirs: $out"

# 6. --help works when the script is piped, as through curl (#776).
out="$(bash -s -- --help < "$HERE/install.sh" 2>&1)"; code=$?
[ "$code" = 0 ] && grep -q "install.sh \[--ref" <<<"$out" && ok "--help piped through bash -s" || ko "--help piped ($code): $out"

# 7. update without any release tag says so instead of exiting silently.
src2="$TMP/src2"
git clone -q "$TMP/empty" "$src2"
out="$(CLODIA_SRC_DIR="$src2" CLODIA_APP_REPO="$TMP/empty" bash "$shim" update 2>&1)"; code=$?
[ "$code" = 1 ] && grep -q "no release tag" <<<"$out" && ok "update without a release tag explains itself" || ko "update no tag ($code): $out"

# 8. update fetches from CLODIA_APP_REPO, not from the clone's old origin.
git -C "$src2" remote set-url origin /nonexistent/old-origin
CLODIA_SRC_DIR="$src2" CLODIA_APP_REPO="$repo" CLODIA_APP_DIRS="$TMP/noapps" bash "$shim" update --ref v0.10.0 >/dev/null 2>&1
[ "$(git -C "$src2" remote get-url origin)" = "$repo" ] && ok "update uses CLODIA_APP_REPO" || ko "update origin"

exit "$FAIL"
