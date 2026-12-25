#!/bin/bash
# Keep the compiler and its standard library together, inside this checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -sm) == 'Darwin arm64' ]] || { echo "Use a native Apple Silicon terminal" >&2; exit 1; }
xcrun --find clang
version=0.0.22
asset=blood-$version-macos-arm64.tar.gz
sha=c25990eff1787df0a1be04a66173f5f46c32d0c9c90766ec3b28a70d6f17d5c4
mkdir -p .tools build
work=$(mktemp -d "$PWD/.tools/blood.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
curl -fLsS --proto '=https' --proto-redir '=https' --retry 2 -o "$work/$asset" \
  "https://github.com/anomalyco/blood/releases/download/v$version/$asset"
(cd "$work"; printf '%s  %s\n' "$sha" "$asset" | shasum -a 256 -c -; tar -xzf "$asset")
"$work/blood" --version
"$work/blood" build -o build/gibiane-blood
build/gibiane-blood --version
