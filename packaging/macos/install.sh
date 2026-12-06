#!/usr/bin/env bash
# Build Clodia from source and install it on this Mac (clodia-platform#756).
#
#   install.sh [--ref <tag|branch|sha>] [--repo <url|path>] [--native]
#              [--backend-ssh-host <host>] [--orchestrator-port N] [--gateway-port N]
#
# --native: the app runs the gateway and the orchestrator itself (#749); the
# installer prepares their environments with `uv sync --frozen`.
#
# No Apple Developer account is involved: the bundle is built here, ad-hoc
# signed, and carries no quarantine attribute, so Gatekeeper does not object.
# The data directory is never touched beyond creating app.toml once.
set -euo pipefail

REPO_URL="${CLODIA_APP_REPO:-https://github.com/r-clodia/clodia-app}"
SRC="${CLODIA_SRC_DIR:-$HOME/Library/Caches/Clodia/src}"
DATA="${CLODIA_DATA_DIR:-$HOME/Library/Application Support/Clodia}"
BIN_DIR="${CLODIA_BIN_DIR:-$HOME/.local/bin}"
LOG_DIR="${CLODIA_LOG_DIR:-$HOME/Library/Logs/Clodia}"
APP_NAME="Clodia.app"

die() { echo "error: $*" >&2; exit 1; }

usage() {
  # A heredoc, not lines of "$0": piped through curl, $0 is "bash" (#776).
  cat <<'USAGE'
Build Clodia from source and install it on this Mac (clodia-platform#756).

  install.sh [--ref <tag|branch|sha>] [--repo <url|path>] [--native]
             [--backend-ssh-host <host>] [--orchestrator-port N] [--gateway-port N]

--native: the app runs the gateway and the orchestrator itself (#749); the
installer prepares their environments with `uv sync --frozen` (needs uv).

No Apple Developer account is involved: the bundle is built here, ad-hoc
signed, and carries no quarantine attribute, so Gatekeeper does not object.
The data directory is never touched beyond creating app.toml once.
USAGE
}

# check_toolchain <node major>: each failure prints the exact fix and stops
# BEFORE any download or build.
check_toolchain() {
  [ "$(uname -s)" = "Darwin" ] || die "this script is for macOS"
  local macos major have
  macos="$(sw_vers -productVersion)"
  major="${macos%%.*}"
  [ "$major" -ge 14 ] || die "macOS 14 or later is required (this Mac: $macos)"
  xcode-select -p >/dev/null 2>&1 || die "Xcode Command Line Tools are missing. Run: xcode-select --install"
  command -v git >/dev/null 2>&1 || die "git is missing. Run: xcode-select --install"
  command -v rustup >/dev/null 2>&1 || die "rustup is missing. Run: curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
  command -v node >/dev/null 2>&1 || die "node is missing. Install Node $1, e.g.: brew install node@$1 (or fnm install $1)"
  have="$(node --version | sed 's/^v//; s/\..*//')"
  [ "$have" = "$1" ] || die "node $1 is required, found $(node --version). Install it, e.g.: brew install node@$1 (or fnm install $1)"
  command -v npm >/dev/null 2>&1 || die "npm is missing (it comes with node $1)"
}

# The Node major the source pins (versions.toml), from the copy next to this
# script when there is one (not when piped through curl), else 24.
pinned_node_major() {
  local here=""
  [ -n "${BASH_SOURCE[0]:-}" ] && here="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
  if [ -n "$here" ] && [ -f "$here/../../versions.toml" ]; then
    awk -F'"' '/^\[node\]/{n=1} n && /^version/{split($2,v,"."); print v[1]; exit}' "$here/../../versions.toml"
  else
    echo 24
  fi
}

# latest_release_tag <repo>: the highest v<major>.<minor>.<patch>. The imported
# history's prefixed tags (logic-*, tools-*, web-*) are not releases.
latest_release_tag() {
  git -C "$1" tag --list 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 || true
}

# install_bundle <built.app> <dest.app>: replace dest atomically. A failure,
# or an interrupt, leaves the previous app or the new one in place, never none.
install_bundle() {
  local built="$1" dest="$2"
  local new="$dest.new" old="$dest.old"
  rm -rf "$new" "$old"
  ditto "$built" "$new"
  # shellcheck disable=SC2064  # expand the paths now: the trap may fire after return
  trap "if [ ! -d '$dest' ] && [ -d '$old' ]; then mv '$old' '$dest'; fi; rm -rf '$new'" EXIT INT TERM
  if [ -d "$dest" ]; then
    mv "$dest" "$old"
  fi
  if ! mv "$new" "$dest" 2>/dev/null; then
    [ -d "$old" ] && mv "$old" "$dest"
    rm -rf "$new"
    trap - EXIT INT TERM
    die "could not move the new app into $(dirname "$dest"); the previous version is untouched"
  fi
  rm -rf "$old"
  trap - EXIT INT TERM
}

# native_config <app.toml>: true when it says mode = "native" (#749).
native_config() {
  [ -f "$1" ] && grep -Eq '^[[:space:]]*mode[[:space:]]*=[[:space:]]*"native"' "$1"
}

# sync_backends <src>: the locked environments the native app runs (#749).
# The venvs survive `git clean` (excluded there), so this is an update.
sync_backends() {
  command -v uv >/dev/null 2>&1 || die "uv is missing (native mode needs it). Run: brew install uv"
  local c
  for c in gateway orchestrator; do
    (cd "$1/$c" && uv sync --frozen --quiet) || die "uv sync failed in $1/$c"
  done
  echo "backends: environments synced in $1/{gateway,orchestrator}/.venv"
}

# write_config <ssh host> <orchestrator port> <gateway port> [native]: the
# #755 defaults with the flags applied. Never overwrites an existing file.
write_config() {
  local mode="containers"
  [ "${4:-}" = 1 ] && mode="native"
  mkdir -p "$DATA"
  cat > "$DATA/app.toml" <<EOF
# Clodia desktop app configuration (clodia-platform#755).

[frontdoor]
port = 7842                 # bound on 127.0.0.1 only

[backend]
mode = "$mode"         # "containers" (today's stack, here or over ssh) or "native" (#749)
ssh_host = "$1"               # "" = containers on this machine; else an ssh destination, e.g. "terra"
orchestrator_port = ${2:-7842}    # host port of the ingress on the backend machine
gateway_port = ${3:-7849}         # host port of clodia-tools on the backend machine
tools_ui_token_file = ""    # optional file holding CLODIA_TOOLS_UI_TOKEN; "" = pass the person's bearer

[native]                    # used with mode = "native": the app runs the backends itself
source_dir = "$SRC"
python = ""                 # interpreter for both; "" = <source_dir>/<component>/.venv/bin/python
EOF
}

main() {
  local REF="" SSH_HOST="" ORCH_PORT="" GW_PORT="" NATIVE=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --ref) REF="${2:?--ref needs a value}"; shift 2 ;;
      --repo) REPO_URL="${2:?--repo needs a value}"; shift 2 ;;
      --backend-ssh-host) SSH_HOST="${2:?--backend-ssh-host needs a value}"; shift 2 ;;
      --orchestrator-port) ORCH_PORT="${2:?--orchestrator-port needs a value}"; shift 2 ;;
      --gateway-port) GW_PORT="${2:?--gateway-port needs a value}"; shift 2 ;;
      --native) NATIVE=1; shift ;;
      -h|--help) usage; exit 0 ;;
      *) die "unknown option: $1 (see --help)" ;;
    esac
  done
  local p
  for p in "$ORCH_PORT" "$GW_PORT"; do
    [ -z "$p" ] || [[ "$p" =~ ^[0-9]+$ ]] || die "ports must be numbers, got '$p'"
  done

  mkdir -p "$LOG_DIR"
  local log
  log="$LOG_DIR/install-$(date +%Y%m%d-%H%M%S).log"
  exec > >(tee -a "$log") 2>&1
  echo "Clodia install, log: $log"

  # 1. toolchain
  check_toolchain "$(pinned_node_major)"

  # 2. source
  mkdir -p "$(dirname "$SRC")"
  if [ ! -d "$SRC/.git" ]; then
    git clone --quiet "$REPO_URL" "$SRC"
  else
    git -C "$SRC" remote set-url origin "$REPO_URL"
    git -C "$SRC" fetch --quiet --tags --prune --force origin
  fi
  if [ -z "$REF" ]; then
    REF="$(latest_release_tag "$SRC")"
    [ -n "$REF" ] || die "no release tag (v*) in $REPO_URL yet; pass --ref <branch|sha>"
  fi
  local target="$REF"
  if git -C "$SRC" rev-parse --verify --quiet "origin/$REF^{commit}" >/dev/null; then
    target="origin/$REF"
  fi
  git -C "$SRC" checkout --quiet --detach --force "$target"
  git -C "$SRC" clean -fdxq -e web/node_modules -e app/node_modules -e app/src-tauri/target \
    -e gateway/.venv -e orchestrator/.venv
  local version
  version="$(tr -d '[:space:]' < "$SRC/VERSION")"
  # What /health reports (#751): version, commit, build time.
  python3 "$SRC/scripts/write-build-info.py" >/dev/null
  echo "source: $REF ($(git -C "$SRC" rev-parse --short HEAD)), version $version"

  # 3. build
  (cd "$SRC" && rustup toolchain install >/dev/null)
  (cd "$SRC/web" && npm ci --no-audit --no-fund && PUBLIC_API_BASE_URL='' npm run build)
  (cd "$SRC/app" && npm ci --no-audit --no-fund \
    && npx tauri build --bundles app --config "{\"version\":\"$version\"}")
  local built="$SRC/app/src-tauri/target/release/bundle/macos/$APP_NAME"
  [ -d "$built" ] || die "the build did not produce $built"
  if [ "$NATIVE" = 1 ] || native_config "$DATA/app.toml"; then
    sync_backends "$SRC"
  fi

  # 4. install
  local dest_dir="/Applications"
  if [ ! -w "$dest_dir" ]; then
    dest_dir="$HOME/Applications"
    mkdir -p "$dest_dir"
  fi
  local dest="$dest_dir/$APP_NAME" was_running=0 _
  if pgrep -f "$dest/Contents/MacOS/" >/dev/null 2>&1; then
    was_running=1
    osascript -e 'quit app "Clodia"' >/dev/null 2>&1 || true
    for _ in $(seq 1 20); do
      pgrep -f "$dest/Contents/MacOS/" >/dev/null 2>&1 || break
      sleep 0.5
    done
    if pgrep -f "$dest/Contents/MacOS/" >/dev/null 2>&1; then
      die "Clodia did not quit; close it and run again"
    fi
  fi
  install_bundle "$built" "$dest"

  # 5. config
  if [ ! -f "$DATA/app.toml" ]; then
    write_config "$SSH_HOST" "$ORCH_PORT" "$GW_PORT" "$NATIVE"
    echo "config: wrote $DATA/app.toml"
  elif [ "$NATIVE" = 1 ] && ! native_config "$DATA/app.toml"; then
    echo "config: $DATA/app.toml exists and is left as it is: set mode = \"native\" under [backend] to use the native backends"
  elif [ -n "$SSH_HOST$ORCH_PORT$GW_PORT" ]; then
    echo "config: $DATA/app.toml exists and is left as it is; ignored:" \
         "${SSH_HOST:+--backend-ssh-host $SSH_HOST }${ORCH_PORT:+--orchestrator-port $ORCH_PORT }${GW_PORT:+--gateway-port $GW_PORT}"
  fi

  # 6. shim
  mkdir -p "$BIN_DIR"
  sed -e "s#@CLODIA_SRC@#$SRC#g" -e "s#@CLODIA_REPO@#$REPO_URL#g" \
    "$SRC/packaging/macos/clodia-app" > "$BIN_DIR/clodia-app.new"
  chmod 755 "$BIN_DIR/clodia-app.new"
  mv "$BIN_DIR/clodia-app.new" "$BIN_DIR/clodia-app"
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "note: add $BIN_DIR to your PATH: echo 'export PATH=\"$BIN_DIR:\$PATH\"' >> ~/.zprofile" ;;
  esac

  # 7. report
  if [ "$was_running" = 1 ]; then
    open "$dest"
  fi
  local installed
  installed="$(defaults read "$dest/Contents/Info" CFBundleShortVersionString 2>/dev/null || echo "?")"
  echo
  echo "Clodia $installed installed in $dest"
  if [ "$dest_dir" = "$HOME/Applications" ]; then
    echo "  (/Applications is not writable by you, so ~/Applications was used)"
  fi
  echo "  data:   $DATA"
  echo "  source: $SRC ($REF)"
  echo "  update: clodia-app update"
  echo "Next: open Clodia and log in with your recovery key."
}

# Tests source this file with CLODIA_INSTALL_LIB=1 to call the functions alone.
if [ "${CLODIA_INSTALL_LIB:-0}" = 1 ]; then
  # shellcheck disable=SC2317  # `exit` is reached only when the file is executed
  return 0 2>/dev/null || exit 0
fi
main "$@"
