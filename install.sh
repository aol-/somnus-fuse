#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/somnus-fuse-app"
BIN_DIR="$HOME/.local/bin"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$SHARE_DIR" "$BIN_DIR" "$UNIT_DIR"
rm -rf "$SHARE_DIR/somnus_fuse"
cp -r "$REPO_DIR/somnus_fuse" "$SHARE_DIR/somnus_fuse"
install -Dm755 "$REPO_DIR/somnus-fuse" "$SHARE_DIR/somnus-fuse"
ln -sf "$SHARE_DIR/somnus-fuse" "$BIN_DIR/somnus-fuse"

LATEST_APK="$(ls -1t "$REPO_DIR"/dist/somnus-fuse-v*.apk 2>/dev/null | head -n 1 || true)"
if [ -n "$LATEST_APK" ] && [ -f "$LATEST_APK" ]; then
    install -Dm644 "$LATEST_APK" "$SHARE_DIR/somnus-fuse.apk"
fi

install -Dm644 "$REPO_DIR/systemd/somnus-fuse.service" "$UNIT_DIR/somnus-fuse.service"
systemctl --user daemon-reload
systemctl --user enable somnus-fuse.service
systemctl --user restart somnus-fuse.service

"$BIN_DIR/somnus-fuse" backfill --days 45 || true
"$BIN_DIR/somnus-fuse" status
