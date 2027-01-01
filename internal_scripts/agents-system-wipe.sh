#!/usr/bin/env bash
# Wipe an Agents System installation down to bare ground; optionally install it again.
#
# Internal only (never published to /usr/local/bin). Run from the checkout as root:
#   sudo internal_scripts/agents-system-wipe.sh --yes [--install] [--agent NAME]... [--dry-run] [-v]
#
# Flags:
#   --yes          required; without it nothing is changed
#   --install      after wiping, run a fresh install/install.sh --yes from this checkout
#   --agent NAME   repeatable; remove this agent too and, with --install, install it again
#                  from agents/NAME of this checkout (as the invoking user, via asystem)
#   --dry-run      print the commands instead of running them
#   -v, --verbose  pass --verbose / -v to the installers
#   -h, --help     show this help
#
# Removed agents: every agent in the registry (INSTALLED_AGENTS_LIST_PATH), every
# account whose login shell is agents-shell, and every --agent NAME. For each: its
# processes, its sudoers rule (/etc/sudoers.d/agents-system-NAME), the Linux account
# with its home (userdel -r), its OpenClaw agent and agents-shell MCP server, and
# leftover <home>.stale-* directories. The account goes first: OpenClaw then finds
# no workspace to move and completes the deletion instead of leaving it pending.
#
# Also removed: agents-system*.service units, INSTALL_DIR, APP_CONFIG_DIR,
# IPC_OFFICE_DIR and DATA_OFFICE_DIR (rights, bans, keys and passwords of both
# offices), APP_DATA_DIR, APP_RUNTIME_DIR, SYSTEM_SHELL_RUNTIME_DIR,
# SYSTEM_SERVICES_RUNTIME_DIR, /etc/tmpfiles.d/agents-system.conf, the installer's journals
# (/var/lib/agents-system-installer), /dev/shm/agents-system, the SERVICES_ACCOUNT account,
# wrappers in /usr/local/bin that point into INSTALL_DIR, the agents-shell client
# with its /etc/shells entry, the agents-shell MCP adapter, the agents-services
# client and the old OpenClaw
# plugin directory.
#
# Never touched: root, the gateway user, USER_SYSTEM and its repositories, OpenClaw
# agents that this installation did not install (huggin, sindri, ...), Docker data, backups in /var/backups.
set -euo pipefail

SCRIPT_PATH="$(readlink -f -- "${BASH_SOURCE[0]}")"
REPOSITORY_ROOT="$(CDPATH= cd -- "$(dirname -- "$SCRIPT_PATH")/.." && pwd -P)"
APP_ENV_PATH="/etc/agents-system/app_env.json"
COMMANDS_DIR="/usr/local/bin"
SHELLS_FILE="/etc/shells"
SHELL_CLIENT_MARKER="agents-shell: login shell of agent accounts"
MCP_ADAPTER_MARKER="agents-shell-mcp: MCP adapter of agent accounts"
SERVICES_CLIENT_MARKER="agents-services: the services of the house for agent accounts"
SUDOERS_DIR="/etc/sudoers.d"

confirmed=false
install_after=false
dry_run=false
verbose=false
requested_agents=()

usage() {
    sed -n '2,32p' "$SCRIPT_PATH" | sed 's/^# \{0,1\}//'
}

while (($#)); do
    case "$1" in
        --yes) confirmed=true ;;
        --install) install_after=true ;;
        --agent)
            [[ $# -ge 2 ]] || { echo "--agent wymaga nazwy" >&2; exit 2; }
            requested_agents+=("$2"); shift ;;
        --dry-run) dry_run=true ;;
        -v|--verbose) verbose=true ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Nieznana opcja: $1 (zobacz --help)" >&2; exit 2 ;;
    esac
    shift
done

if [[ $confirmed != true ]]; then
    echo "Bez --yes nic nie jest zmieniane. Zobacz --help." >&2
    exit 2
fi
if [[ $dry_run != true && $EUID -ne 0 ]]; then
    echo "Uruchom jako root: sudo $0 ..." >&2
    exit 1
fi

GATEWAY_USER="${SUDO_USER:-adam}"

# Run a command, or only print it with --dry-run. A failing step does not stop the wipe.
run() {
    echo "+ $*"
    [[ $dry_run == true ]] && return 0
    "$@" || echo "  (krok zakończony kodem $?, kontynuuję)" >&2
}

# Values from the installed app_env.json, with the installer defaults as fallback.
env_value() {
    local name="$1" default="$2" value=""
    if [[ -r $APP_ENV_PATH ]]; then
        value="$(python3 -I - "$APP_ENV_PATH" "$name" <<'PY'
import json, sys
document = json.load(open(sys.argv[1], encoding="utf-8"))
entries = document.get("variables", document) if isinstance(document, dict) else document
if isinstance(entries, dict):
    entries = [{"name": key, "value": value} for key, value in entries.items()]
for entry in entries:
    if isinstance(entry, dict) and entry.get("name") == sys.argv[2] and isinstance(entry.get("value"), str):
        print(entry["value"])
        break
PY
)" || value=""
    fi
    echo "${value:-$default}"
}

# Refuse anything that is not an absolute path at least two levels deep.
safe_path() {
    local path="$1"
    [[ $path == /* && $path != *..* && $(tr -cd '/' <<<"${path%/}" | wc -c) -ge 2 ]]
}

INSTALL_DIR="$(env_value INSTALL_DIR /opt/agents-system)"
APP_CONFIG_DIR="$(env_value APP_CONFIG_DIR /etc/agents-system)"
APP_DATA_DIR="$(env_value APP_DATA_DIR /var/lib/agents-system)"
APP_RUNTIME_DIR="$(env_value APP_RUNTIME_DIR /run/agents-system)"
SHELL_RUNTIME_DIR="$(env_value SYSTEM_SHELL_RUNTIME_DIR "${APP_RUNTIME_DIR}-shell")"
SERVICES_RUNTIME_DIR="$(env_value SYSTEM_SERVICES_RUNTIME_DIR "${APP_RUNTIME_DIR}-services")"
IPC_OFFICE_DIR="$(env_value IPC_OFFICE_DIR "${APP_CONFIG_DIR}-ipc")"
DATA_OFFICE_DIR="$(env_value DATA_OFFICE_DIR "${APP_CONFIG_DIR}-data-office")"
SERVICES_ACCOUNT="$(env_value SERVICES_ACCOUNT agents-services)"
AGENTS_SERVICES_PATH="$(env_value AGENTS_SERVICES_PATH /usr/local/bin/agents-services)"
AGENTS_LIST="$(env_value INSTALLED_AGENTS_LIST_PATH "$APP_DATA_DIR/agents_list.json")"
AGENTS_SHELL_PATH="$(env_value AGENTS_SHELL_PATH /usr/local/bin/agents-shell)"
AGENTS_SHELL_MCP_PATH="$(env_value AGENTS_SHELL_MCP_PATH /usr/local/bin/agents-shell-mcp)"
USER_SYSTEM="$(env_value USER_SYSTEM user-system)"
USER_SYSTEM_HOME="$(env_value USER_SYSTEM_HOME "/home/$USER_SYSTEM")"

# Agents to remove: registry + accounts with the agents-shell login shell + --agent.
agents=()
if [[ -r $AGENTS_LIST ]]; then
    mapfile -t registered < <(python3 -I -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))))' "$AGENTS_LIST" 2>/dev/null || true)
    agents+=("${registered[@]}")
fi
mapfile -t shell_accounts < <(getent passwd | awk -F: -v shell="$AGENTS_SHELL_PATH" '$7 == shell {print $1}')
agents+=("${shell_accounts[@]}" "${requested_agents[@]}")
mapfile -t agents < <(printf '%s\n' "${agents[@]}" | sed '/^$/d' | sort -u)

protected=(root "$GATEWAY_USER" "$USER_SYSTEM" "$SERVICES_ACCOUNT")
for agent in "${agents[@]}"; do
    if [[ ! $agent =~ ^[a-z_][a-z0-9_-]*$ ]] || printf '%s\n' "${protected[@]}" | grep -qxF -- "$agent"; then
        echo "Odmawiam usunięcia konta: $agent" >&2
        exit 1
    fi
done

echo "Agenci do usunięcia: ${agents[*]:-(brak)}"
echo "Instalacja: $INSTALL_DIR, konfiguracja: $APP_CONFIG_DIR, dane: $APP_DATA_DIR"

# 1. Services first, so nothing recreates sockets or files while wiping.
# Also services that still run after somebody deleted their unit files.
mapfile -t units < <({ systemctl list-unit-files 'agents-system*.service' --no-legend --plain
                       systemctl list-units 'agents-system*.service' --all --no-legend --plain; } 2>/dev/null | awk '{print $1}' | sort -u)
if ((${#units[@]})); then
    run systemctl stop "${units[@]}"
fi
for unit in /etc/systemd/system/agents-system*.service /etc/systemd/system/*.wants/agents-system*.service /etc/tmpfiles.d/agents-system.conf; do
    [[ -e $unit || -L $unit ]] && run rm -f -- "$unit"
done
run systemctl daemon-reload

# 2. Agents: account (with home) before the OpenClaw agent.
for agent in "${agents[@]}"; do
    home="$(getent passwd "$agent" | cut -d: -f6 || true)"
    [[ -e $SUDOERS_DIR/agents-system-$agent ]] && run rm -f -- "$SUDOERS_DIR/agents-system-$agent"
    if [[ -n $home ]]; then
        run pkill -KILL -u "$agent"
        run userdel -r -- "$agent"
    fi
    run runuser -u "$GATEWAY_USER" -- /bin/bash -ilc 'exec "$@"' bash openclaw agents delete "$agent" --force --json
    run runuser -u "$GATEWAY_USER" -- /bin/bash -ilc 'exec "$@"' bash openclaw mcp unset "agents-shell-$agent"
    for stale in "${home:-/home/$agent}".stale-*; do
        [[ -d $stale ]] && safe_path "$stale" && run rm -rf -- "$stale"
    done
done

# 3. Application directories.
for directory in "$INSTALL_DIR" "$APP_CONFIG_DIR" "$IPC_OFFICE_DIR" "$DATA_OFFICE_DIR" "$APP_DATA_DIR" "$APP_RUNTIME_DIR" \
                 "$SHELL_RUNTIME_DIR" "$SERVICES_RUNTIME_DIR" /var/lib/agents-system-installer \
                 /dev/shm/agents-system "$USER_SYSTEM_HOME/.agents/openclaw_plugins"; do
    if [[ -e $directory ]] && safe_path "$directory"; then
        run rm -rf -- "$directory"
    fi
done

# 4. Published commands: only links into the installation and our own shell client.
for command in "$COMMANDS_DIR"/*; do
    if [[ -L $command && $(readlink -- "$command") == "$INSTALL_DIR"/* ]]; then
        run rm -f -- "$command"
    fi
done
if [[ -f $AGENTS_SHELL_PATH ]] && grep -qF "$SHELL_CLIENT_MARKER" "$AGENTS_SHELL_PATH"; then
    run rm -f -- "$AGENTS_SHELL_PATH"
fi
if [[ -f $AGENTS_SHELL_MCP_PATH ]] && grep -qF "$MCP_ADAPTER_MARKER" "$AGENTS_SHELL_MCP_PATH"; then
    run rm -f -- "$AGENTS_SHELL_MCP_PATH"
fi
if [[ -f $AGENTS_SERVICES_PATH ]] && grep -qF "$SERVICES_CLIENT_MARKER" "$AGENTS_SERVICES_PATH"; then
    run rm -f -- "$AGENTS_SERVICES_PATH"
fi
# Only the account the installer makes: a system one nobody logs in to.
if [[ $(getent passwd "$SERVICES_ACCOUNT" | cut -d: -f6,7) == /nonexistent:/usr/sbin/nologin ]]; then
    run userdel -- "$SERVICES_ACCOUNT"
fi
if grep -qxF -- "$AGENTS_SHELL_PATH" "$SHELLS_FILE"; then
    run sed -i "\\#^${AGENTS_SHELL_PATH}\$#d" "$SHELLS_FILE"
fi

echo "Wyczyszczone."

# 5. Optional fresh install from this checkout.
if [[ $install_after == true ]]; then
    install_flags=(--yes)
    [[ $verbose == true ]] && install_flags+=(--verbose)
    run "$REPOSITORY_ROOT/install/install.sh" "${install_flags[@]}"
    for agent in "${requested_agents[@]}"; do
        source_dir="$REPOSITORY_ROOT/agents/$agent"
        if [[ ! -d $source_dir ]]; then
            echo "Brak $source_dir; pomijam instalację agenta $agent" >&2
            continue
        fi
        agent_flags=(-p "$source_dir" -n "$agent")
        [[ $verbose == true ]] && agent_flags+=(-v)
        run runuser -u "$GATEWAY_USER" -- "$COMMANDS_DIR/asystem" agents_manager install "${agent_flags[@]}"
    done
fi
