"""Typeset PDF -> reflowable EPUB3, driven by a per-book config.
  pdf2epub.py init  BOOK.pdf WORKDIR [--cover cover.jpg] [--article]   guess WORKDIR/book.json; --article: a paper, not a book
  pdf2epub.py styles WORKDIR/book.json                     list fonts/sizes with samples and current role
  pdf2epub.py build WORKDIR/book.json                      WORKDIR/out, book.epub, report.txt
  pdf2epub.py math  WORKDIR/book.json [--pages 3,4] [--all]  formulas: math.json and numbered pictures to read, or pages with frames
Config reference: references/config.md"""
import sys, os, re, io, json, bisect, html, uuid, shutil, zipfile, datetime, unicodedata, collections
import pymupdf
from PIL import Image, ImageOps
pymupdf.TOOLS.mupdf_display_errors(False)
esc = lambda s: html.escape(s, quote=False)
NUM = re.compile(r'^(?:[A-Z] )?\W*(\d{1,4}|[ivxlc]{1,8})\W*$')
C = collections.Counter
CHAP = re.compile(r'(chapter|part|appendix|kapitola|část|příloha)\s+(\d{1,2}|[ivx]+|[a-h]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)', re.I)
# words the script itself puts into the book; other languages get English, "labels" in book.json overrides single words
LABELS = {
    'en': dict(contents='Contents', notes='Notes', footnotes='Footnotes', start='Start', cover='Cover', title_page='Title Page', edited_by='Edited by', chapter='Chapter', formula='Formula'),
    'cs': dict(contents='Obsah', notes='Poznámky', footnotes='Poznámky pod čarou', start='Začátek', cover='Obálka', title_page='Titulní strana', edited_by='Redakce', chapter='Kapitola', formula='Vzorec'),
    'sk': dict(contents='Obsah', notes='Poznámky', footnotes='Poznámky pod čiarou', start='Začiatok', cover='Obálka', title_page='Titulná strana', edited_by='Redakcia', chapter='Kapitola', formula='Vzorec')}

# ---------------------------------------------------------------- reading lines
ITEM = re.compile(r'\s*\(?([a-z]|\d{1,2})[.)]\s')
BUL = re.compile(r'[•■●▪◦\uf0b7\uf0a7]\s*')
def style_of(s):
    f = re.sub(r'^[A-Z]{6}\+', '', s['font']); st = ''
    if s['flags'] & 2 or re.search(r'Ital|Obli|-It$|LtIt', f): st += 'i'
    if s['flags'] & 16 or re.search(r'Bold|Demi|Black|Heavy|-Bd', f): st += 'b'
    return f, round(s['size'] * 2) / 2, st
def text(l): return re.sub('\x00[^\x00]*\x00', '', ''.join(r[0] for r in l['runs']))      # without the markers of formulas
def page_lines(pg):
    raw = []
    for b in pg.get_text('dict', flags=pymupdf.TEXT_PRESERVE_WHITESPACE)['blocks']:
        for l in b.get('lines', []):
            sp = [s for s in l['spans'] if s['text']]
            if not ''.join(s['text'] for s in sp).strip(): continue
            cnt = C()
            for s in sp: cnt[style_of(s)[:2]] += len(s['text'].strip())
            (font, size), _ = max(cnt.items(), key=lambda k: (k[1], k[0][1]))
            base = max((s for s in sp if style_of(s)[1] == size), key=lambda s: len(s['text']))['origin'][1]
            runs = []
            for s in sp:
                f, z, st = style_of(s); t = unicodedata.normalize('NFKC', s['text']) if re.search('[\ufb00-\ufb06]', s['text']) else s['text']
                t = t.replace('\u00ad', '-').replace('\t', ' ')
                if z <= size - 1 and (s['flags'] & 1 or re.fullmatch(r'\s*[\d*†‡,]+\s*', t)) and s['origin'][1] < base - .5: st += 's'
                elif z <= size - 1 and t.isupper() and size < 14: st += 'c'
                runs.append([t, st])
            raw.append(dict(seq=len(raw), y=base, x0=l['bbox'][0], x1=l['bbox'][2], top=l['bbox'][1], bot=l['bbox'][3], font=font, size=size, runs=runs, horiz=abs(l['dir'][0]) > .9))
    raw.sort(key=lambda l: (l['y'], l['x0'])); out = []
    for q in [q for q in raw if q['horiz'] and re.fullmatch(r'\s*\d{1,3}\s*', text(q))]:      # note number stored apart from its line
        o = next((o for o in raw if o is not q and o['horiz'] and q['size'] <= .62 * o['size'] and 1 < o['y'] - q['y'] < .6 * o['size'] and -2 <= q['x0'] - o['x1'] < 4), None)
        if o: o['runs'].append([text(q).strip(), 's']); o['x1'] = max(o['x1'], q['x1']); raw.remove(q)
    for l in raw: l['own'] = {**l, 'runs': [list(r) for r in l['runs']]}
    for l in raw:          # pieces of one printed row
        for o in reversed(out[-5:]):
            if o['horiz'] and l['horiz'] and abs(o['y'] - l['y']) < 2 and abs(o['size'] - l['size']) < 3 and -2 <= l['x0'] - o['x1'] < 1.3 * l['size']:
                if l['x0'] - o['x1'] > .15 * l['size'] and not o['runs'][-1][0].endswith(' '): o['runs'][-1][0] += ' '
                if len(text(l)) > len(text(o)): o['font'], o['size'] = l['font'], l['size']
                o.setdefault('parts', [o['own']]).append(l['own']); o['runs'] += l['runs']; o['x1'] = l['x1']; break
        else: out.append(l)
    return out
key = lambda l: f"{l['font']}|{l['size']:g}"

class Book:
    def __init__(s, pdf, cfg=None, wd=None):
        s.d = pymupdf.open(pdf); s.F = None
        if cfg and cfg.get('math'): from formulas import Formulas; s.F = Formulas(s.d, cfg, wd)
        s.P = [s.F.lines(n) for n in range(len(s.d))] if s.F else [page_lines(p) for p in s.d]; s.find_running()
    def find_running(s):
        """mark running heads / folios, derive printed page labels"""
        rep = C(); exact = C(); case = C(); edge = []; norm = lambda t: re.sub(r'\d+|\b[ivxlc]+\b', '#', t.lower())
        for n, L in enumerate(s.P):
            H = s.d[n].rect.height; E = [l for l in L if l['y'] < H * .13 or l['y'] > H * .88]; edge.append(E)
            for q in {(norm(text(l).strip()), round(l['y'] / 6)) for l in E}: rep[q] += 1
            for q in {text(l).strip().lower() for l in E}: exact[q] += 1
            for q in {text(l).strip() for l in E}: case[q] += 1
        off = C(n - int(text(l).strip()) for n, E in enumerate(edge) for l in E if re.fullmatch(r'\d{1,4}', text(l).strip())); s.off = off.most_common(1)[0][0] if off else None
        s.folio = {}; z = C(); [z.update({l['size']: len(text(l))}) for L in s.P for l in L]; big = 1.2 * z.most_common(1)[0][0]
        for n, E in enumerate(edge):
            for l in E:
                t = text(l).strip(); y = round(l['y'] / 6); near = sum(rep[(norm(t), y + k)] for k in (-1, 0, 1)); m = NUM.match(t); e = re.search(r'^(\d{1,4})\b|\b(\d{1,4})$', t)
                # "Chapter 1", "Map 2" also repeat at the page top: numbers count as a running head only if they follow the page number
                if s.off is None and near >= 3 and e and not m: v = [n - int(g) for g in e.groups() if g]; tied = sum(1 for k, Q in enumerate(edge) for q in Q if norm(text(q).strip()) == norm(t) and str(k - v[0]) in text(q)) >= 3
                else: tied = bool(e) and s.off is not None and str(n - s.off) in e.groups()
                if m and l['size'] > 1.5 * z.most_common(1)[0][0] and re.fullmatch(r'\d{1,2}', t): continue      # big chapter number
                if m: s.folio[n] = m.group(1)
                if CHAP.fullmatch(t) and exact[t.lower()] < 4: continue
                if not m and (not re.search(r'\w', t) or l['size'] > big and exact[t.lower()] < 40 or t.istitle() and case[t] == 1 and case[t.upper()] >= 2): continue      # '***' separators; a title repeated as running head
                if m or exact[t.lower()] >= 3 or (near >= 3 and tied): l['running'] = True
        if s.off is None:
            off = C(n - int(g) for n, E in enumerate(edge) for l in E if l.get('running') for g in re.findall(r'^\d{1,4}\b|\b\d{1,4}$', text(l).strip())); s.off = off.most_common(1)[0][0] if off else None
    def label(s, n):
        v = s.folio.get(n)
        if s.off is not None and n - s.off > 0: return str(n - s.off)
        return v if v and not v.isdigit() else f'f{n + 1}'

# ---------------------------------------------------------------- init
def init(pdf, wd, cover=None, article=False):
    from formulas import share
    os.makedirs(wd, exist_ok=True); own = {'math': True} if share(pdf) > .1 else {}; B = Book(pdf, own, wd); cnt = C(); ln = C(); num = C(); L = collections.defaultdict(list)
    for n, P in enumerate(B.P):
        for l in P:
            if l.get('running') or l.get('role') == 'math': continue
            k = key(l); t = text(l).strip(); cnt[k] += len(t); ln[k] += 1; num[k] += bool(re.match(r'\d{1,3}\.?\s+\S', t)); L[k].append((n, l))
    body = cnt.most_common(1)[0][0]; bf, bz = body.split('|'); bz = float(bz); tot = sum(cnt.values()); st = {}
    big = []
    for k, c in cnt.most_common():
        f, z = k.split('|'); z = float(z); bold = bool(re.search('Bold|Demi|Black|Heavy|-Bd', f)); same = f[:5] == bf[:5]
        if k == body or (same and abs(z - bz) < .6 and not bold): st[k] = 'body'
        elif c < tot * .03 and (z >= bz * 1.15 or (bold and z >= bz)) : big.append(k)
        elif z < bz and ln[k] > 15 and num[k] / ln[k] > .15: st[k] = 'note'
        elif z < bz and not same: st[k] = 'caption'
        elif z < bz: st[k] = 'note' if same and 'note' in st.values() else 'quote'
        else: st[k] = 'body'
    full = {n for n, P in enumerate(B.P) if sum(key(l) == body for l in P) > 6}
    for k in [k for k in big if sum(n in full for n, _ in L[k]) < .5 * ln[k]]: big.remove(k); st[k] = 'caption'
    toc = B.d.get_toc(); top = C()
    for _, t, p in [t for t in toc if t[0] == min(x[0] for x in toc)]:
        q = [key(l) for l in B.P[p - 1] if key(l) in big] if 0 < p <= len(B.P) else []
        if q and p - 1 in full: top[max(q, key=lambda k: float(k.split('|')[1]))] += 1
    sizes = sorted({(float(k.split('|')[1]), 'Bold' in k or 'Demi' in k) for k in big if ln[k] >= 2}, reverse=True)
    fam = [k for k in big if k[:5] == bf[:5] and ln[k] >= 2]
    if fam: sizes = [q for q in sizes if any((float(k.split('|')[1]), 'Bold' in k or 'Demi' in k) == q for k in fam)]
    if top: h = top.most_common(1)[0][0]; h = (float(h.split('|')[1]), 'Bold' in h or 'Demi' in h); sizes = [q for q in sizes if q <= h]
    for k in big:
        q = (float(k.split('|')[1]), 'Bold' in k or 'Demi' in k); r = sizes.index(q) if q in sizes else (0 if sizes and q > sizes[0] else 2)
        st[k] = f'h{min(3, r + 1)}'
    start = next((p - 1 for _, t, p in toc if re.search(r'foreword|preface|introduc|prolog|chapter 1', t, re.I)), None)
    if start is None: start = next((n for n in range(len(B.P)) if sum(key(l) == body for l in B.P[n]) > 15), 0)
    m = B.d.metadata
    cfg = dict(pdf=os.path.abspath(pdf), cover=os.path.abspath(cover) if cover else None, title=m.get('title') or os.path.basename(pdf)[:-4], subtitle='',
        authors=[a for a in [(m.get('author') or '').strip()] if a], role='aut', publisher='', date='', language='en', start_page=start, end_page=len(B.P) - 1, skip_pages=[],
        index_pages=[], styles=st, page_styles={}, image_regions=[], html_regions=[], drop_images=[], text_fixes=[], hyphen_keep=[], hyphen_join=[], extra_docs=[], revision=1, **own)
    if article: paper(B, cfg)
    json.dump(cfg, open(f'{wd}/book.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print('body', body, '| start page', start, '| label offset', B.off, '| outline', len(toc)); styles(f'{wd}/book.json', B)
    for lv, t, p in toc[:60]: print('   ' * lv, p - 1, t[:80])
    if own: d, _, i, p = B.F.count(); print(f'FORMULAS: {d} on lines of their own on {p} pages, {i} fractions and roots inside lines: "math" is on')
    if article: print('ARTICLE: check title, authors, line_roles (page 0) and image_regions (tables) in book.json')
    elif len(B.P) < 60 and any(re.match(r'abstract\b|references$', text(l).strip(), re.I) for P in B.P for l in P): print('This looks like a paper: init --article sets up title, authors, tables, references')
def paper(B, cfg):
    """what is particular about a paper: the first page, tables between rules"""
    from formulas import tables
    cfg.update(article=True, start_page=0); L = [l for l in B.P[0] if l['horiz'] and not l.get('running') and l.get('role') != 'math' and text(l).strip()]; H = B.d[0].rect.height; W = B.d[0].rect.width
    big = max((l['size'] for l in L if l['y'] < .5 * H and len(text(l).strip()) > 5), default=0); T = [l for l in L if l['size'] > big - .6 and l['y'] < .5 * H]
    if T:
        z = [l for l in T if l['y'] - T[0]['y'] < 6 * big]; y = max(l['y'] for l in z); ti = re.sub(r'\s+', ' ', ' '.join(text(l).strip() for l in z)); cfg['title'] = ti.title() if ti.isupper() else re.sub(r'[*†‡∗]+$', '', ti)
        rest = sorted([l for l in L if l['y'] > y + 1], key=lambda l: l['y']); body = {k for k, v in cfg['styles'].items() if v == 'body'}
        end = next((l['top'] for l in rest if re.match(r'(abstract|abstrakt|summary|souhrn)\b', text(l).strip(), re.I) or re.match(r'(1|I)\.?\s+[^\W\d_]', text(l).strip()) and l['size'] >= max(q['size'] for q in rest[:3]) - 3 and key(l) not in body and len(text(l)) < 60), None)
        if end is None:
            for a, b, e in zip(rest, rest[1:], rest[2:]):
                if all(q['x1'] - q['x0'] > .33 * W for q in (a, b, e)) and abs(a['x0'] - e['x0']) < 14 and abs(b['x0'] - e['x0']) < 3 and len(text(b)) > 60 and not re.search(r'\d[,\s]*$|univers|instit', text(b), re.I): end = a['top']; break
        cfg['line_roles'] = [dict(page=0, clip=[0, round(min(l['top'] for l in z)) - 1, round(W), round(max(l['bot'] for l in z)) + 1], role='h1')]
        if end and end > y + 5: a0 = min((l['top'] for l in rest), default=y + 3); cfg['line_roles'].append(dict(page=0, clip=[0, round(max(a0 - 1, max(l['bot'] for l in z) + 1)), round(W), round(end) - 1], role='author'))
        A = [l for l in rest if end and l['y'] < end and not re.search(r'@|univers|instit|depart|laborat|collabor|google|\d{4}|received', text(l), re.I)][:3]
        N = [re.sub(r'\s+', ' ', re.sub(r'[*†‡§¶∗\d]+(,[*†‡§¶∗\d]+)*', '', w)).strip(' ,') for l in A for w in re.split(r',|\band\b|\s{3,}| · ', ''.join(q for q, st in l['runs'] if 's' not in st and 'p' not in st and '\x00' not in q))]
        cfg['authors'] = [w for w in N if re.fullmatch(r"[^\W\d_][\w.’'-]*( [\w.’'-]+){1,4}", w)] or cfg['authors']
    for n, P in enumerate(B.P):      # small print under a short rule, starting with a raised number: notes
        for l in P:
            k = key(l)
            if cfg['styles'].get(k) == 'quote' and l['y'] > .4 * H and l['runs'] and l['runs'][0][1][:1] in ('s', 'p') and re.fullmatch(r'\s*\d{1,2}\s*', l['runs'][0][0]) and any(0 < l['top'] - y < 60 and abs(x0 - l['x0']) < 20 and x1 - x0 < .3 * W for x0, x1, y in B.F.rules(n)): cfg['styles'][k] = 'note'
    Z = tables(B.d); cols = {}
    for n, P in enumerate(B.P):
        S = [l for l in P if l['horiz'] and not l.get('running') and l.get('role') != 'math']; pr = [l for l in S if len(re.findall(r'[^\W\d_]{2,}', text(l))) > 4 and key(l) in body]; mid = W / 2
        two = sum(l['x1'] < mid + 4 for l in pr) > 5 and sum(l['x0'] > mid - 6 for l in pr) > 5 or n and cols.get(n - 1); cols[n] = two; caps = [l for l in S if CAPT.match(text(l).strip())]
        ed = (min((l['x0'] for l in pr), default=50), max((l['x1'] for l in pr), default=W - 50)); hd = max([l['bot'] for l in P if l.get('running') and l['y'] < .15 * H] + [20])
        for l in caps:
            if text(l).strip()[:3].lower() not in ('fig', 'obr'): continue
            q = next((q for q in S if 0 < q['y'] - l['y'] < 1.4 * l['size'] and abs(q['x0'] - l['x0']) < 25), l); a0, a1 = min(l['x0'], q['x0']), max(l['x1'], q['x1'])      # a caption that crosses the middle belongs to both columns
            x0, x1 = ed if not two or a0 < mid - 12 < mid + 12 < a1 else (ed[0], mid - 2) if a1 < mid + 12 else (mid + 2, ed[1])
            top = max([p['bot'] for p in pr + [c for c in caps if c is not l] if p['bot'] < l['top'] and p['x0'] < x1 - 5 and p['x1'] > x0 + 5 and p['x1'] - p['x0'] > .5 * min(x1 - x0, (ed[1] - ed[0]) / (2.3 if two else 1))] + [hd]); top = max([top] + [p['bot'] for p in S if key(p) in body and top - 3 < p['top'] < top + .6 * p['size'] and x0 - 5 < p['x0'] and p['x1'] < x1 + 5]); rc = pymupdf.Rect(x0 - 4, top + 3, x1 + 4, l['top'] - 1)
            if rc.height < 40: continue
            ink = [pymupdf.Rect(i['bbox']) for i in B.d[n].get_image_info()] + [x['rect'] for x in B.d[n].get_drawings()]
            if any((k & rc).height > 8 or (k & rc).width > 30 for k in ink if k.intersects(rc)): cfg['image_regions'].append(dict(page=n, clip=[round(v, 1) for v in rc], alt=text(l).strip()[:200])); Z = [z for z in Z if z[0] != n or abs(z[1] & rc) < .3 * abs(z[1])]
    for n, r in Z:
        cp = sorted([l for l in B.P[n] if CAPT.match(text(l).strip()) and text(l).strip()[:3].lower() not in ('fig', 'obr') and l['bot'] > r.y0 - 70 and l['top'] < r.y1 + 45 and l['x0'] < r.x1 and l['x1'] > r.x0], key=lambda l: l['top'] - r.y1 + 30 if l['top'] > r.y1 - 3 else abs(r.y0 - l['bot']))
        cfg['image_regions'].append(dict(page=n, clip=[round(v, 1) for v in r], alt=text(cp[0]).strip()[:200] if cp else 'Table'))
def maths(cf, pages=None, every=False):
    """math.json with all formulas; numbered pictures of those without a transcript, or whole pages with frames"""
    c = json.load(open(cf, encoding='utf8')); wd = os.path.dirname(os.path.abspath(cf))
    if not c.get('math'): sys.exit('"math": true is not in book.json')
    B = Build(cf, keep=True); F = B.F; [B.figures(n, B.P[n], 300, draw=False) for n in range(len(B.P))]; hid = {id(l['eq']) for P in B.P for l in P if l.get('eq') and l.get('inpic')}
    F.save(); os.makedirs(f'{wd}/math', exist_ok=True)
    if pages: N = [int(p) for p in pages.split(',')]; print(F.pages(N, f'{wd}/math/pages.png')); return
    I = [it for it in F.items if it['kind'] == 'display' and not it.get('skip') and id(it) not in hid and c['start_page'] <= it['page'] <= c['end_page'] and (every or not it['tex'])]
    S = F.sheets(I); d, t, i, p = F.count(); print(f'{d} formulas on {p} pages, {t} transcribed, {i} fractions and roots inside lines'); print(f'to read: {len(I)}', *S, sep='\n  '); print('Write the TeX into "tex" of the same id in', f'{wd}/math.json')
def styles(cf, B=None):
    c = json.load(open(cf, encoding='utf8')); B = B or Book(c['pdf'], c, os.path.dirname(os.path.abspath(cf))); cnt = C(); ex = {}
    for n, P in enumerate(B.P):
        for l in P:
            if not l.get('running') and l.get('role') != 'math': k = key(l); cnt[k] += 1; ex.setdefault(k, []).append(f'p{n}:{text(l).strip()[:38]}')
    for k, v in cnt.most_common(): e = ex[k]; print(f"{c['styles'].get(k, '?'):8} {k:38} {v:5} lines  " + ' / '.join(e[i] for i in sorted({0, len(e) // 2, len(e) - 1})))

# ---------------------------------------------------------------- building
HEAD = re.compile(r'(\d+(?:\.\d+)*\.?|[A-H](?:\.\d+)+\.?|[A-H]\.?|[IVX]+\.)\s+(?=[^\W\d_])')
CAPT = re.compile(r'(Fig|FIG|Figure|FIGURE|Table|TABLE|Tab|Algorithm|Obr|Obrázek|Tabulka)\.?\s*(\d+|[IVX]+)\s*(?:[.:|]|$|(?=\())')
THEOREM = re.compile(r'(Theorem|Lemma|Proposition|Corollary|Definition|Remark|Example|Proof|Claim|Conjecture|Assumption|Věta|Lemma|Tvrzení|Důsledek|Definice|Poznámka|Příklad|Důkaz)\b', re.I)
class Text:
    def __init__(s, B): s.r = []; s.B = B
    def plain(s): return re.sub('\x00.*?\x00', '', ''.join(t for t, _ in s.r))
    def add(s, runs, mark=None):
        runs = [list(r) for r in runs if r[0]]
        while runs and not runs[0][0].strip(): runs.pop(0)
        if not runs: return
        runs[0][0] = runs[0][0].lstrip(); runs[-1][0] = runs[-1][0].rstrip(); mk = ''.join(f'\x00P{m}\x00' for m in mark or [])
        if not s.r: s.r = ([[mk, '']] if mk else []) + runs; return
        p = s.plain(); nt = ''.join(r[0] for r in runs); last = s.r[-1]; glued = True
        if re.search(r'[^\W_]-$', p):
            if not s.B.keep_hyphen(p, nt): last[0] = last[0].rstrip()[:-1]
        elif re.search(r'[—–/]$', p) and not p.endswith(' –'): pass
        else: last[0] += ' '; glued = False
        if mk and glued:       # page marker after the completed word
            m = re.match(r'[^\s—]*[\s—]?', runs[0][0]); runs[0][0] = runs[0][0][:m.end()] + mk + runs[0][0][m.end():]
        elif mk: runs.insert(0, [mk, ''])
        s.r += runs
    def html(s, nob=False):
        m = []; o = ''
        for t, f in s.r:
            if nob: f = f.replace('b', '')
            if m and m[-1][1] == f: m[-1][0] += t
            else: m.append([t, f])
        for t, f in m:
            t = esc(re.sub(r'\s+', ' ', t)); t = re.sub(r'(\. ){2,3}\.', lambda k: k.group(0).replace(' ', '\u00a0'), t)
            c = t.strip(' '); a = ' ' if t[:1] == ' ' else ''; z = ' ' if t[-1:] == ' ' and c else ''
            if re.sub('\x00[^M].*?\x00', '', c):
                if 'p' in f: c = f'<sup>{c}</sup>'
                if 'q' in f: c = f'<sub>{c}</sub>'
                if 's' in f: c = '\x00R' + c + '\x00' if re.fullmatch(r'\d{1,3}', c) else f'<sup>{c}</sup>'
                if 'c' in f: c = f'<span class="sc">{c}</span>'
                if 'i' in f: c = f'<em>{c}</em>'
                if 'b' in f: c = f'<strong>{c}</strong>'
            o += a + c + z
        return re.sub(' {2,}', ' ', o.replace('</em><em>', '').replace('</strong><strong>', ''))

def clean_jpeg(b):
    """Lossless. Kindle tools need a JFIF header, and Calibre recompresses every photo that carries EXIF, even with
    --mobi-keep-original-images: header first, EXIF/XMP/Photoshop blocks out, picture data and colour profile stay."""
    p = 2; Q = []
    while b[p] == 0xff and b[p + 1] != 0xda: k = int.from_bytes(b[p + 2:p + 4], 'big') + 2; Q.append((b[p + 1], b[p:p + k])); p += k
    if Q and Q[0][0] == 0xe0 and all(m not in (0xe1, 0xed) for m, _ in Q): return b
    return b[:2] + b'\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00' + b''.join(x for m, x in Q if m not in (0xe0, 0xe1, 0xed)) + b[p:]

class Build(Book):
    def __init__(s, cf, keep=False):
        s.c = c = json.load(open(cf, encoding='utf8')); s.wd = os.path.dirname(os.path.abspath(cf)); super().__init__(c['pdf'], c, s.wd)
        s.out = f'{s.wd}/out'
        if not keep: shutil.rmtree(s.out, ignore_errors=True)
        for p in ('META-INF', 'OEBPS/text', 'OEBPS/images', 'OEBPS/css'): os.makedirs(f'{s.out}/{p}', exist_ok=keep)
        s.rep = []; own = c.get('labels', {}); s.lab = {**LABELS['en'], **LABELS.get(re.split('[-_]', c['language'].lower())[0], {}), **own}
        if set(own) - set(LABELS['en']): s.note('LABELS unknown:', ', '.join(sorted(set(own) - set(LABELS['en']))), '| known:', ', '.join(LABELS['en']))
        s.cword = c.get('chapter_word', s.lab['chapter']); s.nhead = '|'.join(['notes', 'poznámky', re.escape(s.lab['notes'])])      # printed heading of the notes: ours replaces it
        
        for q in c.get('line_roles', []):
            r = pymupdf.Rect(q['clip'])
            for l in s.P[q['page']]:
                if l.get('role') != 'math' and r.contains(pymupdf.Point((l['x0'] + l['x1']) / 2, (l['top'] + l['bot']) / 2)): l['role'] = q['role']; l.pop('running', None)
        s.split_captions(); s.layout_roles(); s.bib = {}; s.article_roles(); s.W = C(); s.img = {}; s.docs = []; s.hyph = {}; s.src = C()
        for P in s.P:
            for l in P:
                w = re.findall(r"[^\W_]+(?:-[^\W_]+)*", text(l).rstrip())
                if text(l).rstrip().endswith('-'): w = w[:-1]
                for x in w: s.W[x.lower()] += 1
        z = C(l['size'] for P in s.P for l in P if s.role(l, 0) == 'body'); s.bz = z.most_common(1)[0][0] if z else 10
    def note(s, *a): s.rep.append(' '.join(map(str, a)))
    def split_captions(s):
        """caption_styles: styles also used in the text (italics), a caption only right below a picture"""
        cs = s.c.get('caption_styles', []); cr = {k for k, v in s.c['styles'].items() if v == 'credit'}
        if not cs: return
        for n, P in enumerate(s.P):
            I = [pymupdf.Rect(i['bbox']) for i in s.d[n].get_image_info() if i['bbox'][2] - i['bbox'][0] > 60]
            if not I: continue
            Q = []
            for l in P:
                pt = l.get('parts', []); cut = next((i for i in range(1, len(pt)) if (pt[i - 1]['x1'] < pt[i]['x0'] - 1 or cr & {key(pt[i - 1]), key(pt[i])}) and any((key(a) in cr or key(a) in cs) and key(b) not in cs and key(b) not in cr for a, b in ((pt[i - 1], pt[i]), (pt[i], pt[i - 1])))), None)
                if cut is None or l.get('running'): Q.append(l); continue
                for g in (pt[:cut], pt[cut:]):
                    o = dict(g[0], runs=[list(r) for q in g for r in q['runs']], x1=g[-1]['x1']); b = max(g, key=lambda q: len(text(q))); o['font'], o['size'] = b['font'], b['size']; Q.append(o)
            s.P[n] = P = Q
            for r in I:
                if any(abs(q.y0 - r.y1) < 4 and abs(q.x0 - r.x0) < 2 for q in I): continue      # not the lowest strip
                y = None
                for l in P:
                    if l['top'] < r.y1 - 6 or l.get('running') or l['x0'] < r.x0 - 12 or l['x1'] > r.x1 + 12 or key(l) in cr: continue
                    if y is None and (key(l) not in cs or l['top'] > r.y1 + 50) or y is not None and l['y'] - y > 1.35 * l['size']: break
                    l['role'] = 'caption'; y = l['y']
    def layout_roles(s):
        """body_captions: captions set like the text, found by their place beside or centred below a picture.
        indented_quotes: quotations set like the text, indented on both sides"""
        c = s.c; bc, iq = c.get('body_captions'), c.get('indented_quotes')
        if not bc and not iq: return
        rng = range(c['start_page'], c['end_page'] + 1); ok = lambda l, n: not l.get('running') and l['horiz'] and s.role(l, n) == 'body'; mode = lambda v: C(v).most_common(1)[0][0]
        E = {}
        for q in (0, 1):
            Z = [l for n in rng if n % 2 == q for l in s.P[n] if ok(l, n) and l['x1'] - l['x0'] > 150]
            if Z: E[q] = mode(round(l['x0']) for l in Z), mode(round(l['x1']) for l in Z)
        cov = lambda l, n: any(q['page'] == n and ('clip' not in q or pymupdf.Rect(q['clip']).contains(pymupdf.Point((l['x0'] + l['x1']) / 2, (l['top'] + l['bot']) / 2))) for q in c['image_regions'] + c['html_regions'])
        runs = {}
        for n in rng:
            a, z = E[n % 2]; T = [l for l in s.P[n] if ok(l, n) and not cov(l, n)]
            if bc:
                I = [pymupdf.Rect(i['bbox']) for i in s.d[n].get_image_info()] + [pymupdf.Rect(q['clip']) for q in c['image_regions'] if q['page'] == n and 'clip' in q]
                for r in [r for r in I if r.width > 60 and r.height > 50]:
                    for l in T:
                        if r.y0 - 2 < (l['top'] + l['bot']) / 2 < r.y1 + 3 and (l['x0'] > r.x1 - 3 or l['x1'] < r.x0 + 3): l['role'] = 'caption'
                    side = [l for l in T if l.get('role') == 'caption' and l['top'] > r.y0 - 4]; y = max((l['y'] for l in side), default=None); G = []; gap = False
                    for l in T:
                        if 'role' in l: continue
                        if y is not None and side and l['y'] > y and l['y'] - y < 1.35 * l['size'] and abs(l['x0'] - side[-1]['x0']) < 3 and l['x1'] < z - 8: l['role'] = 'caption'; y = l['y']; continue      # side caption running past the picture
                        if side or l['top'] < r.y1 - 6: continue
                        if not G and l['top'] > r.y1 + 32: break
                        if G and l['y'] - G[-1]['y'] > 1.35 * l['size']: gap = True; break
                        G.append(l)
                    if G and len(G) == len(T) and len(G) < 9 or G and len(G) < 9 and (gap or not any(l['x0'] < a + 2.5 and l['x1'] > z - 2.5 for l in G)) and all(abs((l['x0'] + l['x1']) / 2 - m) < 9 for m in [(G[0]['x0'] + G[0]['x1']) / 2] for l in G):
                        for l in G: l['role'] = 'caption'
            if iq:
                R = []; R0 = None
                for l in [l for l in T if 'role' not in l]:
                    if l['x0'] >= a + 9 and l['x1'] <= z - 8: R0 = R0 or []; R0.append(l)
                    else: R.append(R0); R.append(None); R0 = None
                R.append(R0); runs[n] = R
        good = lambda q: bool(q) and len(q) > 1
        for n, R in runs.items():
            for j, q in enumerate(R):
                if not q or not (good(q) or j == 0 and good((runs.get(n - 1) or [None])[-1]) or j == len(R) - 1 and good((runs.get(n + 1) or [None])[0])): continue
                x = E[n % 2][0] + 9 if len(q) == 1 else min(l['x0'] for l in q)
                pv = None
                for l in q:
                    t = text(l).strip()
                    if t.endswith(':') and l is not q[-1] and (pv is None or re.search(r'[.!?…]["”’)]*\d*$', pv)): pv = t; continue      # one-line paragraph that introduces the quotation
                    l['role'] = 'quote'; l['new'] = l['x0'] > x + 7; pv = t
    def role(s, l, n):
        if 'role' in l: return l['role']
        ps = s.c['page_styles'].get(str(n), {}); return ps.get(key(l)) or ps.get('*') or s.c['styles'].get(key(l), 'body')
    def keep_hyphen(s, prev, nxt):
        a = re.search(r'([^\W_]+(?:-[^\W_]+)*)-$', prev); b = re.match(r'([^\W_]+)', nxt)
        if not a or not b: return True
        A, b = a.group(1), b.group(1); al = A.split('-')[-1]; q = f'{A}|{b}'
        if q in s.c['hyphen_join']: return False
        if q in s.c['hyphen_keep']: return True
        if '-' in A: return True          # on-the-|job, four-month-|long
        if al.isupper() and b.isupper() and s.W[(al + b).lower()] > s.W[f'{al}-{b}'.lower()]: return False      # SOC-|CENT
        if not b[0].islower() or al[-1].isdigit() or al.isupper(): return True
        j = s.W[(al + b).lower()]; h = s.W[f'{al}-{b}'.lower()]; k = h > j
        if not j and not h: s.hyph[q] = 'joined (word seen nowhere else)' 
        return k
    # ---- papers
    def article_roles(s):
        """"article": numbered headings, captions, theorems and references are known by their words, not by their style"""
        c = s.c
        if not c.get('article'): return
        P0 = s.P[c['start_page']]; hd = [i for i, l in enumerate(P0) if l.get('role') == 'h1' and not l.get('running')]
        if hd and hd[0]:      # a line over the title goes under it
            pre = [l for l in P0[:hd[0]] if l['horiz'] and not l.get('running') and l.get('role') != 'math']; ids = set(map(id, pre)); [l.update(role='author') for l in pre]
            s.P[c['start_page']] = [l for l in P0[:hd[0]] if id(l) not in ids] + P0[hd[0]:hd[-1] + 1] + pre + P0[hd[-1] + 1:]
        rng = [n for n in range(c['start_page'], c['end_page'] + 1)]; Q = []; ro = False
        for n in rng:
            for l, k in s.order([l for l in s.P[n] if l['horiz'] and not l.get('running')], s.d[n].rect): Q.append((n, k, l))
        for i, (n, k, l) in enumerate(Q):
            t = text(l).strip(); r = s.role(l, n); bold = bool(l['runs']) and all('b' in st or not x.strip() or re.fullmatch('\x00.*\x00', x) for x, st in l['runs'])
            if r in ('h1', 'h2', 'h3') or (bold or t.isupper() and re.match(r'\d+\.\d', t)) and len(t) < 90 and r == 'body' and HEAD.match(t):
                m = HEAD.match(t); ro = ro or bool(re.match(r'I\.\s', t))
                if m: d = m.group(1).rstrip('.').count('.'); l['role'] = 'h3' if d > 1 else 'h2' if d == 1 or ro and re.fullmatch(r'[A-H]\.?', m.group(1)) else 'h1'
            if re.fullmatch(r'(\d+\.?\s*)?(abstract|abstrakt|summary|souhrn)[.:]?', t, re.I): l['role'] = 'h2'
            elif re.fullmatch(r'(references|bibliography|literatura|seznam literatury|references and notes|acknowledge?ments?|poděkování|appendix)', t, re.I) and (bold or r[0] == 'h' or t.isupper()): l['role'] = 'h1'
            if THEOREM.match(t) and l['runs'] and s.role(l, n) == 'body' and (set(l['runs'][0][1]) & set('bic') or l['runs'][0][0].strip().isupper()): l['thm'] = True
        i = 0
        while i < len(Q):      # captions: from "Figure 3." to the first wider gap
            n, k, l = Q[i]; i += 1
            if s.role(l, n) not in ('body', 'note', 'quote', 'caption') or not CAPT.match(text(l).strip()): continue
            l['role'] = 'caption'; l['cap0'] = True; g = None
            while i < len(Q):
                m, kk, q = Q[i]; d = q['y'] - l['y']
                if q.get('role') == 'math' or m != n or kk != k or abs(q['size'] - l['size']) > .6 or CAPT.match(text(q).strip()) or not 0 < d < (1.12 * g if g else 1.4 * l['size']): break
                q['role'] = 'caption'; g = max(g or 0, d); l = q; i += 1
            if g: [q.update(role='caption') for m, kk, q in Q if m == n and kk != k and 0 < q['y'] - l['y'] < 1.12 * g and abs(q['size'] - l['size']) < .6 and abs(q['x0'] - l['x0']) < 4 and q['x1'] < l['x1'] and q.get('role') != 'math' and not CAPT.match(text(q).strip())]      # its short last line, taken for a line of the column
        R = next((i for i in range(len(Q) - 1, -1, -1) if re.fullmatch(r'(\d+\.?\s*)?(references|bibliography|literatura|seznam literatury|references and notes)', text(Q[i][2]).strip(), re.I)), None)
        E = [(i, int(m.group(1) or m.group(2))) for i, (n, k, l) in enumerate(Q) for m in [re.match(r'\s*(?:\[(\d{1,3})\]|(\d{1,3})\.\s)', text(l))] if m and (R is None or i > R) and l.get('role') != 'math']
        best = []
        for a, (i, v) in enumerate(E):      # the longest list 1, 2, 3...
            if v != 1: continue
            run = [i]; w = 1
            for j, u in E[a + 1:]:
                if u == w + 1: run.append(j); w = u
            if len(run) >= len(best): best = run
        if len(best) > (2 if R is not None else 7): a = best[0]; new = {i: j + 1 for j, i in enumerate(best)}
        elif R is not None: a = R + 1; new = None
        else: return
        pv = None; X = collections.defaultdict(list); [X[n, k].append(l['x0']) for n, k, l in Q[a:] if s.role(l, n)[0] != 'h']; hang = sum(l['x0'] > min(X[n, k]) + 4 for n, k, l in Q[a:] if (n, k) in X) > .2 * (len(Q) - a)
        for i in range(a, len(Q)):
            n, k, l = Q[i]; r = s.role(l, n)
            if r[0] == 'h' or r in ('caption', 'math'):
                if r[0] == 'h' and i > a: break
                continue
            same = pv and pv[0] == n and pv[1] == k; d = l['y'] - pv[2]['y'] if same else 0
            if new and i > best[-1] and same and d > 1.7 * l['size']: break
            l['role'] = 'bib'
            if new and i in new: l['new'] = new[i]
            elif not new and (l['x0'] <= min(X[n, k]) + 4 if hang else not pv or same and d > 1.35 * l['size'] or re.search(r'\.\s*$', text(pv[2])) and pv[2]['x1'] < max(q['x1'] for m, kk, q in Q[a:] if m == n and kk == k) - 12): l['new'] = None
            pv = n, k, l
    def links(s, D):
        """[12], Eq. (3), Fig. 2 in the text -> links"""
        if s.F: s.F.anchors()
        if not s.F and not s.c.get('article'): return
        eq = {}; fg = {}; n = C()
        for f, t, b, H in D:
            for m in re.finditer('\x00M(\\d+)\x00', b):
                it = s.F.items[int(m.group(1))]
                for k, a in s.F.link.items():
                    if it.get('anchor') == a: eq[k] = f'{f}#{a}'
            if s.c.get('article'):
                for m in re.finditer(r'(?s)<figure id="([^"]+)">(?:(?!</figure>).)*?<figcaption>(.*?)</figcaption>', b):
                    q = CAPT.match(re.sub('<[^>]+>|\x00.*?\x00', '', m.group(2)).strip())
                    if q: fg.setdefault((q.group(1)[:3].lower(), q.group(2)), f'{f}#{m.group(1)}')
        bib = {str(k): f'c{v:02d}.xhtml#bib{k}' for k, v in s.bib.items()}; a = lambda u, t, k: (n.update([k]), f'<a href="{u}">{t}</a>')[1]
        def txt(t):
            if bib: t = re.sub(r'\[(\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*)\]', lambda m: '[' + re.sub(r'\d+', lambda q: a(bib[q.group(0)], q.group(0), 'citations') if q.group(0) in bib else q.group(0), m.group(1)) + ']', t)
            if eq: t = re.sub(r'(?i)(\b(?:eqs?\.?|equations?|rovnic\w*|vztah\w*|formulas?|formulae|inequality|inequalities|from|by|in|and|or|using|with|see|to|of|into)\s*|[,–-]\s*)\(([^()\s]{1,8})\)', lambda m: f'{m.group(1)}({a(eq[m.group(2)], m.group(2), "formulas")})' if m.group(2) in eq else m.group(0), t)
            if fg: t = re.sub(r'\b(Fig|Table|Tab|Algorithm|Obr|Tabulk|FIG|TABLE)(s?\.?|ures?|URE|áz\w+|\w{1,2})\s*(\d+|[IVX]+)\b', lambda m: a(fg[m.group(1)[:3].lower(), m.group(3)], m.group(0), 'figures') if (m.group(1)[:3].lower(), m.group(3)) in fg else m.group(0), t)
            return t
        for q in D:
            o = []; no = 0
            for w in re.split(r'(<[^>]+>|\x00[^\x00]*\x00)', q[2]):
                if w[:1] == '<':
                    if re.match(r'<(a|figcaption|h[1-6])\b', w): no += 1
                    elif re.match(r'</(a|figcaption|h[1-6])>', w): no -= 1
                    elif w.startswith('<p'): no = 9 if 'class="bib"' in w else 0
                    elif w == '</p>': no = 0
                o.append(w if w[:1] in ('<', '\x00') or no else txt(w))
            q[2] = ''.join(o)
        if s.c.get('article'): s.note('LINKS made:', ', '.join(f'{v} {k}' for k, v in n.items()) or 'none', '| references', len(s.bib), '| numbered formulas', len(eq), '| figures and tables', len(fg))
    def formula_report(s, imgs):
        F = s.F; d, t, i, p = F.count(); lost = F.save(); ok = sum(1 for it in F.items if it['kind'] == 'display' and it['tex'] and not it.get('skip') and F.ml(it))
        s.note(f'FORMULAS: {d} on lines of their own on {p} pages ({sum(not it.get('skip') and it['kind'] == 'display' and not F.ml(it) for it in F.items)} only as pictures, {len({it['id'] for it, k in imgs.values() if k})} divided for small screens), {i} fractions and roots inside lines | transcribed {t}, of them good {ok}')
        for it in F.items:
            if it.get('skip'): continue
            if it.get('bad'): s.note('FORMULA stays a picture,' if it['kind'] == 'display' else 'FORMULA stays in one line,', it['id'], it['bad'])
            if it['kind'] == 'display' and it.get('words', 0) > 2 and not it.get('tex'): s.note('FORMULA with many words, maybe text, page', it['page'], it['id'])
        if lost: s.note('FORMULA decisions in math.json that fit no place in the PDF any more:', lost)
    # ---- images
    def store(s, im, name, frac=1):
        """frac = share of the text column in print. Small pictures get transparent side margins, so that
        readers which stretch every image to the column keep them small and centred."""
        if frac < .8:
            w = round(im.width / max(.25, frac)); x = (w - im.width) // 2; name += '.png'; t = im.convert('RGB').resize((64, 64))
            if im.mode in ('1', 'L') or all(max(q) - min(q) < 10 for q in (t.getpixel((a, b)) for a in range(64) for b in range(64))):
                # grey palette with one transparent entry: a third of the size of RGBA, and Kindle tools accept it
                c = Image.new('P', (w, im.height), 255); c.putpalette([v for v in range(256) for _ in range(3)]); g = im.convert('L').point(lambda v: min(v, 254)); g2 = Image.frombytes('P', g.size, g.tobytes()); c.paste(g2, (x, 0)); c.save(f'{s.out}/OEBPS/images/{name}', optimize=True, transparency=255)
            else: c = Image.new('RGBA', (w, im.height), (255, 255, 255, 0)); c.paste(im.convert('RGBA'), (x, 0)); c.save(f'{s.out}/OEBPS/images/{name}', optimize=True)
            im = c
        else: name += '.jpg'; im.convert('L' if im.mode in ('1', 'L') else 'RGB').save(f'{s.out}/OEBPS/images/{name}', quality=90)
        s.img[name] = im.size; return name
    def render(s, n, clip, name, frac=1, rot=0, png=True):
        r = pymupdf.Rect(clip); z = min(5, 1700 / max(r.width, r.height)); p = s.d[n].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r); im = Image.frombytes('RGB', (p.width, p.height), p.samples)
        if rot: im = im.rotate(rot, expand=True)
        if frac < .8 or not png: return s.store(im, name, frac)
        name += '.png'; g = im.convert('L'); gray = max(x for _, x in ImageOps.grayscale(im).getcolors() or [(0, 0)]) >= 0 and all(abs(a - b) < 12 for a, b, _ in im.resize((60, 60)).get_flattened_data()) if hasattr(im, 'get_flattened_data') else False
        (g.quantize(16) if gray else im.quantize(128)).save(f'{s.out}/OEBPS/images/{name}', optimize=True); s.img[name] = im.size; return name
    def raw(s, n, i, name, frac):
        try: r = s.d.extract_image(i['xref']); im = Image.open(io.BytesIO(r['image'])); im.load()
        except Exception: return s.render(n, i['bbox'], name, frac, png=False)
        m = i['transform']; plain = m[0] > 0 and m[3] > 0 and abs(m[1]) < .1 and abs(m[2]) < .1
        if not plain or r.get('smask') or im.mode not in ('L', 'RGB') or i.get('cs-name', '').startswith(('Indexed', 'Sep')): return s.render(n, i['bbox'], name, frac, png=False)
        if frac >= .8 and r['ext'] in ('jpeg', 'jpg'):
            b = clean_jpeg(r['image'])
            open(f'{s.out}/OEBPS/images/{name}.jpg', 'wb').write(b); s.img[name + '.jpg'] = im.size; return name + '.jpg'
        return s.store(im, name, frac)
    def figures(s, n, L, col, draw=True):
        """-> [(y, [names], rect)], lines swallowed by pictures are flagged"""
        pg = s.d[n]; R = pg.rect; F = []; k = 0; A = abs(R)
        for q in [x for x in s.c['image_regions'] if x['page'] == n]:
            if 'clip' in q: r = pymupdf.Rect(q['clip'])
            else:                 # whole figure page: everything except running heads and captions
                r = pymupdf.Rect()
                for l in L:
                    if s.role(l, n) not in ('capt_', 'credit') and not (q.get('caption') and text(l).strip() in q['caption']): r |= pymupdf.Rect(l['x0'], l['top'], l['x1'], l['bot'])
                for x in [x['rect'] for x in pg.get_drawings() if x.get('color') not in (None, (1, 1, 1)) or x.get('fill') not in (None, (1, 1, 1))] + [pymupdf.Rect(i['bbox']) for i in pg.get_image_info()]:
                    if not x.is_empty and abs(x) < .9 * A: r |= x
                r = (r + (-3, -3, 3, 3)) & R
            k += 1; w = (r.height if q.get('rot') else r.width) / col
            F.append(dict(rect=r, name=draw and s.render(n, r, f'p{n}-{k}', min(1, q.get('frac', w)), q.get('rot', 0), png=not q.get('photo')), alt=q.get('alt'), cap=q.get('caption')))
        for q in [x for x in s.c['html_regions'] if x['page'] == n]:      # hand-written HTML (tables) instead of the printed area
            F.append(dict(rect=pymupdf.Rect(q['clip']), html=open(os.path.join(s.wd, q['file']), encoding='utf8').read()));
        def hit(r): return any(abs(r & f['rect']) > .5 * abs(r) for f in F)
        I = []
        for i in sorted(pg.get_image_info(xrefs=True), key=lambda i: (round(i['bbox'][0]), i['bbox'][1])):      # photos stored as horizontal strips
            a = I[-1]['bbox'] if I else None; b = i['bbox']
            if a and abs(a[0] - b[0]) < 1.5 and abs(a[2] - b[2]) < 1.5 and -4 < b[1] - a[3] < 1.5 and b[2] - b[0] > 60 and i['xref'] not in s.c['drop_images']: I[-1] = {**I[-1], 'bbox': (min(a[0], b[0]), a[1], max(a[2], b[2]), b[3]), 'strips': True}
            else: I.append(i)
        I.sort(key=lambda i: i.get('number', 0))
        for i in I:
            r = pymupdf.Rect(i['bbox']) & R
            if r.is_empty or r.width < 24 or r.height < 24 or hit(r) or i['xref'] in s.c['drop_images']: continue
            over = [l for l in L if pymupdf.Rect(l['x0'], l['top'], l['x1'], l['bot']) in r + (-1, -1, 1, 1)]; k += 1
            if abs(r) > .85 * A and sum(len(text(l)) for l in over) > 400: draw and s.note('BACKGROUND image ignored, page', n); continue
            cp = [l['top'] for l in L if s.role(l, n) in ('caption', 'credit') and r.y0 + .6 * r.height < l['top'] < r.y1 - 2 and l['x0'] < r.x1 and l['x1'] > r.x0]
            if cp: r = pymupdf.Rect(r.x0, r.y0, r.x1, min(cp) - 1)      # picture frame is larger than the visible part and runs under its caption
            frac = min(1, r.width / col); nm = draw and (s.render(n, r, f'p{n}-{k}', frac, png=False) if over or cp or i.get('strips') else s.raw(n, i, f'p{n}-{k}', frac))
            F.append(dict(rect=r, name=nm))
        # white, unstroked shapes are invisible page frames, not figures
        vis = [x for x in pg.get_drawings() if x.get('color') not in (None, (1, 1, 1)) or x.get('fill') not in (None, (1, 1, 1))]
        try: cl = pg.cluster_drawings(drawings=vis, x_tolerance=8, y_tolerance=8) if vis else []
        except Exception: cl = []
        for r in cl:
            if r.width < .3 * R.width or r.height < .08 * R.height or abs(r) > .9 * A or hit(r): continue
            ins = [l for l in L if pymupdf.Rect(l['x0'], l['top'], l['x1'], l['bot']) in r + (-3, -3, 3, 3)]
            if sum(len(text(l)) for l in ins if s.role(l, n) in ('body', 'note', 'quote')) > 250:
                if len(ins) < .7 * len(L): draw and s.note('BOXED text or table kept as text, check page', n, [round(v) for v in r])
                continue
            k += 1; F.append(dict(rect=r + (-3, -3, 3, 3), name=draw and s.render(n, r + (-3, -3, 3, 3), f'p{n}-{k}', min(1, r.width / col)))); draw and s.note('VECTOR figure rendered as image, check page', n, [round(v) for v in r])
        for l in L:
            if any(pymupdf.Rect(l['x0'], l['top'], l['x1'], l['bot']) in f['rect'] + (-3, -3, 3, 3) for f in F): l['inpic'] = True
        return F
    # ---- reading order
    def order(s, L, R):
        B = [l for l in L if l['x1'] - l['x0'] > 20]; mid = R.width / 2
        a = sum(l['x1'] < mid + 4 for l in B); b = sum(l['x0'] > mid - 6 for l in B); x = len(B) - a - b
        if not (a > 6 and b > 6 and x < .3 * len(B)): return [(l, 0) for l in L]
        o = []; l_ = []; r_ = []
        for l in L:
            if l['x0'] > mid - 6: r_.append((l, 2))
            elif l['x1'] < mid + 4: l_.append((l, 1))
            else: o += l_ + r_ + [(l, 0)]; l_ = []; r_ = []
        return o + l_ + r_
    # ---- main flow
    def flow(s):
        c = s.c; s.sec = []; s.cur = None; s.t = None; s.kind = None; s.figs = []; s.marks = []; s.inhtml = set(); s.chap = ''; py = None; skip = set()
        e = c.get('endnote_pages'); s.endp = set(range(e[0], e[1] + 1)) if e else set(); s.dest = None; s.fn = []
        s.fsym = {n: {m.group(0) for l in s.P[n] if not l.get('running') and s.role(l, n) == 'footnote' for m in [re.match(r'[*†‡§]+', text(l).strip())] if m} for n in range(len(s.P))}
        own = {n: set(v) for n, v in s.fsym.items()}      # a mark may stand on the page before or after its note
        for n in own: s.fsym[n] = own[n] | own.get(n - 1, set()) | own.get(n + 1, set())
        for a in c['skip_pages']: skip |= set(range(a[0], a[1] + 1)) if isinstance(a, list) else {a}
        s.skipped = [n for n in range(len(s.P)) if n in skip or not c['start_page'] <= n <= c['end_page']]
        s.ql = collections.defaultdict(C)
        for n in range(c['start_page'], c['end_page'] + 1):
            for a, z in zip(s.P[n], s.P[n][1:]):
                if s.role(a, n) == s.role(z, n) in ('quote', 'note') and a['size'] == z['size'] and a['size'] * .9 < z['y'] - a['y'] < a['size'] * 1.7: s.ql[a['size']][round(z['y'] - a['y'], 1)] += 1
        s.ql = {k: v.most_common(1)[0][0] for k, v in s.ql.items()}
        mg = {q: C(round(l['x0']) for n in range(c['start_page'] + (c['start_page'] + q) % 2, c['end_page'] + 1, 2) if n not in skip for l in s.P[n] if not l.get('running') and s.role(l, n) == 'body') for q in (0, 1)}; mg = {q: v.most_common(1)[0][0] for q, v in mg.items() if v}
        for n in range(c['start_page'], c['end_page'] + 1):
            if n in skip: continue
            R = s.d[n].rect; L = [l for l in s.P[n] if not l.get('running')]
            bl = [l for l in L if s.role(l, n) == 'body' and l['x1'] - l['x0'] > .2 * R.width] or L; idx = n in c['index_pages']
            col = max(40, max((l['x1'] for l in bl), default=R.width) - min((l['x0'] for l in bl), default=0)); s.marks.append(n)
            F = s.figures(n, L, col); L = [l for l in L if not l.get('inpic')]
            for l in [l for l in L if not l['horiz']]: s.note('ROTATED text dropped, use image_regions, page', n, text(l)[:40])
            L = [l for l in L if l['horiz'] and s.role(l, n) != 'skip']; s.aft = s.F is not None and getattr(s, 'aft', False); pr = None
            for f in F: f['caps'] = []
            H = lambda l: f['rect'].x0 - 40 < (l['x0'] + l['x1']) / 2 < f['rect'].x1 + 40
            rest = []; last = None; pc_ = None
            for l in L:                       # captions go to the nearest picture, below it first
                if l.get('role') == 'caption' and pc_ and 2 < l['y'] - pc_[0]['y'] < 1.35 * l['size'] and l['x0'] < pc_[0]['x1'] and l['x1'] > pc_[0]['x0']: pc_[1]['caps'].append(l); pc_ = l, pc_[1]      # one caption stays with one picture
                elif s.role(l, n) in ('caption', 'credit') and [f for f in F if 'html' not in f]:
                    f = min([f for f in F if 'html' not in f], key=lambda f: (0 if l['top'] >= f['rect'].y1 - 6 else 40) + max(l['top'] - f['rect'].y1, f['rect'].y0 - l['bot'], 0) + (0 if f['rect'].x0 - 40 < (l['x0'] + l['x1']) / 2 < f['rect'].x1 + 40 else 200)); f['caps'].append(l); pc_ = l, f
                else: rest.append(l)
            items = [(l, k) for l, k in s.order(rest, R)]; ys = sorted(((f['rect'].y0, f) for f in F), key=lambda q: q[0])
            left = {}                          # left edge of each column = most common line start
            for k in (0, 1, 2):
                X = C(round(l['x0']) for l, q in items if q == k and s.role(l, n) == 'body'); 
                if X: m = X.most_common(1)[0][1]; left[k] = min(x for x, v in X.items() if v >= max(2, .35 * m)) if m > 1 else min(X)
            if 0 in left and left[0] > mg.get(n % 2, left[0]) + 8 and not (c.get('article') and 1 in left): left[0] = mg[n % 2]      # page made mostly of an indented list
            right = {k: max((l['x1'] for l, q in items if q == k and s.role(l, n) == 'body'), default=0) for k in (0, 1, 2)}
            gaps = [b[0]['y'] - a[0]['y'] for a, b in zip(items, items[1:]) if a[1] == b[1] and 0 < b[0]['y'] - a[0]['y'] < 40]; lead = C(round(g) for g in gaps).most_common(1)[0][0] if gaps else 14
            W = {}                             # text beside a picture has its own edges
            for f in F:
                z = [f['rect']] + [pymupdf.Rect(l['x0'], l['top'], l['x1'], l['bot']) for l in f['caps']]; z = pymupdf.Rect(min(q.x0 for q in z), min(q.y0 for q in z), max(q.x1 for q in z), max(q.y1 for q in z))
                G = [l for l, k in items if k == 0 and l['bot'] > z.y0 and l['top'] < z.y1 and (l['x0'] > z.x1 - 3 or l['x1'] < z.x0 + 3) and s.role(l, n) == 'body']
                if len(G) > 3:
                    X = C(round(l['x0']) for l in G); q = X.most_common(1)[0][1]; e = (min(x for x, v in X.items() if v >= max(2, .35 * q)) if q > 1 else min(X), max(l['x1'] for l in G)); W.update({id(l): e for l in G})
            edge = lambda l, k: W.get(id(l)) or (left.get(k), right[k])
            prev = None; pc = None
            hp0 = next((a.get('from_y', 0) if isinstance(a, dict) else 0 for a in c.get('hanging_pages', []) if (a['page'] == n if isinstance(a, dict) else a[0] <= n <= a[1] if isinstance(a, list) else a == n)), None)
            for j, (l, k) in enumerate(items):
                nx = next((q for q, kk in items[j + 1:j + 2] if kk == k), None)
                while ys and ys[0][0] <= l['y'] and k != 2 or ys and k == 0 and ys[0][0] <= l['y']: s.fig(n, ys.pop(0)[1])
                r = 'index' if idx and s.role(l, n) in ('body', 'note', 'quote') else s.role(l, n); t = text(l).strip(); gap = l['y'] - prev['y'] if prev and pc == k else 0; runs = [list(x) for x in l['runs']]
                if r == 'math':
                    if pr == 'footnote' and s.fn or s.kind == 'note': l['eq']['flat'] = True; (s.fn[-1]['t'] if pr == 'footnote' else s.t).add(runs); prev = l; continue
                    if s.held: s.settle()
                    s.nofl = True; s.close(); s.nofl = False      # pictures wait until the paragraph is really over
                    if not s.sec: s.section(c['title'], n)
                    s.sec[-1]['out'].append(('raw', ''.join(f'<div>\x00P{m}\x00</div>\n' for m in s.take()) + runs[0][0])); s.aft = True; prev = None; continue
                pr = r
                if r == 'footnote': s.foot(t, runs, n); continue
                if s.held and (r != 'note' or n in s.endp or CHAP.fullmatch(t)):      # text after a numbered note
                    if r in ('body', 'quote') and n not in s.endp and not CHAP.fullmatch(t): prev, pc = s.resume(n); gap = l['y'] - prev['y'] if prev and pc == k else 0
                    else: s.settle()
                if n in s.endp and CHAP.fullmatch(t):
                    s.close(); num = CHAP.fullmatch(t).group(2); s.dest = next((x for x in s.sec if re.match(rf'(?:chapter|kapitola|{re.escape(s.cword)}) {num}\b', x['title'], re.I)), None)
                    if not s.dest: s.note('ENDNOTES for an unknown chapter, page', n, t)
                    continue
                if n in s.endp and r == 'h1': s.close(); l['nhead'] = bool(re.fullmatch(s.nhead, t, re.I)); continue
                if n not in s.endp and s.dest: s.close(); s.dest = None
                if r in ('body', 'quote') and s.fsym.get(n): runs = [[re.sub(r'[*†‡§]+', lambda m: f'\x00S{n}:{m.group(0)}\x00' if m.group(0) in s.fsym[n] else m.group(0), q), st] for q, st in runs]
                if CHAP.fullmatch(t) and r in ('body', 'h1', 'h2', 'h3', 'quote'): r = 'chapnum'
                if r == 'h1' and re.fullmatch(r'\d{1,2}', t): r = 'chapnum'; t = f"{s.cword} {t}"
                if re.fullmatch(r'(\*\s*){2,5}', t): s.start('sep', runs, n); s.close()
                elif r in ('h1', 'h2', 'h3'):
                    if s.kind == r and prev and 0 < gap < 2.6 * max(l['size'], prev['size']):
                        if r == 'h1' and prev['size'] - l['size'] >= 1 and re.search(r'\w\s*$', s.t.plain()): s.t.r[-1][0] = s.t.r[-1][0].rstrip() + ':'      # smaller second line = subtitle
                        s.t.add(runs, s.take())
                    else: s.start(r, runs, n)
                elif r == 'chapnum': s.close(); s.chap = (s.chap + ' ' + t).strip()
                elif r == 'author': s.start('author', runs, n)
                elif r == 'bib':
                    if 'new' in l or s.kind != 'bib': s.start('bib', runs, n); s.t.no = l.get('new')
                    else: s.t.add(runs, s.take())
                elif any(q['page'] == n and q['clip'][1] <= l['y'] <= q['clip'][3] for q in c.get('verse_regions', [])):      # keep printed lines
                    if s.kind == 'verse' and 0 < gap < 1.25 * s.ql.get(l['size'], lead): s.t.r.append(['\x00B\x00', '']); s.t.add(runs, s.take())
                    else: s.start('verse', runs, n)
                elif r == 'drop': s.close(); s.dropcap = t
                elif r == 'note':
                    m = re.match(r'(\d{1,3})(?:[.)]\s*|\s+)(?=\S)' if n not in s.endp else r'(\d{1,3})\.\s+(?=\S)', t)
                    if not m and 's' in runs[0][1] and runs[0][0].strip().isdigit(): m = re.match(r'(\d{1,3})\s*', t)
                    if m and s.nextnote(int(m.group(1))) and not (int(m.group(1)) == 1 and s.kind == 'note' and not re.match(r'1[.)]', t)):
                        k0 = len(m.group(0)); s.hold(n, prev, pc); s.start('note', runs, n); s.notenum = int(m.group(1)); s.cut(s.t, k0)
                    elif s.kind == 'note' or (s.sec and s.ns()['notes'] and s.kind != 'h1'): s.t.add(runs, s.take()) if s.kind == 'note' else (s.hold(n, prev, pc), s.resume_note(runs))
                    elif re.fullmatch(rf'note|endnotes?|{s.nhead}', t, re.I): s.close(); l['nhead'] = True
                    else: s.para('quote', l, runs, n, gap, lead, left.get(k), right[k], prev)
                elif r == 'index':
                    if getattr(s, 'ixn', None) != n: s.ixn = n; s.ix = {kk: min(q['x0'] for q, z in items if z == kk) for kk in {z for _, z in items}}      # left and right pages have different margins
                    if c.get('index_hang') and s.ixn == n and not s.ix.get('b'):      # same margin on all pages of a side, also where a column holds sub-entries only
                        M = R.width / 2 - 6; X = [q['x0'] for m in c['index_pages'] if m % 2 == n % 2 for q in s.P[m] if not q.get('running')]; lo = min(X); hi = min(x for x in X if x > M); s.ix = {0: lo, 1: lo, 2: hi, 'b': 1}
                    if c.get('index_hang') and s.kind == 'index' and l['x0'] - s.ix.get(k, l['x0']) - s.ixo > c['index_hang']: s.t.add(runs, s.take())
                    elif not c.get('index_hang') and s.kind == 'index' and l['x0'] > s.ix.get(k, l['x0']) + 3 and not re.search(r'\d$|:$', s.t.plain()) or not c.get('index_hang') and s.kind == 'index' and (re.match(r'\d{1,4}([–-]\d{1,4})?(,|$|\s*\()', t) or s.t.plain().count('(') > s.t.plain().count(')')): s.t.add(runs, s.take())
                    else:
                        if s.kind != 'index' or k not in s.ix or l['x0'] < s.ix[k]: s.ix = {**getattr(s, 'ix', {}), k: min(q['x0'] for q, kk in items if kk == k)}
                        s.start('index', runs, n); s.ixo = l['x0'] - s.ix[k]; s.lev = min(3, round(s.ixo / 9))
                elif r in ('caption', 'credit'): s.start('capt', runs, n) if s.kind != 'capt' else s.t.add(runs, s.take())
                elif re.fullmatch(s.nhead, t, re.I): s.close(); l['nhead'] = True
                elif hp0 is not None and l['y'] > hp0: 
                    hm = min(q['x0'] for q, _ in items); hi = C(round(q['x0'] - hm) for q, _ in items if 12 < q['x0'] - hm < 60).most_common(1)
                    if s.kind == 'hang' and l['x0'] - hm > (hi[0][0] - 4 if hi else 3): s.t.add(runs, s.take())
                    else: s.start('hang', runs, n); s.hx = None
                elif s.kind == 'hang' and s.hx and abs(l['x0'] - s.hx) < 3 and (not prev or gap < 1.5 * lead) and not ITEM.match(t): s.t.add(runs, s.take())
                elif r != 'quote' and nx and not BUL.match(t) and (ITEM.match(t) or s.kind != 'p' or re.search(r'[.!?:,]\W*\d*$', s.t.plain())) and s.role(nx, n) == r and l['x0'] - (edge(l, k)[0] or l['x0']) > .7 * l['size'] and id(l) not in W and 7 < nx['x0'] - l['x0'] < 60 and nx['y'] - l['y'] < 1.2 * lead and not ITEM.match(text(nx)): s.start('hang', runs, n); s.hx = nx['x0']
                else: s.para('quote' if r == 'quote' else 'p', l, runs, n, gap, lead, *edge(l, k), prev, edge(prev, k) if prev and pc == k else None)
                prev = l; pc = k; s.aft = False
            for _, f in ys: s.fig(n, f)
        s.settle(); s.close(); s.flush()
    hx = None; dropcap = ''; notenum = 0; lev = 0; aft = False; nofl = False
    def take(s): m = [n for n in s.marks if n not in s.inhtml]; s.marks = []; return m      # pages anchored inside hand-written HTML are left out
    def cut(s, T, k):
        while k > 0 and T.r:
            if T.r[0][0].startswith('\x00'): mk = T.r.pop(0); s.cut(T, k); T.r.insert(0, mk); return
            q = T.r[0][0]; T.r[0][0] = q[k:]; k -= len(q)
            if not T.r[0][0]: T.r.pop(0)
    def nextnote(s, v):
        if s.c.get('article') and not s.dest:      # numbered through the paper, the first ones may be * and †
            p = getattr(s, 'lastart', 0); ok = p < v <= p + (3 if p else 9)
            if ok: s.lastart = v
            return ok
        p = s.ns()['lastnote'] if s.sec else 0; return v == p + 1 or v == 1 and not s.dest or p < v <= p + 3
    def ns(s): return s.dest or s.sec[-1]      # section that gets the notes: endnotes at the back go to their chapter
    def foot(s, t, runs, n):      # *, † notes at the foot of the page; the paragraph above goes on
        m = re.match(r'[*†‡§]+', t)
        if m: T = Text(s); T.add(runs); s.cut(T, len(m.group(0))); T.r[0][0] = T.r[0][0].lstrip(); s.fn.append(dict(sym=m.group(0), n=n, t=T))
        elif s.fn and n - s.fn[-1]['n'] < 2: s.fn[-1]['t'].add(runs)
        else: s.note('FOOTNOTE without a mark, page', n, t[:60])
    def resume_note(s, runs):      # a note continued on the next page, after body text
        q = s.ns()['notes'][-1]; s.close_only(); q['t'].add(runs)
    def close_only(s): s.close()
    # a numbered note at the foot of the page interrupts the paragraph above it, which may go on after the note
    held = None
    def hold(s, n, prev, pc):
        if s.kind not in ('p', 'quote', 'li', 'hang') or n in s.endp: return
        if not s.sec: s.section(s.c['title'], s.t.n)
        s.held = dict(t=s.t, kind=s.kind, figs=s.figs, n=n, prev=prev, pc=pc); s.t = None; s.kind = None; s.figs = []
    def resume(s, n):      # text follows: back to the paragraph, para() decides whether it goes on. -> its last line, if on this page
        s.close(); h = s.held; s.held = None; s.t = h['t']; s.kind = h['kind']; s.figs = h['figs'] + s.figs
        return (h['prev'], h['pc']) if h['n'] == n else (None, None)
    def settle(s):         # a heading, the end...: the paragraph ended before the note; pictures met since then stay for what comes next
        if not s.held: return
        h = s.held; s.held = None; now = s.t, s.kind, s.figs; s.t = h['t']; s.kind = h['kind']; s.figs = h['figs']; s.close(); s.t, s.kind, s.figs = now
    def start(s, kind, runs, n):
        s.close(); s.kind = kind; s.t = Text(s); s.t.n = n
        if s.dropcap and kind in ('p', 'quote'): runs[0][0] = s.dropcap + runs[0][0].lstrip(); s.dropcap = ''
        s.t.add(runs, s.take())
    def para(s, kind, l, runs, n, gap, lead, left, right, prev, pe=None):
        t = text(l).strip(); off = l['x0'] - (left if left is not None else l['x0']); m = BUL.match(t)
        if m: s.start('li', runs, n); s.cut(s.t, len(m.group(0))); s.lix = l['x0']; return
        cont = s.t is not None and s.kind in (kind, 'li')
        if cont and s.kind == 'li' and not (l['x0'] > s.lix + 3 and gap < 1.35 * lead): cont = False
        if cont and s.kind == kind:
            p = s.t.plain().rstrip(); ended = bool(re.search(r'[.!?:]["”’)\]]*\d*$', p))
            if gap > 1.45 * lead: cont = not ended and p[-1:] == '-'
            elif kind == 'p' and l['size'] * .7 < off < 60: cont = not ended and (not prev or abs(prev['x0'] - l['x0']) < 2 and prev['x1'] > right - .15 * (right - (left or 0)))
            elif kind == 'p' and prev and gap > 0 and ended and prev['x1'] < (pe or (left, right))[1] - .25 * ((pe or (left, right))[1] - ((pe or (left, right))[0] or 0)): cont = False
            if prev and pe and abs(l['y'] - prev['y']) < 1 and l['x0'] > prev['x1'] and kind == 'p': cont = True      # loosely set words of one row
        if cont and s.kind == kind == 'quote' and prev and gap > 1.15 * s.pitch(n, l['size'], lead) and p[-1:] != '-': cont = False
        if kind == 'quote' and prev and re.match('[—–]', t) and l['x0'] - prev['x0'] > 12: cont = False      # attribution
        if l.get('new') and kind == 'quote' or l.get('thm'): cont = False
        if cont: s.t.add(runs, s.take())
        else:
            go = s.aft and kind == 'p' and (t[:1].islower() or off < .7 * l['size'])      # the sentence goes on after a formula
            if t[:1].islower() and kind == 'p' and not go: s.note('PARAGRAPH starts lowercase, page', n, t[:60])
            s.start(kind, runs, n); s.t.cls = 'thm' if l.get('thm') else 'cont' if go else ''
    def pitch(s, n, z, lead):      # line pitch of quoted text: the tightest on the page, since notes of the same size may be set looser
        g = [b['y'] - a['y'] for a, b in zip(s.P[n], s.P[n][1:]) if a['size'] == b['size'] == z and z * .9 < b['y'] - a['y'] < z * 1.7]
        if not g: return s.ql.get(z, lead)
        if s.c.get('article') and len(g) > 4: return sorted(g)[len(g) // 2]
        g = sorted(v for v in g if v < 1.15 * min(g)); return min(g[len(g) // 2], s.ql.get(z, lead))      # middle of the tight group: baselines may jitter
    def section(s, title, n):
        s.sec.append(dict(title=title, n=n, out=[], notes=[], lastnote=0, heads=[])); return s.sec[-1]
    def close(s):
        if s.t is None: s.flush(); return
        T, k = s.t, s.kind; s.t = None; s.kind = None
        if k == 'h1':
            h = T.html(nob=True); ch = s.chap; s.chap = ''
            if ch: h = f'{esc(ch.title() if ch.isupper() else ch)}. {h}'
            x = s.section(re.sub('<.*?>|\x00.*?\x00', '', h), T.n); x['out'].append(('raw', f'<h1>{h}</h1>')); s.flush(); return      # pictures met under the title belong to the new section
        if not s.sec: s.section(s.c['title'], T.n)
        x = s.sec[-1]
        if k == 'note': x = s.ns(); x['notes'].append(dict(num=s.notenum, t=T, n=T.n)); x['lastnote'] = s.notenum; return
        if k in ('h2', 'h3'):
            i = f"s{len(x['heads']) + 1}"; h = T.html(nob=True); x['heads'].append((int(k[1]), i, re.sub('<.*?>|\x00.*?\x00', '', h))); x['out'].append(('raw', f'<{k} id="{i}">{h}</{k}>'))
        elif k == 'index': x['out'].append(('index', f'<p class="ix{s.lev}">{T.html()}</p>'))
        elif k == 'capt': x['out'].append(('raw', f'<p class="tabcap">{T.html()}</p>')); s.note('CAPTION without a picture, page', T.n, T.plain()[:60])
        elif k == 'bib':
            no = getattr(T, 'no', None); a = ''
            if no and no not in s.bib: s.bib[no] = len(s.sec); a = f' id="bib{no}"'
            x['out'].append(('raw', f'<p class="bib"{a}>{T.html()}</p>'))
        elif k == 'p' and getattr(T, 'cls', ''): x['out'].append(('raw', f'<p class="{T.cls}">{T.html()}</p>'))
        elif k == 'quote' and re.match('[—–]', T.plain()): x['out'].append(('quote', f'<p class="attrib">{T.html()}</p>'))
        else: x['out'].append(({'p': 'raw', 'author': 'raw', 'hang': 'raw', 'sep': 'raw'}.get(k, k), {'p': '<p>%s</p>', 'author': '<p class="author">%s</p>', 'li': '<li>%s</li>', 'quote': '<p>%s</p>', 'verse': '<p class="verse">%s</p>', 'hang': '<p class="hang">%s</p>', 'sep': '<p class="sep">%s</p>'}[k] % T.html()))
        s.flush()
    def flush(s):
        if s.figs and s.sec and not s.held and not s.nofl: s.sec[-1]['out'] += [('raw', f) for f in s.figs]; s.figs = []
    def fig(s, n, f):
        pre = ''.join(f'\x00P{m}\x00' for m in s.take()) if s.t is None and not s.held or s.kind in ('h1', 'h2', 'h3') else ''      # a page of pictures only: its page anchor goes with the picture, not to the next text (maybe another chapter)
        if 'html' in f:
            s.inhtml |= {int(m) for m in re.findall('\x00P(\\d+)\x00', f['html'])}
            s.figs.append((f'<div>{pre}</div>\n' if pre else '') + f['html'])
            if s.t is None: s.flush()
            return
        cap = Text(s); cr = Text(s)
        for l in f['caps']: (cr if s.role(l, n) == 'credit' else cap).add([[t, st.replace('b', '')] for t, st in l['runs']])
        c = f.get('cap') or cap.html(); r = cr.html(); alt = f.get('alt') or re.sub('<.*?>', '', c) or ''
        if not alt: s.note('PICTURE without caption/alt, page', n, f['name'], [round(v) for v in f['rect']])
        if len(c) > 260 or '. . . .' in c.replace('\u00a0', ' '): s.note('LONG caption, a table or body text may have been swallowed, page', n, c[:70])
        if r: c += f' <span class="credit">({r})</span>'
        s.figs.append(f'<figure id="{f["name"].split(".")[0]}">{pre}\n<img src="../images/{f["name"]}" alt="{html.escape(alt)}"/>' + (f'\n<figcaption>{c.strip()}</figcaption>' if c.strip() else '') + '\n</figure>')
        if s.t is None: s.flush()
    # ---- output
    def write(s):
        c = s.c; D = []; P = {}
        wrap = {'verse': ('<blockquote class="verse">', '</blockquote>'), 'li': ('<ul>', '</ul>'), 'quote': ('<blockquote>', '</blockquote>'), 'index': ('<div class="index">', '</div>')}
        for i, x in enumerate(s.sec, 1):
            fn = f'c{i:02d}.xhtml'; o = []; pk = None
            X = x['out']; j = 1; ep = set()      # quotations with a source line right under the chapter title are epigraphs
            while j < len(X) and X[j][0] == 'quote':
                e = next((i for i in range(j, len(X)) if X[i][0] != 'quote' or 'class="attrib"' in X[i][1]), None)
                if e is None or X[e][0] != 'quote': break
                ep.add(j); j = e + 1
            for j, (k, h) in enumerate(X):
                nw = k != pk or j in ep or j - 1 >= 0 and ep and 'class="attrib"' in X[j - 1][1] and j <= max(ep) + 9
                if nw and pk in wrap: o.append(wrap[pk][1])
                if nw and k in wrap: o.append('<blockquote epub:type="epigraph" role="doc-epigraph" class="epigraph">' if j in ep else wrap[k][0])
                o.append(h.replace('\x00B\x00 ', '<br/>').replace('\x00B\x00', '<br/>')); pk = k
            if pk in wrap: o.append(wrap[pk][1])
            b = '\n'.join(o); N = collections.defaultdict(list)
            for j, q in enumerate(x['notes']): q['id'] = f'n{j + 1}'; N[q['num']].append(q)
            seen = C()
            def ref(m):
                v = int(m.group(1)); k = seen[v]; seen[v] += 1
                if k < len(N[v]): q = N[v][k]; q['ref'] = 1; return f'<a epub:type="noteref" role="doc-noteref" id="r{q["id"]}" href="#{q["id"]}"><sup>{v}</sup></a>'
                if N[v]: s.note('NOTE REF repeated, linked to the same note', fn, v); return f'<a epub:type="noteref" role="doc-noteref" href="#{N[v][-1]["id"]}"><sup>{v}</sup></a>'
                if v in s.bib: return f'<a href="c{s.bib[v]:02d}.xhtml#bib{v}"><sup>{v}</sup></a>'      # raised numbers of the references
                if not c.get('article') or x['notes']: s.note('NOTE REF without note', fn, v)
                return f'<sup>{v}</sup>'
            b = re.sub('(?<![^\\W_])([A-Z]|[ckm]?m)\x00R(\\d)\x00', r'\1<sup>\2</sup>', b)      # C², m²: not a note
            b = re.sub('\x00R(\\d+)\x00', ref, b)
            FN = []
            def fref(m):
                q = next((q for k in (0, 1, -1) for q in s.fn if q['n'] == int(m.group(1)) + k and q['sym'] == m.group(2) and 'id' not in q), None)
                if not q: s.note('FOOTNOTE mark without note', fn, 'page', m.group(1)); return m.group(2)
                q['id'] = f'f{len(FN) + 1}'; FN.append(q); return f'<a epub:type="noteref" role="doc-noteref" id="r{q["id"]}" href="#{q["id"]}">{q["sym"]}</a>'
            b = re.sub('\x00S(\\d+):(.*?)\x00', fref, b)
            if FN: b += '\n<section epub:type="footnotes" class="notes">\n<h2>' + esc(s.lab['footnotes']) + '</h2>\n' + ''.join(f'<p id="{q["id"]}">{q["sym"]} {q["t"].html()} <a role="doc-backlink" href="#r{q["id"]}">↩</a></p>\n' for q in FN) + '</section>'
            if x['notes']:
                b += '\n<section epub:type="endnotes" role="doc-endnotes" class="notes">\n<h2>' + esc(s.lab['notes']) + '</h2>\n'
                for q in x['notes']:
                    h = re.sub('\x00R(\\d+)\x00', r'<sup>\1</sup>', q['t'].html()); back = f' <a role="doc-backlink" href="#r{q["id"]}">↩</a>' if q.get('ref') else ''
                    if not back: s.note('NOTE without ref', fn, q['num'], 'page', q['n'])
                    b += f'<p id="{q["id"]}">{q["num"]}. {h}{back}</p>\n'
                b += '</section>'
            for a, z in c['text_fixes']:
                b, k = re.subn(a, z, b); 
                if k: s.note('fix applied', k, 'x', a[:40], 'in', fn)
            def pb(m): n = int(m.group(1)); P[n] = fn; v = s.label(n); return f'<span epub:type="pagebreak" role="doc-pagebreak" id="pg{v}" aria-label="{v}"></span>'
            for a, z in c.get('title_fixes', []): x['title'] = re.sub(a, z, x['title']); b = re.sub('(?<=<h1>).*?(?=</h1>)', lambda m: re.sub(a, z, m.group(0)), b)
            b = re.sub('\x00P(\\d+)\x00', pb, b); D.append([fn, x['title'], b, x['heads']])
        for q in s.fn:
            if 'id' not in q: s.note('FOOTNOTE without mark in the text, page', q['n'], q['t'].plain()[:60])
        lab = {s.label(n): f for n, f in P.items()}
        def ixl(m): return f'{m.group(1)}<a href="{lab[m.group(2)]}#pg{m.group(2)}">{m.group(2)}{m.group(3) or ""}</a>' if m.group(2) in lab else m.group(0)
        for q in D:
            q[2] = re.sub(r'(?m)^<p class="ix\d">.*$', lambda m: re.sub(r'([,;:”).] ?(?:<em>|<strong>)?)(\d{1,4})([–-]\d{1,4}|[–-] ?<em>\d{1,4}</em>)?(?= ?[,;<n]|[.:]?$|[.:](?: |<)| ill)', ixl, m.group(0)), q[2])
        s.links(D); word = s.lab['formula']; imgs = {}; raw = {q[0]: q[2] for q in D}
        if s.F:
            mimg = {}; mob = {f: s.F.fill(b, 'mobi', word, mimg) for f, b in raw.items()}
            for q in D: q[2] = re.sub(r'(?s)<(span|div) class="mml" hidden="hidden"[^>]*>.*?</\1>(?=<(?:span|div) class="(?:im )?nomml")', '', s.F.fill(q[2], 'epub', word, imgs))      # without MathML, for the comparison with the PDF
            for f, (it, k) in imgs.items(): s.F.picture(it, f'{s.out}/OEBPS/images/{f}', k)
        front = []
        if c['cover']:
            im = Image.open(c['cover']).convert('RGB'); im.save(f'{s.out}/OEBPS/images/cover.jpg', quality=92); front.append(['cover.xhtml', s.lab['cover'], f'<div class="cover"><img src="../images/cover.jpg" alt="{html.escape(s.lab["cover"] + ": " + c["title"])}"/></div>', []])
        au = [a for a in c['authors'] if a.strip()]; by = '<br/>'.join(map(esc, au)); front.append(['title.xhtml', s.lab['title_page'], f'<div class="titlepage"><h1>{esc(c["title"])}</h1>' + (f'<p class="subtitle">{esc(c["subtitle"])}</p>' if c['subtitle'] else '') + (f'<p>{esc(s.lab["edited_by"]) + "<br/>" if c["role"] == "edt" else ""}{by}</p>' if au else '') + f'<p>{esc(c["publisher"])}<br/>{esc(str(c.get("date_print") or c["date"]))}</p></div>', []])
        def extra(i, q):
            if 'page' not in q: return open(os.path.join(s.wd, q['file']), encoding='utf8').read()
            nm = s.render(q['page'], q.get('clip') or s.d[q['page']].rect, f'x{i}', 1, png=False); cp = q.get('caption')      # a whole PDF page as a picture: back cover
            return f'<h1>{esc(q["title"])}</h1>\n<figure>\n<img src="../images/{nm}" alt="{html.escape(q.get("alt") or cp or q["title"])}"/>' + (f'\n<figcaption>{esc(cp)}</figcaption>' if cp else '') + '\n</figure>'
        ed = [[f'x{i}.xhtml', q['title'], extra(i, q), []] for i, q in enumerate(c['extra_docs'], 1)]
        fr = [e for e, q in zip(ed, c['extra_docs']) if q.get('where', 'front') == 'front']; bk = [e for e, q in zip(ed, c['extra_docs']) if q.get('where') == 'back']
        toc = fr + D + bk; LC = esc(s.lab['contents']); con = f'<h1>{LC}</h1>\n<div class="contents">\n' + ''.join(f'<p class="c1"><a href="{f}">{esc(html.unescape(t))}</a></p>\n' + ''.join(f'<p class="c2"><a href="{f}#{i}">{esc(html.unescape(h))}</a></p>\n' for lv, i, h in H if lv == 2) for f, t, b, H in toc) + '</div>'
        docs = front + fr + [['contents.xhtml', s.lab['contents'], con, []]] + D + bk; lg = c['language']; T = lambda t: esc(html.unescape(t))
        def package(out, epub, docs, tag=''):
            ma = any('<math ' in q[2] for q in docs); lk = '\n<link rel="stylesheet" type="text/css" href="../css/math.css"/>' if ma else ''; here = os.path.dirname(os.path.abspath(__file__))
            for f, t, b, H in docs:
                open(f'{out}/OEBPS/text/{f}', 'w', encoding='utf8', newline='\n').write(f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lg}" xml:lang="{lg}">\n<head>\n<meta charset="utf-8"/>\n<title>{T(t)}</title>\n<link rel="stylesheet" type="text/css" href="../css/style.css"/>{lk}\n</head>\n<body>\n{b}\n</body>\n</html>\n')
            css = os.path.join(s.wd, 'style.css'); shutil.copy(css if os.path.exists(css) else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'style.css'), f'{out}/OEBPS/css/style.css')
            if ma: os.makedirs(f'{out}/OEBPS/fonts', exist_ok=True); shutil.copy(f'{here}/../assets/math.css', f'{out}/OEBPS/css'); shutil.copy(f'{here}/../assets/fonts/STIXTwoMath-Regular.woff2', f'{out}/OEBPS/fonts')
            nav = ''; ncx = ''; k = 0; order = [q for q in docs if q[0] != 'cover.xhtml']
            for f, t, b, H in order:
                k += 1; h2 = [(i, h) for lv, i, h in H if lv == 2]; nav += f'<li><a href="text/{f}">{T(t)}</a>' + ('<ol>' + ''.join(f'<li><a href="text/{f}#{i}">{T(h)}</a></li>' for i, h in h2) + '</ol>' if h2 else '') + '</li>\n'
                ncx += f'<navPoint id="n{k}" playOrder="{k}"><navLabel><text>{T(t)}</text></navLabel><content src="text/{f}"/>'
                for i, h in h2: k += 1; ncx += f'<navPoint id="n{k}" playOrder="{k}"><navLabel><text>{T(h)}</text></navLabel><content src="text/{f}#{i}"/></navPoint>'
                ncx += '</navPoint>\n'
            pl = ''.join(f'<li><a href="text/{P[n]}#pg{s.label(n)}">{s.label(n)}</a></li>\n' for n in sorted(P)); w = lambda p, t: open(f'{out}/{p}', 'w', encoding='utf8', newline='\n').write(t)
            w('OEBPS/nav.xhtml', f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{lg}" xml:lang="{lg}">\n<head><meta charset="utf-8"/><title>{LC}</title></head>\n<body>\n<nav epub:type="toc" id="toc"><h1>{LC}</h1><ol>\n{nav}</ol></nav>\n<nav epub:type="landmarks" hidden="hidden"><ol><li><a epub:type="toc" href="text/contents.xhtml">{LC}</a></li><li><a epub:type="bodymatter" href="text/{D[0][0]}">{esc(s.lab["start"])}</a></li></ol></nav>\n<nav epub:type="page-list" hidden="hidden"><ol>\n{pl}</ol></nav>\n</body></html>')
            uid = 'urn:uuid:' + str(uuid.uuid5(uuid.NAMESPACE_URL, f"{c['title']}|{c['authors']}|{c['revision']}{tag}"))   # bump revision so readers do not serve a cached copy
            w('OEBPS/toc.ncx', f'<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{esc(c["title"])}</text></docTitle><navMap>\n{ncx}</navMap></ncx>')
            man = ''.join(f'<item id="{f[:-6]}" href="text/{f}" media-type="application/xhtml+xml"{" properties=" + chr(34) + "mathml" + chr(34) if "<math " in b else ""}/>\n' for f, _, b, _ in docs)
            for f in sorted(os.listdir(f'{out}/OEBPS/images')): man += f'<item id="img-{f.replace(".", "-")}" href="images/{f}" media-type="image/{"png" if f.endswith("png") else "jpeg"}"{" properties=" + chr(34) + "cover-image" + chr(34) if f == "cover.jpg" else ""}/>\n'
            if ma: man += '<item id="mathcss" href="css/math.css" media-type="text/css"/>\n<item id="mathfont" href="fonts/STIXTwoMath-Regular.woff2" media-type="font/woff2"/>\n'
            cr = ''.join(f'<dc:creator id="a{i}">{esc(a)}</dc:creator><meta refines="#a{i}" property="role" scheme="marc:relators">{c["role"]}</meta>\n' for i, a in enumerate(au)); now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            w('OEBPS/content.opf', f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="{lg}">\n<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n<dc:identifier id="uid">{uid}</dc:identifier>\n<dc:title>{esc(c["title"] + (": " + c["subtitle"] if c["subtitle"] else ""))}</dc:title>\n{cr}<dc:language>{lg}</dc:language>\n' + (f'<dc:publisher>{esc(c["publisher"])}</dc:publisher>\n' if c['publisher'] else '') + (f'<dc:date>{c["date"]}</dc:date>\n' if c['date'] else '') + f'<meta property="dcterms:modified">{now}</meta>\n' + ('<meta name="cover" content="img-cover-jpg"/>\n' if c['cover'] else '') + f'</metadata>\n<manifest>\n<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>\n<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>\n<item id="css" href="css/style.css" media-type="text/css"/>\n{man}</manifest>\n<spine toc="ncx">\n' + ''.join(f'<itemref idref="{f[:-6]}"/>\n' for f, *_ in docs) + f'</spine>\n<guide>' + (f'<reference type="cover" title="{html.escape(s.lab["cover"])}" href="text/cover.xhtml"/>' if c['cover'] else '') + f'<reference type="toc" title="{html.escape(s.lab["contents"])}" href="text/contents.xhtml"/><reference type="text" title="{html.escape(s.lab["start"])}" href="text/{D[0][0]}"/></guide>\n</package>')
            w('META-INF/container.xml', '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
            ep = f'{s.wd}/{epub}'
            with zipfile.ZipFile(ep, 'w') as z:
                z.writestr(zipfile.ZipInfo('mimetype'), 'application/epub+zip')
                for r, _, fs in os.walk(out):
                    for f in sorted(fs): q = os.path.join(r, f); z.write(q, os.path.relpath(q, out).replace('\\', '/'), zipfile.ZIP_DEFLATED)
            return ep
        ed = lambda g: [[f, t, g(f) if f in raw else b, H] for f, t, b, H in docs]; mo = f'{s.wd}/out-mobi'; shutil.rmtree(mo, ignore_errors=True)
        if os.path.exists(f'{s.wd}/mobi-source.epub'): os.remove(f'{s.wd}/mobi-source.epub')
        if imgs:      # Kindle gets pictures of its own
            shutil.copytree(s.out, mo); [os.remove(f'{mo}/OEBPS/images/{f}') for f in imgs]
            for f, (it, k) in mimg.items(): s.F.picture(it, f'{mo}/OEBPS/images/{f}', k, True)
            E = ed(mob.get); ni = f'{mo}/OEBPS/images/'      # other PNGs (small grey figures) would become GIFs too
            for f in [f for f in os.listdir(ni) if f.endswith('.png')]:
                im = Image.open(ni + f).convert('RGBA'); bg = Image.new('RGBA', im.size, 'white'); bg.alpha_composite(im); bg.convert('RGB').save(ni + f[:-4] + '.jpg', quality=90); os.remove(ni + f)
                for q in E: q[2] = q[2].replace(f'images/{f}"', f'images/{f[:-4]}.jpg"')
            package(mo, 'mobi-source.epub', E)
        ep = package(s.out, 'book.epub', ed(lambda f: s.F.fill(raw[f], 'epub', word, {})) if s.F else docs)
        if not au: s.note('AUTHOR missing: take it from the title page')
        od = s.check_order(D)
        if s.F: s.formula_report(imgs)
        # ---- report: what was dropped or guessed, plus a character-level comparison with the PDF
        keep = C(); dropped = C()
        for n in range(c['start_page'], c['end_page'] + 1):
            if n in s.skipped: continue
            for l in s.P[n]:
                if l.get('running') or l.get('inpic') or not l['horiz'] or s.role(l, n) == 'skip':
                    if not NUM.match(text(l).strip()): dropped[('inpic' if l.get('inpic') else 'running' if l.get('running') else 'skip') + ': ' + text(l).strip()[:70]] += 1
                elif not l.get('nhead'): keep.update(ch for ch in text(l) + ''.join(s.F.items[int(i)]['chars'] for r in l['runs'] for i in re.findall('\x00M(\\d+)\x00', r[0]) if s.F.items[int(i)]['kind'] == 'inline') if ch.isalpha() and (ch not in 'ˆˇ' or not s.F))
        tx = re.sub(r'(<section epub:type="(?:foot|end)notes"[^>]*>\n)<h2>.*?</h2>', r'\1', ''.join(q[2] for q in D))      # our own headings are not in the PDF
        tx = html.unescape(re.sub('<[^>]+>', '', re.sub('<span class="eqno">.*?</span>', '', tx))); got = C(ch for ch in tx if ch.isalpha())
        a = keep - got; b = got - keep; head = [f'pages skipped: {s.skipped}', f'letters PDF {sum(keep.values())} EPUB {sum(got.values())} | only PDF {sum(a.values())} {dict(a.most_common(12))} | only EPUB {sum(b.values())} {dict(b.most_common(12))}',
            f'sections {len(D)}, headings {sum(len(q[3]) for q in D)}, pictures {len(s.img)}, notes {sum(len(x["notes"]) for x in s.sec)}, page anchors {len(P)}', od]
        tail = ['-- hyphens joined on a guess (check, move wrong ones to hyphen_keep): ' + ', '.join(sorted(s.hyph)), '-- dropped lines:'] + [f'{v}x {k}' for k, v in dropped.most_common()]
        open(f'{s.wd}/report.txt', 'w', encoding='utf8').write('\n'.join(head + s.rep + tail))
        kinds = C(re.match(r'[A-Za-z]+(?: [A-Z]+)?', r).group(0) for r in s.rep); print('\n'.join(head)); print(dict(kinds)); print('sections:'); [print('  ', q[0], q[1][:80], f'({len(q[2])})') for q in D]; print('->', ep, os.path.getsize(ep), '| details in report.txt')
    def check_order(s, D):
        """Order of the printed lines in the EPUB against their order in the PDF file itself (content stream), which does not
        depend on our sorting by place, so it also shows columns read across. Notes and captions move on purpose: left out."""
        L = []; at = 0; al = lambda t: ''.join(ch for ch in t.lower() if ch.isalpha())
        for n in range(s.c['start_page'], s.c['end_page'] + 1):
            if n in s.skipped: continue
            Q = [q for l in s.P[n] if l['horiz'] and not l.get('running') and not l.get('inpic') and s.role(l, n) not in ('skip', 'note', 'footnote', 'caption', 'credit', 'math') for q in l.get('parts', [l])]
            for q in sorted(Q, key=lambda q: q['seq']): t = al(text(q)); L.append((n, t, at, q)); at += len(t)
        X = al(html.unescape(re.sub('<[^>]+>', '', re.sub(r'(?s)<section epub:type="(?:foot|end)notes".*?</section>|<figure.*?</figure>|<span class="(?:im|eqno)">.*?</span>', '', '\n'.join(q[2] for q in D))))); F = []; lost = []
        for n, t, e, q in L:
            if len(t) < 12: continue           # too short to be told apart
            a, z = X.rfind(t, 0, e + len(t)), X.find(t, e); v = [k for k in (a, z) if k >= 0]
            if v: F.append((min(v, key=lambda k: abs(k - e)), n, t, q))
            else: lost.append((n, t))
        top = []; ix = []; pv = []             # longest run of lines in the right order; the others are out of place
        for i, (k, *_) in enumerate(F): j = bisect.bisect_right(top, k); pv.append(ix[j - 1] if j else -1); top[j:j + 1] = [k]; ix[j:j + 1] = [i]
        i = ix[-1] if ix else -1; good = set()
        while i >= 0: good.add(i); i = pv[i]
        ok = sorted(good); pg = collections.defaultdict(list); [pg[f[1]].append(f) for f in F]
        for i, (k, n, t, q) in enumerate(F):
            if i in good: continue
            j = bisect.bisect(ok, i); lo = F[ok[j - 1]][0] if j else 0; hi = F[ok[j]][0] if j < len(ok) else len(X)
            x = X.find(t, lo, hi)
            if x >= 0: good.add(i); F[i] = (x, n, t, q)      # a phrase that comes more than once: it is in its place too
        # a block stored elsewhere in the file but right by height, with nothing beside it: fine. Lines side by side (columns) are always reported
        E = sorted(range(len(F)), key=lambda i: F[i][0]); up = lambda i, j: (F[i][1], F[i][3]['y'] - 2) <= (F[j][1], F[j][3]['y']); j = 0
        beside = lambda i: any(o[3] is not F[i][3] and min(o[3]['bot'], F[i][3]['bot']) - max(o[3]['top'], F[i][3]['top']) > 2 for o in pg[F[i][1]])
        while j < len(E):
            if E[j] in good: j += 1; continue
            a = j
            while j < len(E) and E[j] not in good: j += 1
            if all(up(E[m - 1], E[m]) for m in range(max(1, a), min(j + 1, len(E)))): new = [i for i in E[a:j] if not beside(i)]; good.update(new)
        G = sorted(F, key=lambda f: f[0]); bad = collections.defaultdict(list); gone = collections.defaultdict(list)
        for i, (k, n, t, q) in enumerate(F):
            if i not in good: bad[n].append((k, text(q).strip()))
        for n, t in lost: gone[n].append(t)
        for n, v in bad.items(): o = next((f for f in reversed(G) if f[0] < v[0][0]), None); s.note('ORDER differs from the PDF file, page', n, f'{len(v)}x', repr(v[0][1][:45]), 'now stands after', f'page {o[1]} {text(o[3]).strip()[-45:]!r}' if o else 'nothing')
        for n, v in gone.items(): s.note('LINE not found whole, page', n, f'{len(v)}x', v[0][:50])
        return f'order: {len(F)} lines compared, {len(F) - len(good)} out of place on {len(bad)} pages, {len(lost)} not found whole'

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8'); a = sys.argv[1:]
    if a[0] == 'init': init(a[1], a[2], a[a.index('--cover') + 1] if '--cover' in a else None, '--article' in a)
    elif a[0] == 'styles': styles(a[1])
    elif a[0] == 'math': maths(a[1], a[a.index('--pages') + 1] if '--pages' in a else None, '--all' in a)
    else: b = Build(a[1]); b.flow(); b.write()
