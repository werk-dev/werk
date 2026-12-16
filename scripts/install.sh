#!/usr/bin/env bash
# Install or remove Werk for Codex, Antigravity, and Grok Build.
# Links `ws` into ~/.local/bin/ws and wires each selected harness cleanly.
# Never overwrites a regular file; only creates or updates symlinks it owns.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PLUGIN_DIR="$REPO_ROOT/plugins/werk"
BIN_DIR="${WERK_BIN_DIR:-$HOME/.local/bin}"

DRY_RUN=false
UNINSTALL=false
HARNESSES=()

usage() {
  cat <<'EOF'
Usage: scripts/install.sh [--codex] [--antigravity] [--grok] [--all] [--dry-run] [--uninstall]

Options:
  --codex        Install Werk skills, reviewer agent, and hooks for Codex
  --antigravity  Install Werk native plugin into ~/.gemini/config/plugins/werk
  --grok         Install Werk plugin into ~/.grok/plugins/werk
  --all          Install for Codex, Antigravity, and Grok Build
  --dry-run      Show planned actions without changing files
  --uninstall    Remove symlinks created by this installer
  -h, --help     Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --codex) HARNESSES+=("codex") ;;
    --antigravity) HARNESSES+=("antigravity") ;;
    --grok) HARNESSES+=("grok") ;;
    --all) HARNESSES=("codex" "antigravity" "grok") ;;
    --dry-run) DRY_RUN=true ;;
    --uninstall) UNINSTALL=true ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [[ ${#HARNESSES[@]} -eq 0 ]]; then
  HARNESSES=("codex" "antigravity" "grok")
fi

link_path() {
  local src="$1"
  local dst="$2"
  if [[ -e "$dst" && ! -L "$dst" ]]; then
    echo "skip (exists, not a symlink): $dst" >&2
    return 0
  fi
  if $DRY_RUN; then
    echo "would link: $dst -> $src"
    return 0
  fi
  mkdir -p "$(dirname "$dst")"
  ln -sfn "$src" "$dst"
  echo "linked: $dst -> $src"
}

unlink_path() {
  local dst="$1"
  if [[ ! -L "$dst" ]]; then
    return 0
  fi
  if $DRY_RUN; then
    echo "would remove: $dst"
    return 0
  fi
  rm -f "$dst"
  echo "removed: $dst"
}

install_ws_bin() {
  if $UNINSTALL; then
    unlink_path "$BIN_DIR/ws"
  else
    link_path "$PLUGIN_DIR/bin/ws" "$BIN_DIR/ws"
  fi
}

handle_codex() {
  local skills_root="${CODEX_SKILLS_DIR:-$HOME/.agents/skills}"
  local agents_root="${CODEX_HOME:-$HOME/.codex}/agents"
  local hooks_dst="${CODEX_HOME:-$HOME/.codex}/werk-hooks.json"
  local skill_dir name
  for skill_dir in "$PLUGIN_DIR"/skills/*/; do
    name="$(basename "$skill_dir")"
    if $UNINSTALL; then
      unlink_path "$skills_root/werk-$name"
    else
      link_path "${skill_dir%/}" "$skills_root/werk-$name"
    fi
  done
  if $UNINSTALL; then
    unlink_path "$agents_root/werk-reviewer.toml"
    unlink_path "$hooks_dst"
  else
    link_path "$PLUGIN_DIR/agents/reviewer.toml" "$agents_root/werk-reviewer.toml"
    link_path "$PLUGIN_DIR/hooks/hooks-codex.json" "$hooks_dst"
  fi
}

handle_antigravity() {
  local plugin_dst="${ANTIGRAVITY_CONFIG_DIR:-$HOME/.gemini/config}/plugins/werk"
  if $UNINSTALL; then
    unlink_path "$plugin_dst"
  else
    link_path "$PLUGIN_DIR" "$plugin_dst"
  fi
}

handle_grok() {
  local plugin_dst="${GROK_HOME:-$HOME/.grok}/plugins/werk"
  if $UNINSTALL; then
    unlink_path "$plugin_dst"
  else
    link_path "$PLUGIN_DIR" "$plugin_dst"
  fi
}

install_ws_bin

for harness in "${HARNESSES[@]}"; do
  case "$harness" in
    codex) handle_codex ;;
    antigravity) handle_antigravity ;;
    grok) handle_grok ;;
  esac
done

if ! $UNINSTALL && ! $DRY_RUN; then
  case ":${PATH:-}:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Note: add $BIN_DIR to your PATH so ws is available in every shell." ;;
  esac
fi
