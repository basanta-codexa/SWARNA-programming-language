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

install_dir="${SWARNA_INSTALL_DIR:-$HOME/.local/bin}"
mkdir -p "$install_dir"

url="https://github.com/$REPO/releases/download/$version/$asset"
info "downloading $asset $version"
curl -fL --progress-bar "$url" -o "$install_dir/$BINARY"
chmod +x "$install_dir/$BINARY"

info "installed $install_dir/$BINARY"
case ":$PATH:" in
    *":$install_dir:"*) ;;
    *) info "add it to your PATH: export PATH=\"$install_dir:\$PATH\"" ;;
esac

"$install_dir/$BINARY" --version
