#!/bin/sh
# Install the latest SWARNA standalone binary on Linux or macOS (Intel or Apple Silicon).
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/basanta-codexa/SWARNA-programming-language/main/install.sh | sh
#
# Environment variables:
#   SWARNA_VERSION      install a specific tag, for example v0.4.0
#   SWARNA_INSTALL_DIR  install somewhere other than ~/.local/bin
set -eu

REPO="basanta-codexa/SWARNA-programming-language"
BINARY="swarna"

info() { printf '%s\n' "$*"; }
fail() { printf 'error: %s\n' "$*" >&2; exit 1; }

need() {
    command -v "$1" >/dev/null 2>&1 || fail "required command not found: $1"
}

need uname
need curl
need awk
need mktemp

os=$(uname -s)
arch=$(uname -m)

case "$os" in
    Linux) platform="linux" ;;
    Darwin) platform="macos" ;;
    *) fail "unsupported operating system: $os (use pip install swarna instead)" ;;
esac

case "$arch" in
    x86_64|amd64)
        if [ "$platform" = "linux" ]; then
            asset="swarna-linux-x86_64"
        else
            asset="swarna-macos-x86_64"
        fi
        ;;
    arm64|aarch64)
        [ "$platform" = "macos" ] || fail "no prebuilt binary for $os $arch yet (use pip install swarna instead)"
        asset="swarna-macos-arm64"
        ;;
    *)
        fail "unsupported architecture: $arch"
        ;;
esac

version="${SWARNA_VERSION:-}"
if [ -z "$version" ]; then
    version=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
        | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1)
    [ -n "$version" ] || fail "could not determine the latest release (set SWARNA_VERSION to choose one)"
fi

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        fail "required command not found: sha256sum or shasum"
    fi
}

install_dir="${SWARNA_INSTALL_DIR:-$HOME/.local/bin}"
tmp_dir=$(mktemp -d "${TMPDIR:-/tmp}/swarna-install.XXXXXX")
cleanup() {
    rm -rf "$tmp_dir"
}
trap cleanup 0
trap 'exit 1' 1 2 15

url="https://github.com/$REPO/releases/download/$version/$asset"
checksums_url="https://github.com/$REPO/releases/download/$version/SHA256SUMS"

info "downloading $asset $version"
curl -fL --progress-bar "$url" -o "$tmp_dir/$asset"
info "downloading SHA256SUMS $version"
curl -fsSL "$checksums_url" -o "$tmp_dir/SHA256SUMS"

expected=$(awk -v target="$asset" '
    {
        name = $2
        sub(/^\*/, "", name)
        if (name == target) {
            print $1
            exit
        }
    }
' "$tmp_dir/SHA256SUMS")
[ -n "$expected" ] || fail "SHA256SUMS does not list $asset"

actual=$(sha256_file "$tmp_dir/$asset")
if [ "$actual" != "$expected" ]; then
    fail "checksum verification failed for $asset (expected $expected, got $actual)"
fi

mkdir -p "$install_dir"
mv "$tmp_dir/$asset" "$install_dir/$BINARY"
chmod +x "$install_dir/$BINARY"

info "installed $install_dir/$BINARY"
case ":$PATH:" in
    *":$install_dir:"*) ;;
    *) info "add it to your PATH: export PATH=\"$install_dir:\$PATH\"" ;;
esac

"$install_dir/$BINARY" --version
