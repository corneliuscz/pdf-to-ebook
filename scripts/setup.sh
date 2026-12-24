#!/usr/bin/env bash
# Portable tools for pdf-to-ebook in %LOCALAPPDATA%\pdf-to-ebook-tools. Nothing is installed system-wide.
#   setup.sh --mobi      EPUB and MOBI (needs Calibre)
#   setup.sh --no-mobi   EPUB only; run again with --mobi to add it later
# Java 11+ and Calibre already on the computer are used and not downloaded. Safe to run again: fetches only what is missing.
set -e
H="$(cd "$(dirname "$0")" && pwd)"; T="${PDF_EBOOK_TOOLS:-$(cygpath -m "$LOCALAPPDATA")/pdf-to-ebook-tools}"; export PDF_EBOOK_TOOLS="$T"
have() { python "$(cygpath -m "$H/tools.py")" "$1" >/dev/null; }
case "${1:-}" in --mobi) M=1;; --no-mobi) M=0;; "") M=;; *) echo "usage: setup.sh --mobi | --no-mobi"; exit 2;; esac
B=170; if have java; then J=0; else J=150; fi
if have calibre; then CAL=0; [ "$M" = 0 ] || M=1; else CAL=945; fi
if [ -z "$M" ]; then
  Q="Convert to MOBI (Kindle) too?
  yes: Calibre is installed as well, about $((B + J + CAL)) MB in total
  no:  EPUB only, about $((B + J)) MB in total"
  if [ -t 0 ]; then echo "$Q"; read -r -p "[y/N] " a; case "$a" in [yYaA]*) M=1;; *) M=0;; esac
  else echo "$Q"; echo "Ask the user, then run setup.sh with --mobi or --no-mobi."; exit 2; fi
fi
mkdir -p "$T"; cd "$T"
if [ ! -x venv/Scripts/python.exe ]; then
  python -m venv venv
  # --no-deps: PyMuPDF would pull in 140 MB for page layout recognition, which we do not use
  venv/Scripts/python.exe -m pip -q install --no-deps pymupdf pillow mobi loguru colorama win32-setctime standard-imghdr
fi
if ! have epubcheck; then
  curl -fsSLo ec.zip https://github.com/w3c/epubcheck/releases/download/v5.2.1/epubcheck-5.2.1.zip
  echo "0532f6291faa2bb729dd253f958868a2a57dbd2c32f881a97c7c980c5940309e  ec.zip" | sha256sum -c -
  unzip -q ec.zip; rm ec.zip
fi
if ! have java; then
  curl -fsSLo jre.zip https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jre/hotspot/normal/eclipse
  unzip -q jre.zip; rm jre.zip
fi
if [ "$M" = 1 ] && ! have calibre; then
  curl -fsSLo calibre.msi https://calibre-ebook.com/dist/win64
  # unpack only a package signed by calibre's author
  pwsh -NoProfile -Command '$s=Get-AuthenticodeSignature calibre.msi; if($s.Status -ne "Valid" -or $s.SignerCertificate.Subject -notmatch "Kovid Goyal"){Write-Error "bad signature"; exit 1}'
  MSYS_NO_PATHCONV=1 msiexec.exe /a "$(cygpath -w "$PWD/calibre.msi")" /qn "TARGETDIR=$(cygpath -w "$PWD/cal")"
  [ -f cal/PFiles64/Calibre2/ebook-convert.exe ] && rm calibre.msi
fi
echo "tools ready: $T"; python "$(cygpath -m "$H/tools.py")"
