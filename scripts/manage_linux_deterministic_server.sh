#!/usr/bin/env bash
# Path: scripts/manage_linux_deterministic_server.sh
# Purpose: Manage an isolated native-Linux deterministic Factorio server from a copied real-base save.

set -euo pipefail

usage() {
  cat <<'EOF'
usage: manage_linux_deterministic_server.sh {bootstrap|deploy|deploy-if-required|reset|start|stop|status} [options]

Options:
  --root PATH           Dedicated server state (default: ~/.local/share/factorio-rl/deterministic).
  --runtime-root PATH   Private Factorio runtime (default: ~/.local/share/factorio-rl/runtime/factorio-2.1.26).
  --factorio-bin PATH   Factorio executable (defaults below --runtime-root).
  --read-data PATH      Factorio read-data directory (defaults below --runtime-root).
  --source-save PATH    Required for bootstrap; copied once into the dedicated root.
  --episode-id ID       Episode identity written by reset (default: timestamp).
  --technology NAME     Research target recorded in the episode manifest.
  --bootstrap-profile NAME
                        Supply contract: reduced-v1 (default) or supplied-v1.
  --gui-mods PATH       Linux GUI Factorio mods directory (default: ~/.factorio/mods).
  --game-port PORT      Game port (default: 34199).
  --rcon-port PORT      Loopback RCON port (default: 27017).
  --update-threads N    Factorio update-runner thread count per world
                        (engine default when omitted; 1 = single update thread).
  --cpu-affinity LIST   Pin Factorio to a taskset CPU list (for example 0-3,8).
  --nice N              Lower this server's CPU priority by N (0..19).
  --fleet-mode          Headless lane mode; never sync GUI mods or snapshot
                        a lane save into the repository saves directory.
  --without-laya-mod    Fleet mode only: stage and enable just the deterministic
                        and training mods (legacy two-mod factories).

bootstrap copies --source-save only when the dedicated save does not already
exist. It never modifies the source save or the normal ~/.factorio profile.
reset backs up the isolated save before replacing it from --source-save.
deploy replaces both project mods on the isolated server and matching Linux GUI
profile; it requires a stopped server. It never restarts the GUI client. start
requires a completed bootstrap and snapshots the selected save into
<repository>/saves/mod_playground.zip for reproducible handoff.
EOF
}

die() {
  echo "native Linux deterministic server: $*" >&2
  exit 1
}

require_port() {
  if (( FLEET_MODE )) && [[ "$2" == "0" ]]; then
    return 0
  fi
  [[ "$2" =~ ^[0-9]+$ ]] && (( 10#$2 >= 1 && 10#$2 <= 65535 )) \
    || die "$1 must be an integer between 1 and 65535"
}

ACTION="${1:-}"
[[ -n "$ACTION" ]] || { usage >&2; exit 2; }
if [[ "$ACTION" == "-h" || "$ACTION" == "--help" ]]; then
  usage
  exit 0
fi
shift || true

CANONICAL_STATE_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/factorio-rl/deterministic"
STATE_ROOT="$CANONICAL_STATE_ROOT"
ROOT_EXPLICIT=0
RUNTIME_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/factorio-rl/runtime/factorio-2.1.26"
FACTORIO_BIN=""
READ_DATA=""
SOURCE_SAVE=""
EPISODE_ID=""
TECHNOLOGY=""
BOOTSTRAP_PROFILE="reduced-v1"
GUI_MODS_PATH="$HOME/.factorio/mods"
GAME_PORT=34199
RCON_PORT=27017
UPDATE_THREADS=""
CPU_AFFINITY=""
NICE_LEVEL=0
FLEET_MODE=0
WITHOUT_LAYA_MOD=0

while (($#)); do
  case "$1" in
    --root) STATE_ROOT="${2:?missing --root value}"; ROOT_EXPLICIT=1; shift 2 ;;
    --runtime-root) RUNTIME_ROOT="${2:?missing --runtime-root value}"; shift 2 ;;
    --factorio-bin) FACTORIO_BIN="${2:?missing --factorio-bin value}"; shift 2 ;;
    --read-data) READ_DATA="${2:?missing --read-data value}"; shift 2 ;;
    --source-save) SOURCE_SAVE="${2:?missing --source-save value}"; shift 2 ;;
    --episode-id) EPISODE_ID="${2:?missing --episode-id value}"; shift 2 ;;
    --technology) TECHNOLOGY="${2:?missing --technology value}"; shift 2 ;;
    --bootstrap-profile) BOOTSTRAP_PROFILE="${2:?missing --bootstrap-profile value}"; shift 2 ;;
    --gui-mods) GUI_MODS_PATH="${2:?missing --gui-mods value}"; shift 2 ;;
    --game-port) GAME_PORT="${2:?missing --game-port value}"; shift 2 ;;
    --rcon-port) RCON_PORT="${2:?missing --rcon-port value}"; shift 2 ;;
    --update-threads) UPDATE_THREADS="${2:?missing --update-threads value}"; shift 2 ;;
    --cpu-affinity) CPU_AFFINITY="${2:?missing --cpu-affinity value}"; shift 2 ;;
    --nice) NICE_LEVEL="${2:?missing --nice value}"; shift 2 ;;
    --fleet-mode) FLEET_MODE=1; shift ;;
    --without-laya-mod) WITHOUT_LAYA_MOD=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

case "$ACTION" in
  bootstrap|deploy|deploy-if-required|reset|start|stop|status) ;;
  *) usage >&2; exit 2 ;;
esac

require_port "game port" "$GAME_PORT"
require_port "RCON port" "$RCON_PORT"
if (( 10#$GAME_PORT != 0 || 10#$RCON_PORT != 0 )); then
  [[ "$GAME_PORT" != "$RCON_PORT" ]] || die "game port and RCON port must differ"
fi
[[ "$BOOTSTRAP_PROFILE" == "reduced-v1" || "$BOOTSTRAP_PROFILE" == "supplied-v1" ]] \
  || die "bootstrap profile must be reduced-v1 or supplied-v1"
if [[ -n "$UPDATE_THREADS" ]]; then
  [[ "$UPDATE_THREADS" =~ ^[0-9]+$ ]] && (( 10#$UPDATE_THREADS >= 1 && 10#$UPDATE_THREADS <= 64 )) \
    || die "update threads must be between 1 and 64"
fi
if [[ -n "$CPU_AFFINITY" ]]; then
  command -v taskset >/dev/null 2>&1 || die "taskset is required for --cpu-affinity"
  taskset -c "$CPU_AFFINITY" true >/dev/null 2>&1 \
    || die "invalid or unavailable CPU affinity list: $CPU_AFFINITY"
fi
[[ "$NICE_LEVEL" =~ ^[0-9]+$ ]] && (( 10#$NICE_LEVEL <= 19 )) \
  || die "nice must be an integer between 0 and 19"
if (( WITHOUT_LAYA_MOD )); then
  # Legacy two-mod worlds are disposable saved-world lanes only: never the real
  # deterministic root (compared canonically, so symlinks and ../ cannot alias
  # it), and only the lifecycle the saved-world manager drives.
  (( FLEET_MODE )) || die "--without-laya-mod requires --fleet-mode"
  (( ROOT_EXPLICIT )) || die "--without-laya-mod requires an explicit disposable --root"
  [[ "$(realpath -m -- "$STATE_ROOT")" != "$(realpath -m -- "$CANONICAL_STATE_ROOT")" ]] \
    || die "--without-laya-mod refuses the canonical deterministic root: $STATE_ROOT"
  case "$ACTION" in
    bootstrap|start|stop|status) ;;
    *) die "--without-laya-mod supports only bootstrap, start, stop and status, not $ACTION" ;;
  esac
fi

FACTORIO_BIN="${FACTORIO_BIN:-$RUNTIME_ROOT/bin/x64/factorio}"
READ_DATA="${READ_DATA:-$RUNTIME_ROOT/data}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$REPO_ROOT/scripts/factorio_runtime_config.sh"
DATA_ROOT="$STATE_ROOT"
MODS_PATH="$DATA_ROOT/mods"
SAVE_PATH="$DATA_ROOT/saves/mod_playground.zip"
REPO_SAVE_PATH="$REPO_ROOT/saves/mod_playground.zip"
SECRET_PATH="$DATA_ROOT/rcon-password"
PID_PATH="$DATA_ROOT/factorio.pid"
STDIN_PATH="$DATA_ROOT/factorio.stdin"
STDIN_KEEPER_PID_PATH="$DATA_ROOT/factorio-stdin-keeper.pid"
CONFIG_PATH="$DATA_ROOT/config.ini"
SERVER_SETTINGS="$DATA_ROOT/server-settings.json"
EPISODE_DIR="$DATA_ROOT/episode"
EPISODE_MANIFEST="$EPISODE_DIR/current.json"
if (( WITHOUT_LAYA_MOD )); then
  # Two-mod mode deletes the Laya mod from MODS_PATH: a mods/ symlink must not
  # carry that into another server's mods (such as the canonical root's).
  disposable_root_real="$(realpath -m -- "$DATA_ROOT")"
  [[ "$(realpath -m -- "$MODS_PATH")" == "$disposable_root_real"/* ]] \
    || die "--without-laya-mod refuses a mods directory outside the disposable root: $MODS_PATH -> $(realpath -m -- "$MODS_PATH")"
fi

sha256_file() {
  sha256sum "$1" | awk '{print $1}'
}

repository_revision() {
  git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo unknown
}

dirty_file_count() {
  git -C "$REPO_ROOT" status --porcelain --untracked-files=normal 2>/dev/null | wc -l | tr -d ' '
}

tree_hash() {
  local root="$1"
  (
    cd "$root"
    # LC_ALL=C pins byte-order sorting; tools/autonomous_run.py:_directory_hash
    # replicates this exact contract when re-verifying episode manifests.
    find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | awk '{print $1}'
  )
}

server_running() {
  [[ -f "$PID_PATH" ]] && kill -0 "$(<"$PID_PATH")" 2>/dev/null
}

stop_stdin_keeper() {
  if [[ -f "$STDIN_KEEPER_PID_PATH" ]] \
    && kill -0 "$(<"$STDIN_KEEPER_PID_PATH")" 2>/dev/null; then
    kill "$(<"$STDIN_KEEPER_PID_PATH")" 2>/dev/null || true
  fi
  rm -f "$STDIN_KEEPER_PID_PATH" "$STDIN_PATH"
}

assert_stopped() {
  server_running && die "server is already running (PID $(<"$PID_PATH"))"
  rm -f "$PID_PATH"
  stop_stdin_keeper
}

write_server_files() {
  mkdir -p "$MODS_PATH" "$DATA_ROOT/saves" "$DATA_ROOT/logs" "$DATA_ROOT/script-output"
  write_factorio_runtime_config "$CONFIG_PATH" "$READ_DATA" "$DATA_ROOT" "$UPDATE_THREADS"
  local autosave_line=""
  if (( FLEET_MODE )); then
    # Disposable headless fleet worlds never reload _autosaveN.zip; disabling
    # periodic blocking autosaves avoids synchronized zlib + disk stalls.
    autosave_line='  "autosave_interval": 0,'$'\n'
  fi
  if (( FLEET_MODE )) || [[ ! -f "$SERVER_SETTINGS" ]]; then
    cat > "$SERVER_SETTINGS" <<EOF
{
  "name": "Factorio RL Linux Deterministic Server",
  "description": "Private isolated native Linux deterministic Factorio server",
  "visibility": {"public": false, "lan": false},
  "game_password": "",
  "require_user_verification": false,
  "auto_pause": false,
${autosave_line}  "auto_pause_when_players_connect": false,
  "minimum_segment_size": 32768,
  "maximum_segment_size": 32768
}
EOF
  fi
  # A legacy two-mod world lists no Laya entry at all (it has no mod to enable).
  local laya_entry=$'  {"name":"factorio_laya_agent","enabled":true},\n'
  if (( WITHOUT_LAYA_MOD )); then laya_entry=''; fi
  cat > "$MODS_PATH/mod-list.json" <<EOF
{"mods":[
  {"name":"base","enabled":true},
  {"name":"elevated-rails","enabled":true},
  {"name":"quality","enabled":true},
  {"name":"recycler","enabled":true},
  {"name":"space-age","enabled":true},
  {"name":"factorio_cursor_rl_agent","enabled":true},
${laya_entry}  {"name":"factorio_training_lab","enabled":true}
]}
EOF
  local threads_json="null" affinity_json="null"
  [[ -n "$UPDATE_THREADS" ]] && threads_json="$UPDATE_THREADS"
  [[ -n "$CPU_AFFINITY" ]] && affinity_json="\"$CPU_AFFINITY\""
  cat > "$DATA_ROOT/runtime-settings.json" <<EOF
{
  "factorio_update_threads": $threads_json,
  "cpu_affinity": $affinity_json,
  "nice": $NICE_LEVEL
}
EOF
}

sync_mod() {
  assert_stopped
  [[ -f "$REPO_ROOT/factorio_mod/control.lua" ]] || die "deterministic mod is missing"
  [[ -f "$REPO_ROOT/factorio_mod/info.json" ]] || die "deterministic mod metadata is missing"
  [[ -f "$REPO_ROOT/factorio_training_lab/control.lua" ]] || die "training mod is missing"
  [[ -f "$REPO_ROOT/factorio_training_lab/info.json" ]] || die "training mod metadata is missing"
  (( WITHOUT_LAYA_MOD )) || resolve_laya_mod_source
  [[ "$(realpath -m "$GUI_MODS_PATH")" != "$(realpath -m "$MODS_PATH")" ]] \
    || die "GUI mods directory must not be the isolated server mods directory"
  sync_mod_copy "$MODS_PATH" factorio_cursor_rl_agent factorio_mod
  sync_mod_copy "$MODS_PATH" factorio_training_lab factorio_training_lab
  if (( WITHOUT_LAYA_MOD )); then
    rm -rf "$MODS_PATH/factorio_laya_agent"
  else
    sync_mod_copy_abs "$MODS_PATH" factorio_laya_agent "$LAYA_MOD_SOURCE"
  fi
  if (( ! FLEET_MODE )); then
    "$REPO_ROOT/scripts/sync_linux_gui_mods.sh" --mods-dir "$GUI_MODS_PATH" \
      --build-dir "$DATA_ROOT/build/runtime_mods"
  fi
  write_server_files
}

# The Laya runtime mod is built from the same shared source as the deterministic
# mod. A prepared saved-world stages it at the repo root; otherwise build it.
resolve_laya_mod_source() {
  if [[ -n "${LAYA_MOD_SOURCE:-}" ]]; then
    return
  fi
  if [[ -f "$REPO_ROOT/factorio_laya_agent/info.json" ]]; then
    LAYA_MOD_SOURCE="$REPO_ROOT/factorio_laya_agent"
  elif [[ -f "$DATA_ROOT/build/runtime_mods/factorio_laya_agent/info.json" ]]; then
    LAYA_MOD_SOURCE="$DATA_ROOT/build/runtime_mods/factorio_laya_agent"
  elif [[ -f "$REPO_ROOT/tools/build_runtime_mods.py" ]]; then
    python3 "$REPO_ROOT/tools/build_runtime_mods.py" --runtime laya \
      --output "$DATA_ROOT/build/runtime_mods" >/dev/null
    LAYA_MOD_SOURCE="$DATA_ROOT/build/runtime_mods/factorio_laya_agent"
  fi
  [[ -n "${LAYA_MOD_SOURCE:-}" && -f "$LAYA_MOD_SOURCE/info.json" ]] \
    || die "Laya runtime mod source is missing"
}

sync_mod_copy() {
  local target_root="$1" mod_name="$2" source_name="$3"
  [[ "$target_root" != "/" ]] || die "refusing to deploy a mod directly under /"
  mkdir -p "$target_root"
  rm -rf "$target_root/$mod_name"
  if (( FLEET_MODE )); then
    cp -a --reflink=auto "$REPO_ROOT/$source_name" "$target_root/$mod_name"
  else
    cp -a "$REPO_ROOT/$source_name" "$target_root/$mod_name"
  fi
}

sync_mod_copy_abs() {
  local target_root="$1" mod_name="$2" source_path="$3"
  [[ "$target_root" != "/" ]] || die "refusing to deploy a mod directly under /"
  mkdir -p "$target_root"
  rm -rf "$target_root/$mod_name"
  cp -a "$source_path" "$target_root/$mod_name"
}

deploy_if_required() {
  assert_stopped
  resolve_laya_mod_source
  if [[ -d "$MODS_PATH/factorio_cursor_rl_agent" ]] \
    && diff -qr "$REPO_ROOT/factorio_mod" "$MODS_PATH/factorio_cursor_rl_agent" >/dev/null 2>&1 \
    && [[ -d "$MODS_PATH/factorio_training_lab" ]] \
    && diff -qr "$REPO_ROOT/factorio_training_lab" "$MODS_PATH/factorio_training_lab" >/dev/null 2>&1 \
    && [[ -d "$MODS_PATH/factorio_laya_agent" ]] \
    && diff -qr "$LAYA_MOD_SOURCE" "$MODS_PATH/factorio_laya_agent" >/dev/null 2>&1; then
    echo "server project mod copies already match"
    sync_mod_copy_check_gui
    return
  fi
  sync_mod
  echo "changed project mods deployed to $MODS_PATH and $GUI_MODS_PATH"
}

sync_mod_copy_check_gui() {
  resolve_laya_mod_source
  if [[ (-e "$GUI_MODS_PATH/factorio_cursor_rl_agent" && ! -d "$GUI_MODS_PATH/factorio_cursor_rl_agent") \
    || (-e "$GUI_MODS_PATH/factorio_training_lab" && ! -d "$GUI_MODS_PATH/factorio_training_lab") \
    || (-e "$GUI_MODS_PATH/factorio_laya_agent" && ! -d "$GUI_MODS_PATH/factorio_laya_agent") ]] \
    || ! diff -qr "$REPO_ROOT/factorio_mod" "$GUI_MODS_PATH/factorio_cursor_rl_agent" >/dev/null 2>&1 \
    || ! diff -qr "$REPO_ROOT/factorio_training_lab" "$GUI_MODS_PATH/factorio_training_lab" >/dev/null 2>&1 \
    || ! diff -qr "$LAYA_MOD_SOURCE" "$GUI_MODS_PATH/factorio_laya_agent" >/dev/null 2>&1; then
    sync_mod
    echo "changed GUI project mod copies deployed to $GUI_MODS_PATH"
  fi
}

ensure_secret() {
  if [[ ! -s "$SECRET_PATH" ]]; then
    umask 077
    od -An -N32 -tx1 /dev/urandom | tr -d ' \n' > "$SECRET_PATH"
  fi
  chmod 600 "$SECRET_PATH"
}

snapshot_save_to_repository() {
  local snapshot_source="$SOURCE_SAVE"
  [[ -n "$snapshot_source" ]] || snapshot_source="$SAVE_PATH"
  [[ -f "$snapshot_source" ]] || die "save snapshot source is missing: $snapshot_source"
  mkdir -p "$(dirname "$REPO_SAVE_PATH")"
  local temporary="$REPO_SAVE_PATH.start.$$"
  cp -p "$snapshot_source" "$temporary"
  cmp -s "$snapshot_source" "$temporary" || {
    rm -f "$temporary"
    die "repository save snapshot does not match source save"
  }
  mv "$temporary" "$REPO_SAVE_PATH"
  echo "snapshotted server save to repository at $REPO_SAVE_PATH"
}

bootstrap() {
  [[ -x "$FACTORIO_BIN" ]] || die "Factorio executable is missing: $FACTORIO_BIN"
  [[ -d "$READ_DATA/base" ]] || die "Factorio read-data root is invalid: $READ_DATA"
  [[ -n "$SOURCE_SAVE" ]] || die "bootstrap requires --source-save"
  [[ -f "$SOURCE_SAVE" ]] || die "source save is missing: $SOURCE_SAVE"
  assert_stopped
  mkdir -p "$DATA_ROOT/saves"
  if [[ ! -f "$SAVE_PATH" ]]; then
    if (( FLEET_MODE )); then
      cp --reflink=auto -p "$SOURCE_SAVE" "$SAVE_PATH"
    else
      cp -p "$SOURCE_SAVE" "$SAVE_PATH"
    fi
  fi
  sync_mod
  ensure_secret
  echo "bootstrapped isolated deterministic server at $DATA_ROOT using copied save $SAVE_PATH"
}

write_episode_manifest() {
  local source_hash copy_hash deterministic_hash laya_hash training_hash revision dirty created temporary
  source_hash="$(sha256_file "$SOURCE_SAVE")"
  copy_hash="$(sha256_file "$SAVE_PATH")"
  deterministic_hash="$(tree_hash "$MODS_PATH/factorio_cursor_rl_agent")"
  laya_hash="$(tree_hash "$MODS_PATH/factorio_laya_agent")"
  training_hash="$(tree_hash "$MODS_PATH/factorio_training_lab")"
  revision="$(repository_revision)"
  dirty="$(dirty_file_count)"
  created="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  [[ -n "$EPISODE_ID" ]] || EPISODE_ID="episode-$(date -u +%Y%m%dT%H%M%SZ)-${RANDOM}"
  mkdir -p "$EPISODE_DIR"
  temporary="$EPISODE_MANIFEST.tmp.$$"
  cat > "$temporary" <<EOF
{
  "schema_version": "1.0.0",
  "episode_id": "$EPISODE_ID",
  "bootstrap_profile": "$BOOTSTRAP_PROFILE",
  "target_technology": "$TECHNOLOGY",
  "surface": "nauvis",
  "force": "player",
  "source_save": "$(realpath "$SOURCE_SAVE")",
  "source_save_sha256": "$source_hash",
  "isolated_save": "$SAVE_PATH",
  "isolated_save_sha256": "$copy_hash",
  "baseline_world_fingerprint": "sha256:$copy_hash",
  "deployed_factorio_mod_sha256": "$deterministic_hash",
  "deployed_factorio_laya_agent_sha256": "$laya_hash",
  "deployed_factorio_training_lab_sha256": "$training_hash",
  "baseline_verified": false,
  "initial_game_tick": null,
  "repository_revision": "$revision",
  "dirty_worktree_file_count": $dirty,
  "created_at": "$created",
  "started_at": null,
  "ended_at": null,
  "termination_reason": null
}
EOF
  mv "$temporary" "$EPISODE_MANIFEST"
  rm -f \
    "$DATA_ROOT/logs/deterministic-power-state.json" \
    "$DATA_ROOT/logs/deterministic-plan-reservations.jsonl" \
    "$DATA_ROOT/logs/deterministic-plan-reservations.json" \
    "$DATA_ROOT/logs/autonomous-priorities.json" \
    "$DATA_ROOT/logs/deterministic-mission-state.json" \
    "$DATA_ROOT/logs/deterministic-blockers.jsonl"
}

reset_save() {
  [[ -n "$SOURCE_SAVE" ]] || die "reset requires --source-save"
  [[ -f "$SOURCE_SAVE" ]] || die "source save is missing: $SOURCE_SAVE"
  assert_stopped
  sync_mod
  mkdir -p "$DATA_ROOT/saves/backups"
  if [[ -f "$SAVE_PATH" ]]; then
    local backup="$DATA_ROOT/saves/backups/mod_playground-$(date +%Y%m%d-%H%M%S).zip"
    cp -p "$SAVE_PATH" "$backup"
    echo "backed up isolated deterministic save to $backup"
  fi
  local temporary="$SAVE_PATH.reset.$$"
  cp -p "$SOURCE_SAVE" "$temporary"
  cmp -s "$SOURCE_SAVE" "$temporary" || {
    rm -f "$temporary"
    die "reset copy does not match source save"
  }
  if [[ "$(sha256_file "$SOURCE_SAVE")" != "$(sha256_file "$temporary")" ]]; then
    rm -f "$temporary"
    die "reset SHA-256 does not match source save"
  fi
  mv "$temporary" "$SAVE_PATH"
  write_episode_manifest
  echo "reset isolated deterministic save from $SOURCE_SAVE"
}

port_available() {
  local port="$1"
  ! ss -ltnH "sport = :$port" | grep -q . && ! ss -lunH "sport = :$port" | grep -q .
}

start_server() {
  assert_stopped
  [[ -x "$FACTORIO_BIN" ]] || die "Factorio executable is missing: $FACTORIO_BIN"
  [[ -f "$SAVE_PATH" ]] || die "server is not bootstrapped; run bootstrap first"
  [[ -f "$SECRET_PATH" ]] || die "server RCON secret is missing; run bootstrap first"
  # Fleet lanes are materialized without the normal bootstrap path.  Refresh
  # only lane-local config; write_server_files never touches GUI or repository
  # state, and FLEET_MODE keeps mod synchronization local.
  if (( FLEET_MODE )) || [[ -n "$UPDATE_THREADS" || -n "$CPU_AFFINITY" ]] || (( 10#$NICE_LEVEL > 0 )); then
    write_server_files
  fi
  [[ -f "$CONFIG_PATH" && -f "$SERVER_SETTINGS" ]] || die "server configuration is missing; run bootstrap first"
  # A runtime upgrade must move read-data with the executable, including worlds
  # configured by an older manager. Keep every other server setting intact.
  write_factorio_runtime_config "$CONFIG_PATH" "$READ_DATA" "$DATA_ROOT" "$UPDATE_THREADS"
  if (( 10#$GAME_PORT > 0 )); then
    port_available "$GAME_PORT" || die "game port $GAME_PORT is already in use"
  fi
  if (( 10#$RCON_PORT > 0 )); then
    port_available "$RCON_PORT" || die "RCON port $RCON_PORT is already in use"
  fi
  if (( ! FLEET_MODE )); then
    snapshot_save_to_repository
  fi
  mkdir -p "$DATA_ROOT/logs"
  : > "$DATA_ROOT/factorio-current.log"
  : > "$DATA_ROOT/logs/factorio-console.log"
  mkfifo "$STDIN_PATH"
  # Keep the FIFO open without inheriting dashboard subprocess stderr.  The
  # manager is invoked with captured pipes; an inherited descriptor would keep
  # callers blocked until the keeper is stopped, even after Factorio is ready.
  tail -f /dev/null > "$STDIN_PATH" 2>"$DATA_ROOT/logs/factorio-stdin-keeper.log" &
  echo $! > "$STDIN_KEEPER_PID_PATH"
  local launch=("$FACTORIO_BIN" --config "$CONFIG_PATH" --mod-directory "$MODS_PATH" \
    --start-server "$SAVE_PATH" --server-settings "$SERVER_SETTINGS" \
    --bind "127.0.0.1:$GAME_PORT" --rcon-bind "127.0.0.1:$RCON_PORT" \
    --rcon-password "$(<"$SECRET_PATH")" --console-log "$DATA_ROOT/logs/factorio-console.log")
  if (( FLEET_MODE )); then
    launch+=(--no-log-rotation)
  fi
  if (( 10#$NICE_LEVEL > 0 )); then
    launch=(nice -n "$NICE_LEVEL" "${launch[@]}")
  fi
  if [[ -n "$CPU_AFFINITY" ]]; then
    launch=(taskset -c "$CPU_AFFINITY" "${launch[@]}")
  fi
  setsid "${launch[@]}" \
    >"$DATA_ROOT/logs/factorio-stdout.log" 2>"$DATA_ROOT/logs/factorio-stderr.log" < "$STDIN_PATH" &
  echo $! > "$PID_PATH"
  for _ in $(seq 1 240); do
    grep -q "Starting RCON interface" "$DATA_ROOT/factorio-current.log" 2>/dev/null && break
    if ! server_running; then
      stop_stdin_keeper
      die "server exited; inspect $DATA_ROOT/logs/factorio-stderr.log"
    fi
    sleep 0.5
  done
  if ! grep -q "Starting RCON interface" "$DATA_ROOT/factorio-current.log"; then
    stop_stdin_keeper
    die "server did not open RCON within 120 seconds"
  fi
  local bound_game_port="$GAME_PORT" bound_rcon_port="$RCON_PORT"
  local dynamic_game="false" dynamic_rcon="false"
  if (( 10#$GAME_PORT == 0 )); then
    dynamic_game="true"
    bound_game_port="$(sed -nE 's/.*Hosting game at IP ADDR:\(\{[^:]+:([0-9]+)\}\).*/\1/p' "$DATA_ROOT/factorio-current.log" | head -n 1)"
    [[ "$bound_game_port" =~ ^[0-9]+$ ]] && (( 10#$bound_game_port >= 1 && 10#$bound_game_port <= 65535 )) \
      || { stop_server >/dev/null 2>&1 || true; die "could not parse bound game port from $DATA_ROOT/factorio-current.log"; }
  fi
  if (( 10#$RCON_PORT == 0 )); then
    dynamic_rcon="true"
    bound_rcon_port="$(sed -nE 's/.*Starting RCON interface at IP ADDR:\(\{[^:]+:([0-9]+)\}\).*/\1/p' "$DATA_ROOT/factorio-current.log" | head -n 1)"
    [[ "$bound_rcon_port" =~ ^[0-9]+$ ]] && (( 10#$bound_rcon_port >= 1 && 10#$bound_rcon_port <= 65535 )) \
      || { stop_server >/dev/null 2>&1 || true; die "could not parse bound RCON port from $DATA_ROOT/factorio-current.log"; }
  fi
  cat > "$DATA_ROOT/bound-ports.json" <<EOF
{
  "game_port": $bound_game_port,
  "rcon_port": $bound_rcon_port,
  "requested_game_port": $GAME_PORT,
  "requested_rcon_port": $RCON_PORT,
  "dynamic_game_port": $dynamic_game,
  "dynamic_rcon_port": $dynamic_rcon
}
EOF
  echo "started isolated deterministic server PID $(<"$PID_PATH") game=127.0.0.1:$bound_game_port rcon=127.0.0.1:$bound_rcon_port"
}

stop_server() {
  if ! server_running; then
    rm -f "$PID_PATH"
    stop_stdin_keeper
    echo "isolated deterministic server is already stopped"
    return
  fi
  local pid="$(<"$PID_PATH")"
  kill -INT "$pid"
  for _ in $(seq 1 120); do
    kill -0 "$pid" 2>/dev/null || {
      rm -f "$PID_PATH"
      stop_stdin_keeper
      echo "stopped isolated deterministic server"
      return
    }
    sleep 0.5
  done
  die "server PID $pid did not stop after SIGINT"
}

status_server() {
  if server_running; then
    echo "running isolated deterministic server PID $(<"$PID_PATH") game=127.0.0.1:$GAME_PORT rcon=127.0.0.1:$RCON_PORT root=$DATA_ROOT"
  else
    stop_stdin_keeper
    echo "isolated deterministic server is stopped root=$DATA_ROOT"
  fi
}

case "$ACTION" in
  bootstrap) bootstrap ;;
  deploy)
    [[ -d "$DATA_ROOT" ]] || die "server is not bootstrapped"
    sync_mod
    echo "deployed both project mods to $MODS_PATH and $GUI_MODS_PATH"
  ;;
  deploy-if-required) deploy_if_required ;;
  reset) reset_save ;;
  start) start_server ;;
  stop) stop_server ;;
  status) status_server ;;
esac
