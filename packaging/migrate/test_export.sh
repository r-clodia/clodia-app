#!/usr/bin/env bash
# export-compose.sh against a throwaway compose project (clodia-platform#758).
# Needs Docker; run: bash packaging/migrate/test_export.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
docker info >/dev/null 2>&1 || { echo "skip: no docker"; exit 0; }
T="$(mktemp -d "${TMPDIR:-/tmp}/clodia-export-test.XXXXXX")"
P="clodiaexport$$"
cleanup() {
  (cd "$T/stack" && docker compose -p "$P" down -v >/dev/null 2>&1) || true
  docker volume rm "${P}-data" >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

mkdir -p "$T/stack/local-shared/sub"
echo shared > "$T/stack/local-shared/sub/f.txt"
docker volume create "${P}-data" >/dev/null
cat > "$T/stack/docker-compose.yml" <<YML
name: $P
services:
  agent-server:
    image: alpine:3.20
    command: ["sleep", "3600"]
    volumes:
      - data:/datadir
      - agents:/datadir/agents
      - transfer:/shared
  clodia-tools:
    image: alpine:3.20
    command: ["sleep", "3600"]
    volumes:
      - data:/datadir
      - vault:/datadir/clodia-vault
      - state:/gateway-state
      - ./local-shared:/datadir/clodia-vault/topics-store/_shared-local
volumes:
  data:
    external: true
    name: ${P}-data
  agents:
  vault:
  state:
  transfer:
YML
dc() { (cd "$T/stack" && docker compose -p "$P" "$@"); }
dc up -d >/dev/null
dc exec -T clodia-tools sh -c '
  mkdir -p /datadir/data/claude-sessions /datadir/secrets/ca /datadir/plugins/p /gateway-state \
           /datadir/clodia-vault/topics-store/SEAL-1/acme /datadir/clodia-vault/store
  echo "{}" > /datadir/data/claude-sessions/chat-1.jsonl
  echo key > /datadir/secrets/ca/ca.key
  echo "{}" > /datadir/clodia-vault/topics-store/SEAL-1/acme/meta.json
  echo "{}" > /datadir/clodia-vault/store/cred.json
  echo "x: 1" > /gateway-state/clodia-tools-config.yaml'
dc exec -T agent-server sh -c 'mkdir -p /datadir/agents/clodia /shared/exchanges && echo s > /datadir/agents/clodia/agent.yaml && echo e > /shared/exchanges/a.clx'

# Refuses while the stack runs.
if bash "$HERE/export-compose.sh" --compose-dir "$T/stack" --out "$T/b.tar" 2>"$T/err"; then
  fail "export ran with agent-server up"
fi
grep -q "is running" "$T/err" || fail "unexpected refusal: $(cat "$T/err")"

before="$(docker run --rm -v "${P}-data:/s:ro" alpine:3.20 sh -c 'find /s -type f -exec md5sum {} + | sort')"
dc stop agent-server clodia-tools >/dev/null
COMPOSE_PROJECT_NAME="$P" bash "$HERE/export-compose.sh" --compose-dir "$T/stack" --out "$T/b.tar" 2>"$T/log" || fail "export: $(cat "$T/log")"
after="$(docker run --rm -v "${P}-data:/s:ro" alpine:3.20 sh -c 'find /s -type f -exec md5sum {} + | sort')"
[ "$before" = "$after" ] || fail "the source volume changed"

mkdir "$T/x" && tar -C "$T/x" -xf "$T/b.tar"
python3 - "$T/x/manifest.json" <<'PY' || fail "manifest"
import json, sys
m = json.load(open(sys.argv[1]))
t = {p["target"]: p for p in m["parts"]}
assert set(t) == {"/datadir", "/datadir/agents", "/datadir/clodia-vault", "/gateway-state",
                  "/shared", "/datadir/clodia-vault/topics-store/_shared-local"}, sorted(t)
assert t["/datadir/agents"]["files"] == 1 and t["/shared"]["files"] == 1
assert t["/datadir/clodia-vault/topics-store/_shared-local"]["kind"] == "bind"
s = m["survey"]
assert s["topics"] == ["SEAL-1/acme"], s
assert s["seeds"] == ["clodia"], s
assert s["last_chat_activity"] > 0
print("manifest ok")
PY
[ "$(stat -f %Lp "$T/b.tar" 2>/dev/null || stat -c %a "$T/b.tar")" = 600 ] || fail "bundle mode"

# The bundle imports cleanly (dry run: a temporary data directory, then verify).
PY="$HERE/../../gateway/.venv/bin/python"
if [ -x "$PY" ]; then
  CLODIA_BUNDLE_ROOT="$HERE/../.." "$PY" "$HERE/../../gateway/cli.py" migrate import --dry-run --no-rag "$T/b.tar" \
    > "$T/report.json" 2>"$T/imp.log" || fail "dry-run import: $(cat "$T/report.json" "$T/imp.log")"
  python3 -c "import json,sys; r=json.load(open(sys.argv[1])); assert r['ok'] and r['verify']['ok'], r" "$T/report.json" \
    || fail "dry-run report"
  echo "dry-run import ok"
fi

# An empty /datadir is refused.
docker run --rm -v "${P}-data:/s" alpine:3.20 sh -c 'rm -rf /s/* /s/.[!.]* 2>/dev/null; true'
if bash "$HERE/export-compose.sh" --compose-dir "$T/stack" --out "$T/empty.tar" --no-rag 2>"$T/err2"; then
  fail "export accepted an empty /datadir"
fi
grep -q "is empty" "$T/err2" || fail "unexpected: $(cat "$T/err2")"
[ ! -e "$T/empty.tar" ] || fail "a bundle was left for an empty source"
echo "ok: export-compose.sh"
