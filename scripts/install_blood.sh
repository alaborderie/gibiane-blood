#!/usr/bin/env bash
# Installs the pinned anomalyco/blood release user-locally. Safe to re-run.
# BLOOD_TARBALL=<file> uses an already downloaded archive (still checksummed).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
pin="$root/toolchain/blood-pin.json"
field() { sed -n "s/^ *\"$1\": \"\(.*\)\".*/\1/p" "$pin"; }

repo="$(field repository)" version="$(field version)" tag="$(field tag)"
asset="$(field asset)" sha="$(field sha256)"
base="${BLOOD_TOOLCHAIN_DIR:-$HOME/.local/share/blood-toolchain}"
bin="${BLOOD_BIN_DIR:-$HOME/.local/bin}"
dest="$base/$version"

[[ "$(uname -sm)" == "Linux x86_64" ]] || { echo "pin covers Linux x86_64 only" >&2; exit 1; }
mkdir -p "$base" "$bin"
exec 9>"$base/.lock"
flock 9

if [[ "$(cat "$dest/.sha256" 2>/dev/null || true)" != "$sha" ]]; then
  work="$(mktemp -d "$base/.install.XXXXXX")"
  trap 'rm -rf "$work"' EXIT
  archive="${BLOOD_TARBALL:-$work/$asset}"
  [[ -n "${BLOOD_TARBALL:-}" ]] || curl -fsSL -o "$archive" "$repo/releases/download/$tag/$asset"
  echo "$sha  $archive" | sha256sum -c --quiet -
  mkdir "$work/tree"
  tar -xzf "$archive" -C "$work/tree"
  echo "$sha" > "$work/tree/.sha256"
  rm -rf "$dest"
  mv "$work/tree" "$dest"
fi

if [[ -e "$bin/blood" && ! -L "$bin/blood" ]]; then
  echo "$bin/blood exists and is not a symlink; refusing to replace it" >&2
  exit 1
fi
ln -sfn "$dest/blood" "$bin/blood"
"$bin/blood" --version
