#!/usr/bin/env bash
# Keep the runner's regional EC2 mirror out of this install, including fallbacks.
set -euo pipefail

source_file=$(mktemp /tmp/tavomi-apt-sources.XXXXXX.list)
trap 'rm -f "$source_file"' EXIT
chmod 644 "$source_file"
cat > "$source_file" <<'SOURCES'
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble main universe
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu noble-updates main universe
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://security.ubuntu.com/ubuntu noble-security main universe
SOURCES

apt_options=(
  -o "Dir::Etc::sourcelist=$source_file"
  -o 'Dir::Etc::sourceparts=-'
  -o 'Acquire::Retries=5'
  -o 'Acquire::http::Timeout=30'
  -o 'Acquire::https::Timeout=30'
)
sudo apt-get "${apt_options[@]}" -o APT::Update::Error-Mode=any update -qq
sudo apt-get "${apt_options[@]}" install -y --no-install-recommends \
  antiword tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tam

# Missing language packs must fail CI rather than silently reduce OCR coverage.
command -v antiword >/dev/null
tesseract --list-langs > /tmp/tavomi-ocr-languages.txt
for language in eng hin tam; do
  grep -qx "$language" /tmp/tavomi-ocr-languages.txt
done
