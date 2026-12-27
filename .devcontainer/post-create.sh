#!/bin/bash
set -euo pipefail

mkdir -p /home/vscode/.gemini/antigravity-cli
sudo chown -R vscode:vscode /home/vscode/.gemini

# ---------- Antigravity CLI (agy) ----------
# Install the agy binary (idempotent — skips if already up to date)
curl -fsSL https://antigravity.google/cli/install.sh | bash

# Ensure ~/.local/bin is on PATH for interactive shells
# shellcheck disable=SC2016
AGY_PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'
grep -qF "$AGY_PATH_LINE" ~/.bashrc 2>/dev/null || echo "$AGY_PATH_LINE" >> ~/.bashrc
grep -qF "$AGY_PATH_LINE" ~/.zshrc  2>/dev/null || echo "$AGY_PATH_LINE" >> ~/.zshrc

# Add alias for auto-approved agy execution
AGY_YOLO_ALIAS="alias agy-yolo='agy --dangerously-skip-permissions'"
grep -qF "$AGY_YOLO_ALIAS" ~/.bashrc 2>/dev/null || echo "$AGY_YOLO_ALIAS" >> ~/.bashrc
grep -qF "$AGY_YOLO_ALIAS" ~/.zshrc  2>/dev/null || echo "$AGY_YOLO_ALIAS" >> ~/.zshrc
