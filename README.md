# pdf-to-ebook

A [Claude Code](https://claude.com/claude-code) skill that converts typeset PDF books and scientific papers into clean, reflowable EPUB3 and matching
Kindle MOBI, and redoes badly auto-converted ebooks from the original PDF.

The scripts do the extraction, packaging and checking. Claude decides what each text style means, looks at the doubtful pages
and checks the result by eye.

## What it handles

- headings, linked contents, notes, back index, captions, figures and tables
- formulas: real mathematics (MathML) in EPUB, with a picture for readers that cannot show it; sharp pictures in MOBI; long ones divided for small screens
- scientific papers: two columns, authors, abstract, theorems, linked citations, equations and figures
- a survey of a whole library: what can be converted, what is only a scan, which existing ebooks look poor
- a report comparing the ebook with the PDF: letter counts, reading order, unpaired notes, hyphen joins
- validation with epubcheck, and screenshots of the result

Scanned PDFs without a text layer need OCR first, which this skill does not do. DRM-protected files are left alone.

## Requirements

| System | Needs | Tools folder |
|---|---|---|
| Windows | Git Bash, Python 3; PowerShell 7 (`pwsh`) only if the setup has to download Calibre | `%LOCALAPPDATA%\pdf-to-ebook-tools` |
| macOS | Python 3 (`python3`); for MOBI also Calibre, see below | `~/.local/share/pdf-to-ebook-tools` |
| Linux | Python 3 with `venv` (package `python3-venv` on Debian and Ubuntu), `curl`, `unzip`; `xz` only if the setup has to download Calibre | `~/.local/share/pdf-to-ebook-tools` |

Everything else is set up by `scripts/setup.sh` in the tools folder, with no system-wide install:
PyMuPDF, Pillow, latex2mathml, epubcheck, Java and, for MOBI only, Calibre. Java 11+ and Calibre already on the computer are used instead.
Set `PDF_EBOOK_TOOLS` to use another folder, both for the setup and later. Chrome, Edge or Chromium is used for the screenshots
if there is one; it is not downloaded.

**Calibre on macOS** is not downloaded by the setup. Get it from [calibre-ebook.com](https://calibre-ebook.com/download_osx) and
drag it to Applications (`~/Applications` works without an administrator), or run `brew install --cask calibre`.
EPUB does not need it.

**Calibre on Linux** is downloaded for x86-64 and ARM64, but needs a few system libraries that desktops usually have. If the
setup names a missing one, install it (Debian and Ubuntu: `libegl1 libopengl0 libxcb-cursor0`) or install your distribution's Calibre.

macOS support has not been tried on a real Mac yet.

## Install

```bash
git clone https://github.com/corneliuscz/pdf-to-ebook ~/.claude/skills/pdf-to-ebook
bash ~/.claude/skills/pdf-to-ebook/scripts/setup.sh              # shows the download sizes
bash ~/.claude/skills/pdf-to-ebook/scripts/setup.sh --no-mobi    # EPUB only, or --mobi for both
```

## Use

Ask Claude Code, for example:

- "Convert this PDF book to EPUB."
- "This MOBI is broken, redo it from the PDF."
- "Convert this paper with formulas to EPUB."
- "Go through my book folder and tell me what can be converted."

The workflow is in [SKILL.md](SKILL.md), the per-book configuration in [references/config.md](references/config.md).

Convert only books you have the right to convert.

## License

[AGPL-3.0](LICENSE). The scripts build on PyMuPDF, which is licensed under the AGPL.

The font in `assets/fonts` is STIX Two Math, under the SIL Open Font License (`assets/fonts/OFL.txt`). It is put into books with formulas.
