#!/usr/bin/env bash
# Export a compose instance of Clodia into one bundle (clodia-platform#758).
#
#   export-compose.sh --compose-dir <dir> --out <bundle>.tar [--no-rag]
#
# Run as the user that owns the containers (on terra: sudo -u clodia -i bash …),
# with agent-server and clodia-tools STOPPED. The source is never written: every
# volume is read through a throwaway container with the volume mounted
# read-only and no network.
#
# The parts are the volumes and binds that agent-server and clodia-tools mount
# under /datadir, /gateway-state and /shared, read from `docker compose config`
# (the real layout, not an assumed one). `clodia-app migrate import` maps each
# container path to the native data directory.
set -euo pipefail

IMAGE="${CLODIA_EXPORT_IMAGE:-alpine:3.20}"
COMPOSE_DIR="" OUT="" RAG=1

die() { echo "error: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --compose-dir) COMPOSE_DIR="${2:?}"; shift 2 ;;
    --out) OUT="${2:?}"; shift 2 ;;
    --no-rag) RAG=0; shift ;;
    -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done
[ -n "$COMPOSE_DIR" ] && [ -n "$OUT" ] || die "--compose-dir and --out are required"
[ -f "$COMPOSE_DIR/docker-compose.yml" ] || die "no docker-compose.yml in $COMPOSE_DIR"
[ -e "$OUT" ] && die "$OUT exists: choose another name"
command -v python3 >/dev/null || die "python3 is required"
docker info >/dev/null 2>&1 || die "docker does not answer (run as the owner of the containers)"

dc() { (cd "$COMPOSE_DIR" && docker compose "$@"); }

# 1. Nothing writes while we read.
running="$(dc ps --status running -q agent-server clodia-tools 2>/dev/null || true)"
[ -z "$running" ] || die "agent-server or clodia-tools is running: stop them first (docker compose stop agent-server clodia-tools)"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/clodia-export.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/bundle/parts"

# 2. The mounts, from the resolved compose config.
dc config --format json > "$WORK/config.json"
python3 - "$WORK/config.json" "$COMPOSE_DIR" > "$WORK/mounts.tsv" <<'PY'
import json, os, sys
cfg = json.load(open(sys.argv[1]))
vols = cfg.get("volumes") or {}
seen = {}
for svc in ("agent-server", "clodia-tools"):
    for m in (cfg.get("services", {}).get(svc, {}).get("volumes") or []):
        tgt = m.get("target", "")
        if not tgt.startswith(("/datadir", "/gateway-state", "/shared")) or tgt in seen:
            continue
        if m.get("type") == "volume":
            src = (vols.get(m["source"]) or {}).get("name") or m["source"]
            seen[tgt] = ("volume", src)
        elif m.get("type") == "bind":
            seen[tgt] = ("bind", os.path.join(sys.argv[2], m["source"]) if not os.path.isabs(m["source"]) else m["source"])
for tgt, (kind, src) in sorted(seen.items(), key=lambda kv: (kv[0].count("/"), kv[0])):
    print(f"{tgt}\t{kind}\t{src}")
PY
[ -s "$WORK/mounts.tsv" ] || die "no /datadir, /gateway-state or /shared mount found in the compose config"

# 3. Each mount → one tar, read-only, no network; counted inside the container.
i=0
: > "$WORK/parts.tsv"
while IFS=$'\t' read -r tgt kind src; do
  i=$((i + 1))
  part="part-$(printf '%02d' "$i").tar"
  if [ "$kind" = bind ] && [ ! -d "$src" ]; then
    echo "skip $tgt: bind source $src does not exist" >&2
    continue
  fi
  echo "export $tgt ($kind $src)" >&2
  docker run --rm --network none -v "$src:/src:ro" "$IMAGE" tar -C /src -cf - . > "$WORK/bundle/parts/$part"
  counts="$(docker run --rm --network none -v "$src:/src:ro" "$IMAGE" sh -c \
    'f=$(find /src -type f | wc -l); b=$(find /src -type f -exec stat -c %s {} + 2>/dev/null | awk "{s+=\$1} END {print s+0}"); echo "$f $b"')"
  printf '%s\t%s\t%s\t%s\t%s\n' "$part" "$tgt" "$kind" "$src" "$counts" >> "$WORK/parts.tsv"
  if [ "$tgt" = /datadir ] && [ "${counts%% *}" = 0 ]; then
    die "the /datadir volume ($src) is empty: wrong instance or wrong volume name"
  fi
done < "$WORK/mounts.tsv"

# 4. RAG rows from rag-search, only when the stack has it.
if [ "$RAG" = 1 ] && dc config --services | grep -qx rag-search; then
  was_up="$(dc ps --status running -q rag-search 2>/dev/null || true)"
  [ -n "$was_up" ] || dc up -d rag-pg rag-search >/dev/null
  for _ in $(seq 1 60); do
    dc exec -T rag-search python -c "import ingest; ingest.list_collections()" >/dev/null 2>&1 && break
    sleep 5
  done
  dc exec -T rag-search python -c \
    "import ingest,json; [print(json.dumps(r, default=str)) for c in ingest.list_collections() for r in ingest.export_collection(c['collection'])]" \
    > "$WORK/bundle/rag.jsonl"
  [ -n "$was_up" ] || dc stop rag-search rag-pg >/dev/null
fi

# 5. Manifest: per part counts (container) checked against the tar, sha256, survey.
python3 - "$WORK" "$(hostname)" <<'PY'
import hashlib, json, os, socket, sys, tarfile, time
work, host = sys.argv[1], sys.argv[2]
b = os.path.join(work, "bundle")
parts, survey_topics, seeds, last_chat = [], set(), set(), 0.0
for line in open(os.path.join(work, "parts.tsv")):
    name, tgt, kind, src, counts = line.rstrip("\n").split("\t")
    files, size = (int(x) for x in counts.split())
    path = os.path.join(b, "parts", name)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    tfiles = tbytes = 0
    with tarfile.open(path) as t:
        for m in t:
            if not m.isfile():
                continue
            tfiles += 1
            tbytes += m.size
            rel = m.name[2:] if m.name.startswith("./") else m.name
            full = (tgt.rstrip("/") + "/" + rel)
            bits = full.split("/")
            if "-sessions" in full and bits[-1].startswith("chat-") and bits[-1].endswith(".jsonl"):
                last_chat = max(last_chat, m.mtime)
            if full.startswith("/datadir/clodia-vault/topics-store/") and bits[-1] == "meta.json" and len(bits) == 7:
                survey_topics.add(f"{bits[4]}/{bits[5]}")
            if full.startswith("/datadir/agents/") and len(bits) >= 5:
                seeds.add(bits[3])
    if (tfiles, tbytes) != (files, size):
        sys.exit(f"{tgt}: the container counted {files} files / {size} B, the tar has {tfiles} / {tbytes}")
    parts.append({"file": f"parts/{name}", "target": tgt, "kind": kind, "source": src,
                  "files": files, "bytes": size, "sha256": h.hexdigest()})
rag_rows = {}
rag = os.path.join(b, "rag.jsonl")
if os.path.exists(rag):
    cur = None
    for line in open(rag):
        r = json.loads(line)
        if r.get("type") == "collection":
            cur = r["name"]; rag_rows[cur] = {"documents": 0, "chunks": 0}
        elif r.get("type") in ("document", "chunk") and cur:
            rag_rows[cur][r["type"] + "s"] += 1
manifest = {"format": "clodia-compose-export/1", "host": host,
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "parts": parts, "rag": os.path.exists(rag),
            "survey": {"last_chat_activity": last_chat, "topics": sorted(survey_topics),
                       "seeds": sorted(seeds), "rag_rows": rag_rows}}
json.dump(manifest, open(os.path.join(b, "manifest.json"), "w"), indent=2)
print(f"{len(parts)} parts, {sum(p['files'] for p in parts)} files, "
      f"{len(survey_topics)} topics, {len(rag_rows)} RAG collections", file=sys.stderr)
PY

tar -C "$WORK/bundle" -cf "$OUT" manifest.json parts $( [ -f "$WORK/bundle/rag.jsonl" ] && echo rag.jsonl )
chmod 0600 "$OUT"
echo "bundle: $OUT ($(du -h "$OUT" | cut -f1))"
