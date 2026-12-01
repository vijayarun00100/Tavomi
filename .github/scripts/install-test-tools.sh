#!/usr/bin/env bash
# Install the OCR and document tools from the first Ubuntu mirror that works, so
# one unreachable mirror cannot stall or fail CI. Packages stay signature-checked
# against Ubuntu's archive key whichever mirror serves them.
set -euo pipefail

mirrors=(
  https://azure.archive.ubuntu.com/ubuntu
  https://mirrors.edge.kernel.org/ubuntu
  https://archive.ubuntu.com/ubuntu
)
suites=(noble noble-updates noble-security)
packages=(antiword tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tam)

source_file=$(mktemp /tmp/tavomi-apt-sources.XXXXXX.list)
trap 'rm -f "$source_file"' EXIT
chmod 644 "$source_file"

apt_options=(
  -o "Dir::Etc::sourcelist=$source_file"
  -o 'Dir::Etc::sourceparts=-'
  -o 'Acquire::Retries=1'
  -o 'Acquire::http::Timeout=15'
  -o 'Acquire::https::Timeout=15'
  -o 'DPkg::Lock::Timeout=60'
)

reachable() {
  local suite
  for suite in "${suites[@]}"; do
    curl -fsSL --connect-timeout 5 --max-time 15 -o /dev/null "$1/dists/$suite/InRelease" || return 1
  done
}

# Only the download is time-limited: interrupting dpkg could leave packages half installed.
install_from() {
  local suite
  for suite in "${suites[@]}"; do
    echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] $1 $suite main universe"
  done > "$source_file"
  sudo timeout 120 apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update -qq &&
    sudo timeout 180 apt-get "${apt_options[@]}" install -y --no-install-recommends --download-only "${packages[@]}" &&
    sudo apt-get "${apt_options[@]}" install -y --no-install-recommends "${packages[@]}"
}

installed=
for mirror in "${mirrors[@]}"; do
  echo "Trying $mirror"
  if reachable "$mirror" && install_from "$mirror"; then
    installed=1
    break
  fi
  echo "::warning::Could not install from $mirror"
done
if [ -z "$installed" ]; then
  echo "::error::No Ubuntu mirror could provide the OCR and document tools"
  exit 1
fi

# Missing language packs must fail CI rather than silently reduce OCR coverage.
command -v antiword >/dev/null
tesseract --list-langs > /tmp/tavomi-ocr-languages.txt
for language in eng hin tam; do
  grep -qx "$language" /tmp/tavomi-ocr-languages.txt
done
