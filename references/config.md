# book.json

Pages are **0-based PDF indexes** (as in `report.txt` and `styles`), not printed numbers. Coordinates are PDF points, top-left origin.

| Key | Meaning |
|---|---|
| `title, subtitle, authors[], role, publisher, date, language` | Metadata. `role`: `aut` or `edt`. Take them from the title page, PDF metadata is often junk. `authors` may be `[]` if the book names none (the report says AUTHOR missing). `date` is ISO (`2004-05`), optional `date_print` is shown on the title page (`May 2004`) |
| `cover` | Image path or null |
| `start_page, end_page, skip_pages` | Range that flows. `skip_pages`: `[12, [20, 24]]`. Skip printed contents and blank pages |
| `styles` | `"Font|size": role`. Run `styles` to see samples |
| `page_styles` | Exceptions: `{"57": {"Times|12": "h2", "*": "skip"}}` |
| `index_pages` | Pages of the back index: hanging entries, page numbers become links |
| `image_regions` | `{page, clip:[x0,y0,x1,y1], rot, frac, alt, caption}` renders an area as a picture and drops its text. Without `clip`: whole page content. `photo: true` keeps grey tones (JPEG) when a photo must be cropped by hand, `rot` 90/-90 for sideways figures, `frac` = share of column width |
| `hanging_pages` | Pages where entries start at the left edge and continue indented (bibliography): `[[302, 309]]`. `{page, from_y}` starts below a height, where prose comes first. Indented numbered lists are recognised without it |
| `caption_styles` | Styles used both in captions and in the text (`["Times-Italic|11"]`): treated as a caption only right below a picture. Map the photo credit style to `credit` |
| `body_captions` | `true` when captions are set exactly like the text: found by place, beside a picture or centred below it. Read the list of captions once |
| `indented_quotes` | `true` when quotations have the size of the text and are only indented on both sides |
| `endnote_pages` | `[338, 367]`: notes collected at the back under "Chapter N" lines; each goes to its chapter. Map their styles to `note` with `page_styles` |
| `index_hang` | Index whose sub-entries are indented: smallest indent (points) of a turned line, between the deepest sub-entry step and the turn (e.g. 20) |
| `title_fixes` | `[[regex, replacement]]` on chapter titles, in the text and in the contents. `chapter_word`: word put before a bare big chapter number (default `Chapter`, by `language`: `Kapitola`) |
| `labels` | Words the script itself puts into the book. They follow `language` (`en`, `cs`, `sk`, otherwise English); override single ones: `{"notes": "Anmerkungen", "contents": "Inhalt"}`. Keys: `contents, notes, footnotes, start, cover, title_page, edited_by, chapter`. A printed heading equal to `notes` is replaced by the generated one |
| `verse_regions` | `{page, clip}` songs and poems: printed lines are kept, stanzas split by the gap |
| `html_regions` | `{page, clip, file}` replaces an area by hand-written HTML in the work folder. Use it for tables |
| `drop_images` | xrefs of decorations to ignore |
| `text_fixes` | `[[regex, replacement]]` on final HTML. Report counts hits. For typesetting errors only, never to alter the author's words |
| `hyphen_keep, hyphen_join` | `"left|right"` exactly as the report prints them: keep = `left-right`, join = `leftright` |
| `extra_docs` | `{title, file, where: "front"/"back"}` hand-written HTML body fragments, or `{title, page, clip, alt, caption, where}` = a PDF page shown as a picture (back cover). Order in the list = order in the book. `<p class="pub">` for cataloging and team lines |
| `math` | `true`: look for formulas. Set by `init` when a tenth of the pages has them. Without the key nothing about formulas is done |
| `math_fonts` | `["MyMathFont"]`: more fonts (regular expressions) to take for mathematics, when the common names do not match |
| `article` | `true` (from `init --article`): numbered headings, theorems, captions and references are known by their words; `[12]`, `Eq. (3)`, `Fig. 2` become links |
| `line_roles` | `{page, clip:[x0,y0,x1,y1], role}` gives a role to the lines inside an area, whatever their style: title and authors of a paper |
| `revision` | Raise for each delivered version (new identifier) |

Roles: `h1` (new file and contents entry), `h2` (contents entry), `h3`, `chapnum` ("Chapter 1" line, joined to the next h1; plain
"Chapter N" lines are recognised), `author` (byline under a heading), `body`, `quote`, `note`, `caption`, `credit`, `drop` (drop cap), `footnote` (notes marked *, † at the foot of the page, linked from the mark), `skip`, `bib` (entry of the references, set by `article`).

A `style.css` in the work folder replaces the default one.

## Tables
Real `<table>` for simple grids, wrapped so the title stays with it:
`<figure class="table"><figcaption>Table 1. …</figcaption><table>…</table><p class="tabnote">Source: …</p></figure>`
Take cell text from `page.get_text("words", clip=…)`, do not retype. A table running over several pages: put it whole on its first page, cover the rest with an empty html region or `skip_pages`, and keep page anchors and note links by writing `\x00P279\x00` (page index) and `\x00R43\x00` (note number) into the HTML. Tables often spill onto the top of the next page without a title: list all text in the table's font that lies outside your regions. Wide or merged tables: `image_regions` with a full `alt`.

## Formulas: math.json
A list in the work folder, made by the first build and kept by the next ones. One item is one formula: `id` (page-top-left), `page`, `kind`
(`display` = on its own line, `inline` = fraction or root in a sentence), `clip`, `num` (printed number), `chars` (what the PDF has there), `draft` (automatic LaTeX of inline ones).

| You want | Write |
|---|---|
| Transcribe it | `"tex": "\\frac{a}{b}"`; `aligned`, `cases`, `matrix`, `\text` are fine, no `$`, no number |
| Accept a transcript the character check refuses | `"checked": true`, only after comparing it by eye |
| It is text, not a formula | `"skip": true` |
| Add a formula that was not found, or join two | new item `{"manual": true, "page": 4, "clip": [x0,y0,x1,y1], "num": "(7)"}`; found formulas under it give way |

An inline formula uses `tex` instead of `draft` in the MathML edition when it is filled in.

## Typical trouble
| Symptom | Cause and cure |
|---|---|
| One huge section, notes unpaired | Chapter title style is not `h1`; notes restart per chapter |
| Many `PARAGRAPH starts lowercase` | Text wraps round pictures, or body style of another size is mapped to a different role |
| `CAPTION without a picture` | Table, or picture missed: use a region |
| Many pictures without caption | Caption style is mapped to `body` or `h3` |
| Same picture cut in strips | Image tiles: one `image_regions` over all of them |
| Two photos, one caption | One `image_regions` over both |
| Wrong reading order | Magazine layout. Use `page_styles` / regions, or tell the user the book is a poor candidate |
| `ORDER differs from the PDF file` | On many pages: columns read across, see the row above. A few lines: caption mapped to `body` (`caption_styles`, `body_captions`), a side box, or harmless odd storage in the PDF. Compare with the rendered page |
| `LINE not found whole` | A printed line was torn apart or changed: `text_fixes`, `title_fixes`, or text mixed with another column |
| Letters differ a lot | Symbol fonts or missing Unicode map: compare with the rendered page |
| Odd letters inside formulas (`¼` for `=`) | Font without a proper map. Pictures are right anyway; for text use `text_fixes`, for a transcript `checked` |
| A sentence turned into a formula picture | `skip` in `math.json` |
| Labels of a figure stand in the text | `image_regions` over the whole figure |
| Glossary, chronology, bios | Flow is only paragraphs. If it reads badly, write that part with your own small script into `extra_docs` (`dl`, or name + photo + text) |

## When the config is not enough
- Two systems of notes, three-column index, notes linked across chapters: write a small `build.py` in the work folder that subclasses `Build`, sets `l["role"]` or edits `l["runs"]` after `__init__`, and changes `sec[i]["out"]` between `flow()` and `write()`. Do not add one-book rules to the shared script.
- Only the MOBI is bad and the EPUB comes from the publisher: convert the EPUB, not the PDF. Work on a copy: close broken character references (`&#961` without `;`), drop hard black text colour (unreadable on a dark theme), pass photos through `clean_jpeg`. Afterwards compare the picture files in the MOBI with the source: a much smaller MOBI means that the photos were recompressed.
