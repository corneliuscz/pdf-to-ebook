# pdf-to-ebook

A [Claude Code](https://claude.com/claude-code) skill that converts typeset PDF books into clean, reflowable EPUB3 and matching
Kindle MOBI, and redoes badly auto-converted ebooks from the original PDF.

The scripts do the extraction, packaging and checking. Claude decides what each text style means, looks at the doubtful pages
and checks the result by eye.

## What it handles

- headings, linked contents, notes, back index, captions, figures and tables
- a survey of a whole library: what can be converted, what is only a scan, which existing ebooks look poor
- a report comparing the ebook with the PDF: letter counts, reading order, unpaired notes, hyphen joins
- validation with epubcheck, and screenshots of the result

Scanned PDFs without a text layer need OCR first, which this skill does not do. DRM-protected files are left alone.

## Requirements

- Windows with Git Bash and Python 3
- PowerShell 7 (`pwsh`), only if the setup has to download Calibre

Everything else is set up by `scripts/setup.sh` in `%LOCALAPPDATA%\pdf-to-ebook-tools`, with no system-wide install:
PyMuPDF, Pillow, epubcheck, Java and, for MOBI only, Calibre. Java 11+ and Calibre already on the computer are used instead.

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
- "Go through my book folder and tell me what can be converted."

The workflow is in [SKILL.md](SKILL.md), the per-book configuration in [references/config.md](references/config.md).

Convert only books you have the right to convert.

## License

[AGPL-3.0](LICENSE). The scripts build on PyMuPDF, which is licensed under the AGPL.
