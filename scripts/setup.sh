#!/usr/bin/env bash
# Portable tools for pdf-to-ebook. Nothing is installed system-wide. They go to %LOCALAPPDATA%\pdf-to-ebook-tools on Windows,
# ~/.local/share/pdf-to-ebook-tools on macOS and Linux, or to $PDF_EBOOK_TOOLS.
#   setup.sh --mobi      EPUB and MOBI (needs Calibre)
#   setup.sh --no-mobi   EPUB only; run again with --mobi to add it later
# Java 11+ and Calibre already on the computer are used and not downloaded; on macOS Calibre is never downloaded.
# Safe to run again: fetches only what is missing.
set -e
H="$(cd "$(dirname "$0")" && pwd)"
case "$(uname -s)" in
  Darwin) OS=mac;;
  Linux)  OS=linux;;
  *)      OS=windows;;
esac
if [ $OS = windows ]; then T="${PDF_EBOOK_TOOLS:-$(cygpath -m "$LOCALAPPDATA")/pdf-to-ebook-tools}"; TOOLS="$(cygpath -m "$H/tools.py")"; PY=python; VPY=venv/Scripts/python.exe
else T="${PDF_EBOOK_TOOLS:-$HOME/.local/share/pdf-to-ebook-tools}"; TOOLS="$H/tools.py"; PY=python3; VPY=venv/bin/python; fi
export PDF_EBOOK_TOOLS="$T"
have() { "$PY" "$TOOLS" "$1" >/dev/null; }
sha() { if command -v sha256sum >/dev/null; then sha256sum -c -; else shasum -a 256 -c -; fi; }      # older macOS has only shasum
case "${1:-}" in --mobi) M=1;; --no-mobi) M=0;; "") M=;; *) echo "usage: setup.sh --mobi | --no-mobi"; exit 2;; esac
B=170; if have java; then J=0; else J=150; fi
if have calibre; then CAL=0; [ "$M" = 0 ] || M=1; else CAL=945; fi
GET="Calibre is not installed. Get it from https://calibre-ebook.com/download_osx and drag it to Applications (~/Applications works
without an administrator), or run: brew install --cask calibre"
if [ -z "$M" ]; then
  Q="Convert to MOBI (Kindle) too?
  yes: Calibre is installed as well, about $((B + J + CAL)) MB in total
  no:  EPUB only, about $((B + J)) MB in total"
  if [ $OS = mac ] && [ $CAL != 0 ]; then Q="Convert to MOBI (Kindle) too? About $((B + J)) MB in total either way, but for MOBI the user must install Calibre first.
$GET"; fi
  if [ -t 0 ]; then echo "$Q"; read -r -p "[y/N] " a; case "$a" in [yYaA]*) M=1;; *) M=0;; esac
  else echo "$Q"; echo "Ask the user, then run setup.sh with --mobi or --no-mobi."; exit 2; fi
fi
mkdir -p "$T"; cd "$T"
if [ ! -x $VPY ]; then
  "$PY" -m venv venv || { [ $OS = windows ] || { rm -rf venv; echo "python3 cannot make a virtual environment; on Debian and Ubuntu install the package python3-venv"; }; exit 1; }
  # --no-deps: PyMuPDF would pull in 140 MB for page layout recognition, which we do not use
  $VPY -m pip -q install --no-deps pymupdf pillow mobi loguru $([ $OS != windows ] || echo colorama win32-setctime) standard-imghdr || { [ $OS = windows ] || rm -rf venv; exit 1; }
fi
# formulas (added later: also for tools set up before)
$VPY -c 'import latex2mathml' 2>/dev/null || $VPY -m pip -q install --no-deps latex2mathml
if ! have epubcheck; then
  curl -fsSLo ec.zip https://github.com/w3c/epubcheck/releases/download/v5.2.1/epubcheck-5.2.1.zip
  echo "0532f6291faa2bb729dd253f958868a2a57dbd2c32f881a97c7c980c5940309e  ec.zip" | sha
  unzip -q ec.zip; rm ec.zip
fi
if ! have java; then
  if [ $OS = windows ]; then
    curl -fsSLo jre.zip https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jre/hotspot/normal/eclipse
    unzip -q jre.zip; rm jre.zip
  else
    case "$(uname -m)" in x86_64) A=x64;; arm64|aarch64) A=aarch64;; *) echo "no portable Java for $(uname -m): install Java 11 or newer and run this again"; exit 1;; esac
    U="$(curl -fsS -o /dev/null -w '%{redirect_url}' "https://api.adoptium.net/v3/binary/latest/21/ga/$OS/$A/jre/hotspot/normal/eclipse")"
    curl -fsSLo jre.tgz "$U"; S="$(curl -fsSL "$U.sha256.txt")"; echo "${S%% *}  jre.tgz" | sha
    tar xzf jre.tgz; rm jre.tgz
  fi
fi
if [ "$M" = 1 ] && ! have calibre; then
  if [ $OS = mac ]; then echo "$GET"; echo "Everything else is ready. Run setup.sh --mobi again once Calibre is there."; exit 1; fi
  if [ $OS = linux ]; then
    # calibre's own installer: checks the SHA-512 of the package; "isolated" keeps everything in install_dir
    curl -fsSLo calibre.sh https://download.calibre-ebook.com/linux-installer.sh; sh calibre.sh install_dir="$PWD" isolated=y || { rm calibre.sh; exit 1; }; rm calibre.sh
  else
    curl -fsSLo calibre.msi https://calibre-ebook.com/dist/win64
    # unpack only a package signed by calibre's author
    pwsh -NoProfile -Command '$s=Get-AuthenticodeSignature calibre.msi; if($s.Status -ne "Valid" -or $s.SignerCertificate.Subject -notmatch "Kovid Goyal"){Write-Error "bad signature"; exit 1}'
    MSYS_NO_PATHCONV=1 msiexec.exe /a "$(cygpath -w "$PWD/calibre.msi")" /qn "TARGETDIR=$(cygpath -w "$PWD/cal")"
    [ -f cal/PFiles64/Calibre2/ebook-convert.exe ] && rm calibre.msi
  fi
fi
echo "tools ready: $T"; "$PY" "$TOOLS"
