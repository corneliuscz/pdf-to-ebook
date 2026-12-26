---
name: pdf-to-ebook
description: Convert typeset PDF books and scientific papers with formulas into clean, reflowable EPUB3 and matching Kindle MOBI, and redo badly auto-converted MOBI/EPUB files from the PDF. Use whenever the user wants a PDF book, textbook or paper as EPUB or MOBI, says an ebook conversion is broken or ugly (split paragraphs, lost headings, dead notes, wrong pictures, scattered formulas), wants a book folder or library surveyed for what can be converted, or says things like "převeď PDF na EPUB", "oprav MOBI", "nachystej knihu do čtečky", "projdi složku knih", "převeď článek", "paper se vzorci". Not for editing PDFs or converting a short office document.
---

# PDF book -> EPUB + MOBI

The PDF typesetting is the source of truth. A script does extraction and packaging; your work is to decide what each
style means, look at the doubtful pages, and check the result by eye. Budget for that: every book has its own oddities.

Paths: `S` = this skill's folder, `T` = the tools folder, `PY` = Python in it. `PDF_EBOOK_TOOLS`, if set, replaces `T`.

| System | `T` | `PY` |
|---|---|---|
| Windows (Git Bash) | `%LOCALAPPDATA%\pdf-to-ebook-tools` | `T/venv/Scripts/python.exe` |
| macOS, Linux | `~/.local/share/pdf-to-ebook-tools` | `T/venv/bin/python` |

If `T` is missing, set the tools up (portable, no system install). **Ask the user first: "Do you want conversion to MOBI (Kindle) too?"**
Run `bash S/scripts/setup.sh` without arguments: it prints the total size for yes and for no, with what this computer already has
taken into account. Put both sizes in the question, then run it with `--mobi` or `--no-mobi`. Only MOBI needs Calibre, by far the
biggest part. On macOS the setup does not download Calibre: if it is missing, tell the user to get it from
https://calibre-ebook.com/download_osx (drag to Applications) or with `brew install --cask calibre`, then run `--mobi`. Installed Java 11+ and Calibre are used instead of being downloaded. After `--no-mobi` make EPUBs only, do not
offer or promise a MOBI, and if the user wants one later, run `setup.sh --mobi`. `PY S/scripts/tools.py` shows what is available.

Work in the scratchpad, one work folder per book. The library may sit in a synced drive and holds the user's only copies.

## 1. Survey (more than one book, or unknown state)

`PY S/scripts/survey.py LIBRARY [filter] [--json f]` is read-only. Allow a minute or two for ~40 books.

| PDF kind | What to do |
|---|---|
| `typeset` | Convert. `two_col_pct` over ~30 or a magazine layout means more manual work, except for a two-column paper (`--article`). `math_pct` = share of pages with formulas, see "Formulas and papers" |
| `scan+OCR` | Only OCR text behind page pictures: errors, no styles. Do not run it as a normal conversion; tell the user it needs proofreading and let them choose |
| `scan` | No text at all. Would need OCR first. Report, do not convert |

For existing ebooks the verdict is only a hint. Before calling one broken, open it and compare a few pages with the PDF.
A publisher's EPUB with real headings and linked notes is normally better than anything we make: leave it, and if only
the MOBI is poor, make the MOBI from that EPUB. `encrypted` files are DRM-protected: leave them alone.

Show the user the list (convert / redo MOBI / leave / not possible) and agree on it before a batch.

## 2. Convert one book

1. `PY S/scripts/pdf2epub.py init BOOK.pdf WORK --cover cover.jpg` guesses `WORK/book.json` and prints the styles.
2. Render a contact sheet of the PDF (title, contents, a chapter opening, notes, figures, tables, index) and look at it.
   Then correct `book.json`: metadata from the title page, style roles, start/end page. See `references/config.md`.
3. `PY S/scripts/pdf2epub.py build WORK/book.json`, then read `WORK/report.txt` and settle every line:
   letters in PDF vs EPUB must match apart from things you can name; sections must equal the printed contents;
   note refs and notes must pair up; every VECTOR / BOXED / ROTATED / CAPTION / PICTURE / LONG caption line is a page to look at.
   Equal letter counts prove nothing is lost, not that it is in the right place. For that there are the `order:` line and the ORDER lines,
   which compare the text with the order inside the PDF file: look at each page they name. Dozens of lines on many pages mean columns
   read across; a few lines are often a caption mapped to `body`, or a page the PDF itself stores oddly (then nothing is wrong).
   Notes and captions are not covered by it: read all captions once.
   Skim the dropped lines (real text there means a wrong running head) and the guessed hyphen joins.
4. Repeat until the report has only items you have checked. Fix through `book.json`, not by editing `out/`, which is rebuilt.
5. `PY S/scripts/check.py WORK [--shots contents,c03#p37-1,...]` runs epubcheck, makes the MOBI (if Calibre is there), compares it with the
   EPUB and takes screenshots. Look at `shots.png`, aiming `--shots` at figures, tables, notes, index and front matter.

**Keep the whole book, not only the chapters.** `init` skips everything before `start_page`, so look at every page outside
`start_page`..`end_page` and bring it back, by moving those limits or with `extra_docs`. The user wants all of these:

| In print | In the ebook |
|---|---|
| Text on the inside covers and flaps (blurb, editors, reviews) | `extra_docs`, as real text, also when the PDF has it only as a picture: read it from the rendered page |
| Library cataloging data, copyright, ISBN, publisher's address, series or thesis note, disclaimer | `extra_docs` "Publication Data" (and "Disclaimer"), front |
| Production or editorial team | `extra_docs`, back (front if printed there) |
| Back cover | last page: `extra_docs` with `page`, and its text as a caption or as real text below if there is more of it |
| Dedication, foreword, preface, about the author | normal flow |

Leave out only the printed contents and list of illustrations (the ebook has its own, linked), the half title, blank pages and
marks of the scanning or cropping software. If the PDF has no back cover, say so. Compare the letters of these pages with the PDF too.

## Formulas and papers

`init` finds mathematical fonts by itself and writes `"math": true`. For a scientific paper use `init PAPER.pdf WORK --article`: it also
sets the title, authors, abstract, tables, figures and references. Check `line_roles` and `image_regions` it made; a figure drawn from
text and lines may need its region corrected. The report has these extra lines: FORMULAS (counts), FORMULA (look at it), LINKS (citations and references made).

| Formula | `book.epub`, reader with MathML | `book.epub`, other readers | MOBI |
|---|---|---|---|
| Letters, indexes, exponents in a sentence | text with `<sub>`, `<sup>` | the same | the same |
| Fraction or root in a sentence | MathML | on one line: `(a+b)/c`, `√(x)` | on one line |
| On a line of its own, transcribed | MathML, breaks to the width of the screen | picture | picture |
| On a line of its own, not transcribed | picture | picture | picture |

There is one EPUB. It holds both forms and the reader picks: `assets/math.css` shows the MathML only where it can be drawn, a reader without it
(or one that ignores CSS) shows the picture. Formulas wider than 20 letters are divided into rows, also in the pictures. The MOBI is made from
`mobi-source.epub`, which has the formulas as sharp JPEGs, because Calibre turns PNG into GIF with few shades.
A reader that shrinks pictures without smoothing shows jagged letters in any format; that is a fault of the reader, check the same book in another one. SVG is not used:
KF8 supports it, but some phone readers do not show SVG formulas.

1. After the first build run `PY S/scripts/pdf2epub.py math WORK/book.json --pages 3,4,11` and look at `WORK/math/pages.png`: every formula on
   its own line framed red, those inside a sentence blue. Correct mistakes in `WORK/math.json` (see `references/config.md`), then build again.
2. Transcribe the formulas: MathML grows with the text, follows a dark theme and is what the user wants in EPUB. Do a paper whole without asking;
   in a textbook with thousands of formulas ask which part. `pdf2epub.py math WORK/book.json` writes `WORK/math/sheet-NN.png` with formulas not
   yet transcribed. Read them and put LaTeX into `tex` of the same `id` in `math.json`. Write exactly what is printed, also the author's mistakes.
   Put `\quad` after a comma between separate formulas: that is the first place where the line may break. Build again: characters of the transcript are
   compared with the PDF, and one that differs stays a picture and is named in the report.
3. `check.py` puts print and transcript side by side in `WORK/math/compare-NN.png`. **Look at all of them:** the comparison of characters does not
   notice a swapped numerator and denominator or an index on the wrong letter.
4. `formulas turned into GIF` in the output of `check.py` must be 0. Look at a chapter at the width of a phone (about 380 px) too.

## 3. What readers really do (learned the hard way)

- **Some readers ignore the book's CSS**, stretch every picture to the column and use a dark theme. So order and grouping must
  be right in the bare HTML. The bottom row of `shots.png` imitates this.
- **Some readers draw MathML as pictures of their own**, so CSS for `img` around formulas hits those too. Style only our pictures
  (`img.fml`); `div.eq img { width: 100% }` once blew a single letter up to a whole page.
- **People and portraits:** name as heading, then photo, then text. A floated photo ends up beside the previous person.
- **Photo credit and caption** belong in one `figcaption`: `Caption (USAF Photo by X)`. Separate elements get different fonts.
- **Small pictures** get transparent side margins so stretching keeps them small. The script does it from the printed width.
- **Ornaments with a number** (chapter openers) are one picture, transparent, mid-grey digits so they show on dark pages.
  The first *text* of a chapter must be its title: some readers build their contents list from it.
- **JPEGs without a JFIF header and grey+alpha PNGs** break Kindle conversion. The script avoids both; `bad images` must be 0.
- **Readers cache by identifier.** Raise `revision` for each delivered version and tell the user to delete the old copy first.
- **Invisible white frames** in PDFs look like figures, and "Chapter 1" looks like a running head. Check when text is missing.

## 4. Deliver

- Name files like the PDF: `<same name>.epub` and `.mobi`, in the book's folder.
- Never overwrite or delete the user's files unasked. If a MOBI is already there, save the new one as `<name> (z EPUB).mobi`
  and let the user swap them, unless they said to replace it. Check that a file you made earlier is unchanged before replacing it.
- `cmp` after copying. Report per book: what was made, what differs from print, what was left out, what is untested
  (a real device always is). Answer in the user's language.

For a batch, finish and show **one** book first, get the user's view in their reader, then do the rest one by one. Reuse the
`book.json` roles between books of the same publisher (Air University Press books share fonts). Do not start agents unless asked.
