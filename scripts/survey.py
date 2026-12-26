"""Survey a library folder (one sub-folder per book). Read-only.
usage: survey.py LIBRARY [name filter] [--json out.json]
PDF:   text layer / scan / OCR, columns, outline, picture count.
Ebook: signs of a botched automatic conversion, and how much of the PDF's words it holds."""
import sys, os, re, io, unicodedata, glob, json, html, zipfile, collections, shutil, warnings, concurrent.futures as cf
warnings.filterwarnings('ignore')
import pymupdf
pymupdf.TOOLS.mupdf_display_errors(False)
from formulas import share

def words(t): return collections.Counter(w for w in re.findall(r'[^\W\d_]{4,}', unicodedata.normalize('NFKC', t).lower()))
def body_text(d):
    """whole text without lines that repeat on many pages (running heads)"""
    P = [[x.strip() for x in pg.get_text().split('\n')] for pg in d]; c = collections.Counter(re.sub(r'\d+', '#', x) for p in P for x in set(p))
    return '\n'.join(x for p in P for x in p if c[re.sub(r'\d+', '#', x)] < max(4, len(P) * .02))

def pdf_info(p):
    d = pymupdf.open(p); n = len(d)
    if d.needs_pass: return dict(kind='encrypted', pages=n), None
    step = max(1, n // 40); smp = range(0, n, step)
    chars = scan = ocr = two = body = 0; fonts = collections.Counter()
    for i in smp:
        pg = d[i]; A = abs(pg.rect); t = pg.get_text(); chars += len(t.strip())
        cover = max((abs(pymupdf.Rect(x['bbox']) & pg.rect) for x in pg.get_image_info()), default=0) / A
        scan += cover > .85
        hidden = 0
        for s in pg.get_texttrace():
            hidden += len(s['chars']) if s['type'] == 3 else 0; fonts[s['font']] += len(s['chars'])
        ocr += hidden > 50
        L = [b for b in pg.get_text('blocks') if b[6] == 0 and len(b[4]) > 150]
        if L:
            body += 1; mid = pg.rect.width / 2
            two += any(b[2] < mid * 1.06 for b in L) and any(b[0] > mid * .94 for b in L)
    k = len(smp); cpp = chars / k
    if any('GlyphLess' in f for f in fonts): ocr = k
    if scan / k > .5: kind = 'scan+OCR' if cpp > 200 else 'scan'
    elif ocr / k > .3: kind = 'scan+OCR'
    elif cpp < 150: kind = 'mostly images'
    else: kind = 'typeset'
    full = body_text(d) if kind != 'scan' else ''
    bad = full.count('\ufffd') / max(1, len(full))
    xr = {x[0] for pg in d for x in pg.get_images()} if n < 900 else set()
    return dict(kind=kind, pages=n, chars_pp=round(cpp), scan_pct=round(100 * scan / k), two_col_pct=round(100 * two / max(1, body)), math_pct=round(100 * share(p)),
        outline=len(d.get_toc()), images=len(xr), bad_glyph_pct=round(100 * bad, 2), producer=(d.metadata.get('producer') or '')[:40],
        fonts=[f for f, _ in fonts.most_common(3)]), words(full)

def read_ebook(p):
    """-> (list of html strings, image count, toc entries)"""
    if p.lower().endswith('.epub'):
        z = zipfile.ZipFile(p); N = z.namelist()
        H = [z.read(x).decode('utf8', 'replace') for x in N if re.search(r'\.x?html?$', x, re.I)]
        toc = max([z.read(x).decode('utf8', 'replace').count('<navPoint') for x in N if x.endswith('.ncx')] or [0])
        return H, sum(bool(re.search(r'\.(jpe?g|png|gif|svg)$', x, re.I)) for x in N), toc
    import mobi, contextlib
    with contextlib.redirect_stdout(io.StringIO()): t, f = mobi.extract(p)
    try:
        G = lambda pat: glob.glob(os.path.join(t, pat), recursive=True)
        fs = G('mobi8/**/*.xhtml') or G('mobi7/*.html')
        H = [open(x, encoding='utf8', errors='replace').read() for x in fs]
        toc = max([open(x, encoding='utf8', errors='replace').read().count('<navPoint') for x in G('**/*.ncx')] or [0])
        return H, len(G('mobi8/**/Images/*') or G('mobi7/Images/*')), toc
    finally: shutil.rmtree(t, ignore_errors=True)   # temp dir made by mobi.extract

def ebook_info(p, pw):
    H, im, toc = read_ebook(p); h = '\n'.join(H)
    P = [re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', '', x))).strip() for x in re.findall(r'(?s)<p[ >].*?</p>', h)]
    P = [x[x.find('>') + 1:] if x.startswith('<p') else x for x in P]; P = [x for x in P if len(x) > 25]; n = max(1, len(P))
    txt = html.unescape(re.sub('<[^>]+>', ' ', re.sub(r'(?s)<(head|style).*?</\1>', '', h)))
    r = dict(paras=len(P), broken_pct=round(100 * sum(x[0].islower() for x in P) / n),
        no_end_pct=round(100 * sum(not re.search(r'[.!?:;”"’)…\d]$', x) for x in P) / n),
        hyphen_junk=len(re.findall(r'[a-z]{2}- [a-z]{2}', txt)), headings=len(re.findall(r'<h[1-6][ >]', h)), toc=toc, images=im, links=len(re.findall(r'<a [^>]*href', h)), br_blocks=len(re.findall(r'<br[^>]*>(?:</?(?:font|span|i|b)[^>]*>|\s)*\d{1,3}\. ', h)))
    if pw:
        ew = words(txt); r['pdf_words_pct'] = round(100 * sum((pw & ew).values()) / max(1, sum(pw.values())))
    bad = []
    if r['broken_pct'] > 5: bad.append('paragraphs split mid-sentence')
    if r['hyphen_junk'] > 20: bad.append('line-end hyphens left in')
    if toc < 4: bad.append('no usable TOC')
    if r['br_blocks'] > 40: bad.append('endnotes are one unlinked block')
    if r['no_end_pct'] > 18 and not r['headings']: bad.append('headings/captions mixed into text')
    if r.get('pdf_words_pct', 100) < 88: bad.append('text missing vs PDF')
    r['verdict'] = 'SUSPECT: ' + ', '.join(bad) if bad else 'looks ok'
    return r

def book(f):
    out = dict(book=os.path.basename(f), files={}); pw = None
    fs = sorted(glob.glob(glob.escape(f) + '/*'), key=lambda x: not x.lower().endswith('.pdf'))
    for p in fs:
        e = os.path.splitext(p)[1].lower()
        try:
            if e == '.pdf': i, pw = pdf_info(p)
            elif e in ('.epub', '.mobi', '.azw3', '.azw'): i = ebook_info(p, pw)
            else: continue
        except Exception as x: i = dict(error=f'{type(x).__name__}: {x}'[:120])
        out['files'][os.path.basename(p)] = i
    return out

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8'); a = sys.argv[1:]; js = None
    if '--json' in a: k = a.index('--json'); js = a[k + 1]; del a[k:k + 2]
    F = [x for x in sorted(glob.glob(glob.escape(a[0]) + '/*/')) if len(a) < 2 or a[1].lower() in x.lower()]
    R = []
    with cf.ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
        for r in ex.map(book, [x.rstrip('/\\') for x in F]):
            R.append(r); print('\n#', r['book'], flush=True)
            for f, i in r['files'].items(): print('  ', os.path.splitext(f)[1], ' '.join(f'{k}={v}' for k, v in i.items()), flush=True)
    if js: json.dump(R, open(js, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
