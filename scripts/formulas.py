"""Formulas in typeset PDFs: finding them, keeping sub- and superscripts, pictures, MathML. Used by pdf2epub.py when book.json has
"math": true; without that key nothing here runs. Decisions of a person live in WORK/math.json (see references/config.md)."""
import os, re, json, html, unicodedata, collections
import xml.etree.ElementTree as ET
import pymupdf
from PIL import Image, ImageDraw, ImageFont
C = collections.Counter; esc = lambda t: html.escape(t, quote=False)
# fonts used for mathematics only; "math_fonts" in book.json adds more
FONTS = r'^(CMMI|CMSY|CMEX|CMBSY|CMMIB|MSAM|MSBM|EUFM|EUSM|EURM|LASY|RSFS|STMARY|WASY|ESINT|LMMATH|EUEX|MTMI|MTSY|MTEX|RMTMI|PXMI|PXSY|PXEX|TXMI|TXSY|TXEX|MATHPI|MATHEMATICALPI|ADVP[0-9]|EUCLID(MATH|SYMBOL|EXTRA))|MATH(?!ILDA)|^SYMBOL'
EXT = re.compile(r'^(CMEX|EUEX|MTEX|LASYEX|TXEX|PXEX|ESINT)', re.I)       # big operators and brackets: hang from their origin, rarely have a Unicode map
REL = set('=<>≤≥≪≫≈∼≃≅≡≠∝≐≜≲≳∈∉∋⊂⊆⊃⊇→↦⇒⇔←↔⟶∑∏∫∮√∇∂∞±∓×∪∩⊗⊕∧∨∀∃⩽⩾≺≻⪯⪰∥')
FUNC = set('sin cos tan cot sec csc sinh cosh tanh coth log exp lim sup inf max min det dim ker deg arg mod gcd ln lg diag rank sgn sign tr var cov if for all and or otherwise where when with on in cis am arc arg res const'.split())
NUMB = re.compile(r'^\(\s*(?:[A-Z]\.?)?\d{1,3}(?:[.\-–]\d{1,3})*[a-z]?[′\']*\s*\)$|^\(\s*[A-Z]\d{0,2}\s*\)$|^\(\s*[ivx]{1,5}\s*\)$')
EX = {}
for k, u in {'(': '00 10 12 20', ')': '01 11 13 21', '[': '02 14 22 68', ']': '03 15 23 69', '{': '08 1a 28 6e', '}': '09 1b 29 6f', '⟨': '0a 1c 2a 44', '⟩': '0b 1d 2b 45', '⌊': '04 16 24 6a', '⌋': '05 17 25 6b', '⌈': '06 18 26 6c', '⌉': '07 19 27 6d',
             '|': '0c', '‖': '0d', '∑': '50 58', '∏': '51 59', '∫': '52 5a', '∮': '48 49', '∐': '60 61', '⋃': '53 5b', '⋂': '54 5c', '⨆': '46 47', '⨀': '4a 4b', '⨁': '4c 4d', '⨂': '4e 4f', '⨄': '55 5d', '⋀': '56 5e', '⋁': '57 5f',
             '√': '70 71 72 73', 'ˆ': '62 63 64', '˜': '65 66 67'}.items():
    for h in u.split(): EX[int(h, 16)] = k
OPS = set('∑∏∫∮∐⋃⋂⨆⨀⨁⨂⨄⋀⋁')
ADV = {'¼': '=', 'þ': '+', 'ð': '(', 'Þ': ')', '½': '[', '\x01': '−', '\x02': '×', '\x03': '∗', '\x04': '±'}      # APS and Elsevier "AdvP" fonts pretend to be Latin-1
ACC = {'ˆ': '\u0302', '^': '\u0302', '˜': '\u0303', '~': '\u0303', '¯': '\u0304', '˙': '\u0307', '¨': '\u0308', '´': '\u0301', '`': '\u0300', 'ˇ': '\u030c', '˘': '\u0306', '˚': '\u030a', '˝': '\u030b', '⃗': '\u20d7'}
name = lambda f: re.sub(r'^[A-Z]{6}\+', '', f)

class Ch:
    """one printed character"""
    __slots__ = 'c x0 x1 y z f m st top bot k'.split()
    def __init__(s, c, x0, x1, y, z, f, m, st, top, bot, k): s.c, s.x0, s.x1, s.y, s.z, s.f, s.m, s.st, s.top, s.bot, s.k = c, x0, x1, y, z, f, m, st, top, bot, k
    cx = property(lambda s: (s.x0 + s.x1) / 2); cy = property(lambda s: s.y - .25 * s.z)

class Seg:
    """a run of characters on one baseline, with the small ones that belong to it"""
    def __init__(s, L):
        s.ch = L; q = [c for c in L if c.c.strip()] or L; big = max(c.z for c in q); w = C()
        for c in q: w[round(c.y, 1)] += (c.z > .87 * big)
        s.y = w.most_common(1)[0][0]; s.z = big; s.k = min(c.k for c in L); s.edges()
    def edges(s): q = [c for c in s.ch if c.c.strip()] or s.ch; s.x0 = min(c.x0 for c in q); s.x1 = max(c.x1 for c in q)
    def op(s): return all(c.c in OPS or '\x00' in c.c or EXT.match(c.f) for c in s.ch if c.c.strip() and c.z > .87 * s.z)
    def main(s): return [c for c in s.ch if c.z > .87 * s.z and abs(c.y - s.y) < .22 * s.z]
    def text(s): return ''.join(c.c for c in s.ch)

class Formulas:
    bars = []; bn = -1
    def __init__(s, d, cfg, wd):
        s.d = d; s.wd = wd; s.cfg = cfg; s.items = []; s.by = collections.defaultdict(list); s.rx = re.compile('|'.join([FONTS] + cfg.get('math_fonts', [])), re.I); s.memo = {}
        p = f'{wd}/math.json'; s.old = json.load(open(p, encoding='utf8')) if os.path.exists(p) else []; [o.setdefault('kind', 'display') for o in s.old]; s.used = set(); s.pix = (None, None); s.width = d[0].rect.width
        z = C()
        for n in range(0, len(d), max(1, len(d) // 15)):
            for b in d[n].get_text('dict')['blocks']:
                for l in b.get('lines', []):
                    for q in l['spans']:
                        if not s.ismath(q['font']): z[round(q['size'] * 2) / 2] += len(q['text'])
        s.bz = z.most_common(1)[0][0] if z else 10
    def ismath(s, f):
        if f not in s.memo: s.memo[f] = bool(s.rx.search(name(f)))
        return s.memo[f]
    # ------------------------------------------------------------ characters
    def chars(s, n):
        """-> characters by printed piece, plus rotated lines"""
        pg = s.d[n]; s.width = pg.rect.width; fl = pymupdf.TEXT_PRESERVE_WHITESPACE; raw = pg.get_text('rawdict', flags=fl)['blocks']; out = []; rot = []; codes = None
        if any(EXT.match(name(f[3])) or name(f[3]).startswith('AdvP') for f in pg.get_fonts()):      # characters without a Unicode map: ask for their codes
            key = lambda q, ch: (q['font'], round(ch['origin'][0], 1), round(ch['origin'][1], 1), round(ch['bbox'][2], 1))
            codes = {key(q, ch): ch['c'] for b in pg.get_text('rawdict', flags=fl | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE)['blocks'] for l in b.get('lines', []) for q in l['spans'] for ch in q['chars'] if ch['c'].strip()}
        k = 0; s.bars = []; s.bn = n
        for b in raw:
            for l in b.get('lines', []):
                L = []; k += 1; hz = abs(l['dir'][0]) > .9
                for q in l['spans']:
                    f = name(q['font']); m = s.ismath(q['font']); ex = bool(EXT.match(f)); adv = f.startswith('AdvP'); st = ''; z = q['size']
                    if q['flags'] & 2 or re.search(r'Ital|Obli|-It$|LtIt|\.I(\+|$)', f) or re.match(r'(CM|EU|LM|MT|PX|TX)MI', f, re.I): st += 'i'
                    if q['flags'] & 16 or re.search(r'Bold|Demi|Black|Heavy|-Bd|^CMBX|\.B(\+|$)', f): st += 'b'
                    for ch in q['chars']:
                        c = ch['c']; cd = codes.get(key(q, ch), c) if codes else c; y = ch['origin'][1]; x0, t0, x1, t1 = ch['bbox']
                        if ex:
                            c = EX.get(ord(cd), '�') if ord(cd) < 128 else c
                            if cd == ' ': c = ' '
                            y += {'5a': 1.36, '58': .95, '59': .95}.get(f'{ord(cd):x}', .75) * z if c not in 'ˆ˜' else 0      # hangs from its origin: down to the baseline of the line
                        elif adv and f.endswith('4C4E46') and c in 'fi':      # APS: the rule over a root is a row of letters
                            if x1 - x0 > .1: s.bars[-1:] = [(s.bars[-1][0], x1, y)] if s.bars and s.bars[-1][2] == y and abs(s.bars[-1][1] - x0) < 1 else s.bars[-1:] + [(x0, x1, y)]
                            continue
                        elif adv: c = {'p': '√', '\x01': '(', '\x03': ')'}.get(cd, c) if f.endswith('4C4E46') else {'f': '{', 'g': '}', '\x02': ']'}.get(cd, ADV.get(cd, c)) if f.endswith('4C4E74') else ADV.get(cd, c)
                        elif c == '=' and f.startswith('Adv') and any(name(o[3]) == 'AdvP4C4E74' for o in pg.get_fonts()): c = '/'      # its own = comes from the other font
                        elif 0x1d400 <= ord(c) <= 0x1d7ff: st = 'i' if 'ITALIC' in unicodedata.name(c, '') else st; c = unicodedata.normalize('NFKC', c)
                        elif '\ufb00' <= c <= '\ufb06' or c in '\u2126\u2206\u00b5': c = unicodedata.normalize('NFKC', c)
                        elif c == '\u00ad': c = '-'
                        if c == '√': t0 = ch['origin'][1]; y = t0 + (y - t0 if ex else .75 * z)      # its top is the rule over the root
                        L.append(Ch(' ' if c in '\t\u00a0' else c, x0, x1, y, z, f, m or ex, st, t0, t1, k))
                if hz and len(L) > 25 and not any(c.c == ' ' for c in L) and sum(b.x0 - a.x1 > .08 * a.z for a, b in zip(L, L[1:])) > 1:      # a line set so tight that MuPDF sees no spaces
                    L = [q for a, b in zip(L, L[1:] + L[-1:]) for q in [a] + [Ch(' ', a.x1, b.x0, a.y, a.z, a.f, a.m, a.st, a.top, a.bot, a.k)] * (b.x0 - a.x1 > .08 * a.z)]
                if any(c.c.strip() for c in L): (out if hz else rot).append(L)
        return out, rot
    # ------------------------------------------------------------ rows
    def stacked(s, a, b):
        """does one piece end with an index over which the next one starts (g with 2 above and t below)?"""
        a, b = sorted((a, b), key=lambda q: q.x0); e = a.x1; o = b.x0
        return e - o < 2.2 * a.z and (all(c.z < .87 * a.z for c in a.ch if c.x1 > o + 1 and c.c.strip()) and all(c.z < .87 * b.z for c in b.ch if c.x0 < e - 1 and c.c.strip()))
    def segs(s, P):
        """pieces -> segments: small characters go to the line they are raised above or lowered below, pieces of one row are joined"""
        S = [Seg(L) for L in P if L]; S.sort(key=lambda q: -q.z); again = True; W = s.width / 2; a = [q for q in S if q.x1 < W + 6 and q.x1 - q.x0 > .5 * W]; b = [q for q in S if q.x0 > W - 6 and q.x1 - q.x0 > .5 * W]
        gut = (sorted(q.x1 for q in a)[int(.9 * (len(a) - 1))] + C(round(q.x0) for q in b).most_common(1)[0][0]) / 2 if len(a) > 4 and len(b) > 4 else None      # never join across the gap between two columns
        while again:
            again = False; keep = []; wide = [q.y for q in S if gut and q.x0 < gut - 40 and q.x1 > gut + 40]
            grid = collections.defaultdict(list)
            for q in S:
                best = None
                for g in (int(q.y // 12) + e for e in (-1, 0, 1)):
                    for h in grid[g]:
                        d = q.y - h.y; gap = max(q.x0 - h.x1, h.x0 - q.x1)
                        if gut and gap > .5 * h.z and (q.x1 < gut < h.x0 or h.x1 < gut < q.x0) and not any(abs(y - q.y) < 1.6 * h.z for y in wide): continue
                        if h.z * .87 > q.z:
                            if -.85 * h.z < d < .5 * h.z and -.1 * h.z + h.x0 <= q.x0 and q.x0 - h.x1 < .35 * h.z: v = abs(d) + max(0, gap)
                            else: continue
                        elif abs(d) < (.45 * h.z if q.op() or h.op() else 2) and abs(h.z - q.z) < 3 and (-2.5 <= gap or q.op() or h.op() or s.stacked(h, q)) and gap < (3 if h.z > 1.1 * s.bz and re.fullmatch(r'[\dIVXA-H.]{1,6}', min(h, q, key=lambda o: o.x0).text().strip()) else 1.3) * h.z: v = abs(d) + max(0, gap) * .1
                        else: continue
                        if best is None or v < best[0]: best = v, h
                if best:
                    h = best[1]
                    if h.z * .87 <= q.z and abs(q.y - h.y) >= 2:      # a big operator: put it on the line
                        if h.op(): h, q = q, h; S_ = grid[int(q.y // 12)]; S_.remove(q); keep.remove(q); keep.append(h); grid[int(h.y // 12)].append(h)
                        dy = h.y - q.y
                        for c in q.ch: c.y += dy
                    h.ch += q.ch; h.k = min(h.k, q.k); h.edges(); again = True
                else: keep.append(q); grid[int(q.y // 12)].append(q)
            S = keep
        return S
    def words(s, q):
        M = set(map(id, q.main())); t = ''.join('\x01' if c.m or '\x00' in c.c else c.c if id(c) in M else '\x02' for c in inorder(q.ch)); W = re.findall(r'[^\W\d_]{2,}(?![^\W\d_]|\(|\x02)', t); r = [w for w in W if len(w) > 2 and w.lower() not in FUNC]      # f(...) and names with an index are functions, not words
        return len(W), len(r), sum(map(len, r)) / max(1, sum(c.c.strip() != '' for c in q.ch))
    def evidence(s, q):
        m = [c for c in q.ch if c.c.strip()]; k = sum(c.m for c in m)
        if re.fullmatch(r'[\d\W]+', q.text()) and not any(c.c in REL or c.c in '+−' or '\x00' in c.c for c in m): return False      # page numbers, codes
        return any(c.c in REL for c in m) or k > .4 * len(m) or k and any(c.c in '+−' for c in m)
    def columns(s, S, W):
        """-> [(left, right)] of the text columns"""
        L = [q for q in S if s.words(q)[0] >= 5 and abs(q.z - s.bz) < 1.6]; mid = W / 2; a = [q for q in L if q.x1 < mid + 6]; b = [q for q in L if q.x0 > mid - 6]
        G = [a, b] if len(a) > 5 and len(b) > 5 and len(L) - len(a) - len(b) < .3 * len(L) else [L]; o = []
        for g in G:
            if len(g) < 3: g = [q for q in S if q.x1 - q.x0 > 40] or S
            x = C(round(q.x0) for q in g); t = x.most_common(1)[0][1]; r = sorted(q.x1 for q in g); o.append((min(k for k, v in x.items() if v >= max(1, .35 * t)), r[int(.9 * (len(r) - 1))]))
        return o
    def rules(s, n):
        R = [(i['bbox'][0], i['bbox'][2], (i['bbox'][1] + i['bbox'][3]) / 2) for i in s.d[n].get_image_info() if i['bbox'][3] - i['bbox'][1] < 1.6 and i['bbox'][2] - i['bbox'][0] > 2]      # some programs draw rules as tiny pictures
        for x in s.d[n].get_drawings():
            for it in x['items']:
                if it[0] == 're': r = pymupdf.Rect(it[1])
                elif it[0] == 'l': r = pymupdf.Rect(min(it[1].x, it[2].x), min(it[1].y, it[2].y), max(it[1].x, it[2].x), max(it[1].y, it[2].y))
                else: continue
                if r.height < 1.6 and r.width > 2: R.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
        return R + (s.bars if s.bn == n else [])
    def ink(s, n):
        if s.pix[0] != n: p = s.d[n].get_pixmap(matrix=pymupdf.Matrix(3, 3), colorspace=pymupdf.csGRAY); s.pix = n, Image.frombytes('L', (p.width, p.height), p.samples)
        return s.pix[1]
    def box(s, n, r):
        """smallest box around the ink inside r"""
        x = pymupdf.Rect(r) & s.d[n].rect
        if x.is_empty: return None
        b = s.ink(n).crop([round(v * 3) for v in x]).point(lambda v: 255 if v < 200 else 0).getbbox(); return b and pymupdf.Rect(x.x0 + b[0] / 3, x.y0 + b[1] / 3, x.x0 + b[2] / 3, x.y0 + b[3] / 3)
    def band(s, n, x0, x1, y0, y1, a, b, gap):
        """grow [a, b] up and down to the next blank strip, inside y0..y1"""
        im = s.ink(n); X0, X1, Y0, Y1 = (max(0, round(v * 3)) for v in (x0, x1, y0, y1)); Y1 = min(Y1, im.height); X1 = min(X1, im.width)
        if X1 - X0 < 3 or Y1 - Y0 < 3: return a, b
        w = X1 - X0; D = im.crop((X0, Y0, X1, Y1)).tobytes(); on = [min(D[i * w:i * w + w]) < 200 for i in range(Y1 - Y0)]; g = max(1, round(gap * 3)); i = max(0, min(len(on) - 1, round(a * 3) - Y0)); j = max(i, min(len(on) - 1, round(b * 3) - Y0))
        t = i; e = 0; k = i
        while k > 0 and e < g:
            k -= 1
            if on[k]: t = k; e = 0
            else: e += 1
        u = j; e = 0; k = j
        while k < len(on) - 1 and e < g:
            k += 1
            if on[k]: u = k; e = 0
            else: e += 1
        return (t + Y0) / 3, (u + 1 + Y0) / 3
    # ------------------------------------------------------------ displayed formulas
    def displays(s, n, P, R):
        """-> [dict(clip, num)] formulas on lines of their own"""
        pg = s.d[n].rect; S = s.segs(s.inline(P, R)[0])      # with fractions and roots taken together, lines of text stay whole
        if not S or not any(s.evidence(q) for q in S): return []
        cols = s.columns(S, pg.width); z = s.bz; Z = [(a - 6, b + 6, y0 - 1, y1 + 1) for a, b, y0, y1 in zones([r for r in R if not any(abs(c.y - .3 * c.z - r[2]) < .35 * c.z and (0 <= r[0] - c.x1 < 8 or 0 <= c.x0 - r[1] < 8) for L in P for c in L if c.c.strip())])]      # a bar with something next to it is a fraction, not a table
        pic = [pymupdf.Rect(i['bbox']) for i in s.d[n].get_image_info() if i['bbox'][2] - i['bbox'][0] > 40]; out = []
        for i, (a, b) in enumerate(cols):
            lo = -1 if i == 0 else (cols[0][1] + a) / 2; hi = (b + cols[1][0]) / 2 if len(cols) > 1 and i == 0 else pg.width + 1; w = b - a
            Q = sorted([q for q in S if lo <= (q.x0 + q.x1) / 2 < hi], key=lambda q: (q.y, q.x0)); kind = {}
            num = [q for q in Q if NUMB.match(''.join(c.c for c in q.ch).strip()) and (q.x1 > b - 6 or q.x0 < a + 6)]
            pv = None
            for q in Q:
                an, wd, sh = s.words(q); ev = s.evidence(q); left = q.x0 - a; cen = abs(left - (b - q.x1)) < .12 * w and left > .8 * z; hasnum = any(abs(m.y - q.y) < 1.2 * z and m is not q for m in num)
                if q in num and any(o is not q and abs(o.y - q.y) < 1.5 * z and s.evidence(o) for o in Q): k = 'num'
                elif any(x0 < (q.x0 + q.x1) / 2 < x1 and y0 < q.y - .3 * q.z < y1 for x0, x1, y0, y1 in Z): k = 'prose'
                elif wd >= 5 or wd >= 3 and sh > .5 or wd > 3 and an > 5 and sh > .35: k = 'prose'
                elif left < 2 and an and any(o is not q and .5 * z < abs(o.y - q.y) < 1.42 * max(z, q.z) and o.x0 - a < 2 * z and s.words(o)[0] > 1 for o in Q): k = 'prose'      # set as tight as text
                elif left < 2 and q.x1 - q.x0 < .6 * w and pv and kind[id(pv)] == 'prose' and q.y - pv.y < 1.75 * z and pv.x1 > b - 3 and not hasnum: k = 'prose'      # last line of a paragraph
                elif left < 2 and q.x1 > b - 3 and pv and kind[id(pv)] == 'prose' and q.y - pv.y < 1.9 * z and pv.x1 > b - 3 and not hasnum: k = 'prose'      # a full line in the middle of a paragraph
                elif .8 * z < left < 2.6 * z and wd and an > 1 and q.x1 > b - 4 and any(o is not q and .5 * z < o.y - q.y < 1.42 * z and o.x0 - a < 2 and s.words(o)[1] for o in Q) and not hasnum: k = 'prose'      # first line of a paragraph
                elif left < 1.9 * z and an and not (ev and sh < .3 and (hasnum or cen or q.x1 - q.x0 > .7 * w and wd < 2)): k = 'prose'
                elif not ev and an and sh > .5: k = 'prose'
                elif ev and q.z > .8 * z and q.x1 - q.x0 > 1.2 * z: k = 'eq'
                else: k = 'part'
                kind[id(q)] = k; pv = q if k == 'prose' else pv
            again = True
            while again:      # what goes on in a line of text belongs to it
                again = False
                for q in Q:
                    if kind[id(q)] in ('eq', 'part') and q.z > .8 * z and any(kind[id(o)] == 'prose' and abs(o.y - q.y) < (.45 * z if q.op() else 2) and max(q.x0 - o.x1, o.x0 - q.x1) < 2.2 * z for o in Q): kind[id(q)] = 'prose'; again = True
            E = []
            for q in [q for q in Q if kind[id(q)] == 'eq']:
                same = [p for p in Q if kind[id(p)] == 'prose' and abs(p.y - q.y) < .9 * z]; xl = max([p.x1 + 1 for p in same if p.x1 <= q.x0 + 2] + [max(0, lo, a - 40)]); xr = min([p.x0 - 1 for p in same if p.x0 >= q.x1 - 2] + [hi - 3 if i == len(cols) - 1 else min(hi, b + 90)])
                for m in num:
                    if abs(m.y - q.y) < (3 if q.x1 < m.x0 + 2 or m.x1 < q.x0 + 2 else 1.2) * z: xl, xr = (max(xl, m.x1 + 2), xr) if m.x1 < q.x0 else (xl, min(xr, m.x0 - 2))
                top = max([p.y + .32 * p.z for p in Q if kind[id(p)] == 'prose' and p not in same and p.y < q.y] + [0]); bot = min([p.y - .78 * p.z for p in Q if kind[id(p)] == 'prose' and p not in same and p.y > q.y] + [pg.height])
                y0, y1 = s.band(n, xl, xr, top, bot, q.y - .5 * q.z, q.y - .1 * q.z, .42 * z); r = s.box(n, (xl, y0, xr, y1))
                if r is None or r.height > .45 * pg.height or any(abs(r & p) > .3 * abs(r) for p in pic): continue
                for o in [o for o in E if o['r'].intersects(r + (0, .5, 0, -.5))]: r = r | o['r']; E.remove(o)
                E.append(dict(r=r))
            for e in E:
                r = e['r']; m = [q for q in num if kind[id(q)] == 'num' and r.y0 - .5 * z < q.y - .3 * z < r.y1 + .5 * z]; e['num'] = ' '.join(re.sub(r'\s', '', q.text()) for q in m); e['nk'] = [c for q in m for c in q.ch]
                e['clip'] = r + (-1.5, -1.5, 1.5, 1.5); e['col'] = w; out.append(e)
        return out
    # ------------------------------------------------------------ fractions and roots inside a line
    def inline(s, P, R, n=None):
        """fractions and roots leave the pieces, one marker character stands in their place. With a page number they become formulas of the book"""
        S = s.segs([list(L) for L in P]); A = [c for L in P for c in L if c.c.strip()]; F = []; hs = {}; own = {id(c): q for q in S if q.z > .8 * s.bz for c in q.main() if c.c != '√' and c.c not in OPS}
        for x0, x1, y in sorted(R, key=lambda r: r[0] - r[1]):
            if x1 - x0 > 160 or any(f['x0'] - 1 <= x0 and x1 <= f['x1'] + 1 and f['y0'] - 2 < y < f['y1'] + 2 for f in F): continue
            H = [q for q in S if q.x0 - 2 * q.z < x0 < q.x1 + 2 * q.z and (x1 < q.x1 + 2 * q.z or any(abs(o.y - q.y) < 1 and 0 <= o.x0 - x1 < 2 * q.z for o in S)) and q.y - 1.3 * q.z < y < q.y + .05 * q.z and q.z > .8 * s.bz and hs.setdefault(id(q), s.words(q))[0]]
            if not H: continue
            h = min(H, key=lambda q: (abs(q.y - .3 * q.z - y) > .7 * q.z, max(q.x0 - x1, x0 - q.x1, 0), abs(q.y - .3 * q.z - y))); z = h.z; near = [c for c in A if x0 - 1 < c.cx < x1 + 1 and abs(c.cy - y) < 1.5 * z]
            rad = next((c for c in A if c.c == '√' and abs(c.x1 - x0) < 2.5 and abs(c.top - y) < 3), None); raised = y < h.y - .5 * z and not rad
            if rad: T = [c for c in near if y - 1 < c.cy < h.y + .5 * z and c is not rad] + [rad]; bx = rad.x0
            else:
                up = [c for c in near if y - .85 * z < c.y < y + 1 and c.cy < y]; dn = [c for c in near if c.cy > y and c.y < y + (1.2 if not raised else .8) * z and (c.z < .87 * z or c.y > y + .45 * z)]; bx = x0
                if not up or not dn or y > h.y - .1 * z or raised and any(c.z > .87 * z for c in up + dn) or max(c.x1 for c in up + dn) - min(c.x0 for c in up + dn) < .55 * (x1 - x0): continue
                T = up + dn; T += [c for c in A if c.c == '√' and c not in T and x0 - 1 < c.cx < x1 and y - z < c.top < y + z]
            T = [c for c in T if id(c) not in own or own[id(c)] is h or own[id(c)].x1 - own[id(c)].x0 < x1 - x0 + 3 * z]      # not the letters of the lines above and below
            if len(T) < 2: continue
            F.append(dict(x0=bx, x1=x1, y0=min(y - 1, min(c.y - .75 * c.z for c in T)), y1=max(c.y + .25 * c.z for c in T), T=T, h=h, up=raised, R=[r for r in R if bx - 1 <= r[0] and r[1] <= x1 + 1 and abs(r[2] - y) < 2 * z]))
        gone = set()
        for f in F:
            T = f['T'] = [c for c in f['T'] if id(c) not in gone]; h = f['h']; i = 0
            if len(T) < 2: continue
            if n is not None:
                it = s.item(n, 'inline', pymupdf.Rect(f['x0'], f['y0'], f['x1'], f['y1']) + (-1, -1, 1, 1), chars(T), ''); i = it['i']; it['html'], it['draft'] = linear(T, f['R'])
                if it.get('skip'): continue
            gone |= set(map(id, T)); b = max(h.main(), key=lambda c: not c.m); z, y = (.7 * h.z, h.y - .4 * h.z) if f['up'] else (h.z, h.y)
            P = P + [[Ch(f'\x00M{i}\x00', f['x0'], f['x1'], y, z, b.f, True, '', b.top, b.bot, min(c.k for c in T))]]
        return [L for L in ([c for c in L if id(c) not in gone] for L in P) if any(c.c.strip() for c in L)], F
    def item(s, n, kind, clip, chs, num, **kw):
        """a formula, joined with what math.json says about the same place"""
        r = pymupdf.Rect(clip); o = next((o for o in s.old if o['page'] == n and o['kind'] == kind and id(o) not in s.used and abs(pymupdf.Rect(o['clip']) & r) > .6 * max(abs(r), abs(pymupdf.Rect(o['clip'])))), None)
        it = dict(id=f'p{n}-{round(r.y0)}-{round(r.x0)}', page=n, kind=kind, clip=[round(v, 1) for v in r], num=num, chars=chs, tex='', **kw); it['i'] = len(s.items)
        if o: s.used.add(id(o)); it.update({k: v for k, v in o.items() if k in ('id', 'tex', 'skip', 'checked') or k == 'num' and v})
        s.items.append(it); s.by[n].append(it); return it
    # ------------------------------------------------------------ the page as lines for pdf2epub
    def lines(s, n):
        P, rot = s.chars(n); R = s.rules(n); out = []
        D = [dict(clip=pymupdf.Rect(o['clip']), num=o.get('num', ''), nk=[c for L in P if o.get('num') and ''.join(c.c for c in L).strip() == o['num'] and o['clip'][1] - 3 < L[0].cy < o['clip'][3] + 3 for c in L], col=None, o=o) for o in s.old if o.get('manual') and o['page'] == n and not o.get('skip')]; hand = [d['clip'] for d in D]
        D += [e for e in s.displays(n, P, R) if not any(abs(h & e['clip']) > .3 * min(abs(h), abs(e['clip'])) for h in hand)]
        for e in D:
            r = e['clip']; T = [c for L in P for c in L if c.x0 >= r.x0 - 2 and c.x1 <= r.x1 + 2 and r.y0 - 1 < c.cy < r.y1 + 1]; it = s.item(n, 'display', r, chars(T), e['num'])
            if 'o' in e: it.update(e['o']); s.used.add(id(e['o'])); it['chars'] = chars(T)
            if it.get('skip'): continue
            ids = set(map(id, T + e['nk'])); P = [[c for c in L if id(c) not in ids] for L in P]; it['col'] = e['col']; it['words'] = len(re.findall(r'[^\W\d_]{4,}', ''.join('\x01' if c.m else c.c for c in sorted(T, key=lambda c: (round(c.y), c.x0)))))
            out.append(dict(seq=min((c.k for c in T), default=0), y=(r.y0 + r.y1) / 2, x0=r.x0, x1=r.x1, top=r.y0, bot=r.y1, font='formula', size=s.bz, runs=[[f'\x00M{it["i"]}\x00', '']], horiz=True, role='math', eq=it))
        P = [L for L in P if any(c.c.strip() for c in L)]; P = s.inline(P, R, n)[0]
        for q in s.segs(P): out.append(s.line(q))
        for L in rot: b = L[0]; out.append(dict(seq=b.k, y=b.y, x0=min(c.x0 for c in L), x1=max(c.x1 for c in L), top=min(c.top for c in L), bot=max(c.bot for c in L), font=b.f, size=round(b.z * 2) / 2, runs=[[''.join(c.c for c in L), '']], horiz=False))
        s.pix = (None, None); out.sort(key=lambda l: (l['y'], l['x0']))
        for l in out: l['own'] = {**l, 'runs': [list(r) for r in l['runs']]}
        return out
    def line(s, q):
        """characters of a segment -> runs with style letters: s raised number (maybe a note), p raised, q lowered, c small capitals, i, b"""
        A = accents(inorder(q.ch), q.z); mn = {id(c) for c in A if c.z > .87 * q.z and abs(c.y - q.y) < .22 * q.z}; w = C()
        for c in A:
            if id(c) in mn and c.c.strip() and not c.m: w[c.f, round(c.z * 2) / 2] += 1
        (f, z), _ = w.most_common(1)[0] if w else ((q.ch[0].f if not q.ch[0].m else 'formula-text', round(q.z * 2) / 2), 0)
        runs = []; low = []; up = []; end = None
        def put(t, st):
            if runs and runs[-1][1] == st: runs[-1][0] += t
            else: runs.append([t, st])
        def flush():
            nonlocal low, up
            if low: put(''.join(c.c for c in low), 'q' + ('i' if all('i' in c.st or not c.c[:1].isalpha() for c in low) and any(c.c[:1].isalpha() for c in low) else ''))
            if up:
                t = ''.join(c.c for c in up); b = next((c for c in reversed(A) if id(c) in mn and c.c.strip() and c.x0 < up[0].x0 - .1), None); pr = next((c for c in reversed(A) if b and id(c) in mn and c.c.strip() and c.x0 < b.x0 - .1), None)
                ma = any(c.m for c in up) or bool(low) or b is not None and (b.m or b.c.isdigit() or b.c in ')]|}' and pr is not None and (pr.m or pr.c.isdigit()) or b.c in 'Ω∆Δ' or b.c.isalpha() and 'i' in b.st and (pr is None or b.x0 - pr.x1 > .12 * q.z) and not re.search(r'It', f))
                put(t, 's' if not ma and re.fullmatch(r'\s*[\d*†‡§,–\-]+\s*', t) else 'p' + ('i' if all('i' in c.st or not c.c[:1].isalpha() for c in up) and any(c.c[:1].isalpha() for c in up) else ''))
            low = []; up = []
        for c in A:
            sp = not c.c.strip(); off = q.y - c.y; small = c.z < .87 * q.z
            if not sp and small and off > .12 * q.z or not sp and not small and off > .22 * q.z: up.append(c); end = max(end or 0, c.x1); continue
            if not sp and small and off < -.05 * q.z or not sp and off < -.22 * q.z: low.append(c); end = max(end or 0, c.x1); continue
            if sp and (low or up): continue
            flush(); last = runs[-1][0][-1:] if runs else ' '
            if sp:
                if last != ' ': put(' ', runs[-1][1].translate({ord(k): None for k in 'spq'}))
                continue
            if end is not None and c.x0 - end > .19 * q.z and last != ' ': put(' ', '' if runs[-1][1][:1] in ('s', 'p', 'q') else runs[-1][1])
            st = c.st if c.c[:1].isalpha() or not c.m else c.st.replace('i', '')
            if small and c.c.isupper() and q.z < 14: st += 'c'
            put(c.c, st); end = max(end or 0, c.x1)
        flush(); m = q.main() or q.ch
        return dict(seq=q.k, y=q.y, x0=q.x0, x1=q.x1, top=min(c.top for c in m), bot=max(c.bot for c in m), font=f, size=z, runs=runs or [['', '']], horiz=True)
    # ------------------------------------------------------------ output
    def count(s):
        I = [i for i in s.items if not i.get('skip')]; D = [i for i in I if i['kind'] == 'display']; return len(D), sum(bool(i['tex']) for i in D), len(I) - len(D), len({i['page'] for i in D})
    def ml(s, it):
        """MathML of a formula or None; the reason goes to it['bad']"""
        if 'mml' in it: return it['mml']
        tex = it['tex'] or it.get('draft', ''); it['mml'] = None; it.pop('bad', None)
        if not tex: return None
        m, bad = mathml(tex, it['kind'] == 'display')
        if m and it['kind'] == 'display':
            a, b = norm(it['chars']), norm(''.join(ET.fromstring(m).itertext()), m.count('<msqrt') + m.count('<mroot')); x = a - b; y = b - a
            if (x or y) and not it.get('checked'): bad = 'only in the PDF: ' + ' '.join(x.elements()) + ' | only in the transcript: ' + ' '.join(y.elements())
        if bad: it['bad'] = bad; return None
        it['mml'] = m; return m
    def picture(s, it, path):
        """black on white, as wide as it would be on a page 20 letters (em) wide, so that it is as big as the text on a phone"""
        r = pymupdf.Rect(it['clip']); full = max(r.width, 20 * s.bz); z = min(1000 / (20 * s.bz), 1900 / full); p = s.d[it['page']].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r, colorspace=pymupdf.csGRAY)
        g = Image.frombytes('L', (p.width, p.height), p.samples).point(lambda v: min(15, (v + 8) // 17)); w = max(p.width, round(full * z)); im = Image.new('P', (w, p.height), 16); im.putpalette([v for k in range(16) for v in [k * 17] * 3] + [255] * 3)
        q = Image.frombytes('P', g.size, g.tobytes()); im.paste(q, ((w - p.width) // 2, 0)); im.save(path, optimize=True, transparency=16); return im.size
    def fill(s, b, mode, word, imgs):
        """markers in the finished HTML -> pictures or MathML"""
        def one(m):
            it = s.items[int(m.group(1))]; mm = s.ml(it) if mode == 'mathml' else None
            if it['kind'] == 'inline': return mm or f'<span class="im">{it["html"]}</span>'
            a = f' id="{it["anchor"]}"' if it.get('anchor') else ''; no = f' <span class="eqno">{esc(it["num"])}</span>' if it['num'] else ''
            if mm: return f'<div class="eq"{a}>{mm}{no}</div>'
            f = f'f{it["id"]}.png'; imgs[f] = it; alt = it['tex'] or (word + ' ' + it['num']).strip(); return f'<div class="eq"{a}><img src="../images/{f}" alt="{html.escape(alt)}"/>{no}</div>'
        return re.sub('\x00M(\\d+)\x00', one, b)
    def anchors(s):
        seen = set(); s.link = {}
        for it in s.items:
            if it.get('skip') or it['kind'] != 'display' or not it['num']: continue
            for q in it['num'].split():
                k = q.strip('()'); a = 'eq-' + re.sub(r'[^A-Za-z0-9.]', '-', k)
                if a in seen: s.link.pop(k, None); continue      # numbering starts again in every chapter: such a number leads nowhere for sure
                seen.add(a); it.setdefault('anchor', a); s.link[k] = it['anchor']
    def save(s):
        keep = [o for o in s.old if id(o) not in s.used and (o.get('tex') or o.get('manual') or o.get('skip'))]; L = [{k: v for k, v in it.items() if k in ('id', 'page', 'kind', 'clip', 'num', 'chars', 'draft', 'tex', 'skip', 'checked', 'manual')} for it in s.items] + keep; L.sort(key=lambda i: (i['page'], i['clip'][1]))
        t = '[\n' + ',\n'.join(json.dumps(i, ensure_ascii=False) for i in L) + '\n]\n'; open(f'{s.wd}/math.json', 'w', encoding='utf8').write(t); return len(keep)
    def sheets(s, items, per=14):
        """numbered pictures of formulas, for reading: WORK/math/sheet-01.png ..."""
        os.makedirs(f'{s.wd}/math', exist_ok=True); [os.remove(f'{s.wd}/math/{f}') for f in os.listdir(f'{s.wd}/math') if f.startswith('sheet-')]; font = ImageFont.load_default(15); o = []
        for k in range(0, len(items), per):
            G = []
            for it in items[k:k + per]: r = pymupdf.Rect(it['clip']); z = min(2.6, 1080 / r.width); p = s.d[it['page']].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r); G.append((it, Image.frombytes('RGB', (p.width, p.height), p.samples)))
            im = Image.new('RGB', (1100, sum(g.height + 34 for _, g in G)), 'white'); d = ImageDraw.Draw(im); y = 0
            for it, g in G: d.text((6, y + 4), it['id'] + '  ' + it['num'].encode('latin1', 'replace').decode('latin1'), fill=(200, 0, 0), font=font); im.paste(g, (10, y + 24)); y += g.height + 34; d.line((0, y - 4, 1100, y - 4), fill=(210, 210, 210))
            f = f'{s.wd}/math/sheet-{k // per + 1:02d}.png'; im.save(f); o.append(f)
        return o
    def pages(s, N, path):
        """pages with the formulas framed: red = display, blue = fraction or root inside a line"""
        G = []
        for n in N:
            p = s.d[n].get_pixmap(dpi=90); im = Image.frombytes('RGB', (p.width, p.height), p.samples); d = ImageDraw.Draw(im); d.text((8, 8), f'page {n}', fill=(200, 0, 0), font=ImageFont.load_default(15))
            for it in s.by[n]:
                if not it.get('skip'): d.rectangle([v * 1.25 for v in it['clip']], outline=(220, 0, 0) if it['kind'] == 'display' else (0, 60, 220), width=1)
            G.append(im)
        o = Image.new('RGB', (sum(i.width for i in G), max(i.height for i in G)), 'white'); x = 0
        for i in G: o.paste(i, (x, 0)); x += i.width
        o.save(path); return path

def share(pdf):
    """part of the pages (a sample) that have formulas"""
    d = pymupdf.open(pdf); rx = re.compile(FONTS, re.I); N = range(0, len(d), max(1, len(d) // 40)); k = 0
    for n in N:
        m = sum(len(q['text'].strip()) if rx.search(name(q['font'])) else sum(c in REL and c not in '<>=±×' or 0x1d400 <= ord(c) <= 0x1d7ff for c in q['text']) for b in d[n].get_text('dict')['blocks'] for l in b.get('lines', []) for q in l['spans']); k += m > 8
    return k / max(1, len(N))
def zones(R):
    """tables and algorithms between rules of one length: (x0, x1, y0, y1)"""
    g = []
    for a, b, y in sorted(R, key=lambda r: r[2]):
        if b - a < 90: continue
        q = next((q for q in g if abs(q[0] - a) < 3 and abs(q[1] - b) < 3), None)
        if q: q[2].append(y)
        else: g.append((a, b, [y]))
    return [(a, b, Y[0], Y[-1]) for a, b, Y in g if len({round(y / 3) for y in Y}) > 2]
def tables(d):
    out = []
    for n in range(len(d)):
        F = Formulas.__new__(Formulas); F.d = d
        for a, b, y0, y1 in zones(F.rules(n)):
            r = pymupdf.Rect(a - 2, y0 - 2, b + 2, y1 + 2); t = d[n].get_text('text', clip=r)
            if 20 < r.height < .8 * d[n].rect.height and len(t.split()) > 5 and not any(abs(pymupdf.Rect(x['bbox']) & r) > .3 * abs(r) for x in d[n].get_image_info()): out.append((n, r))
    return out
def accents(L, z):
    """an accent printed over a letter -> one character: ´e -> é, ˆm -> m with a hat"""
    out = list(L)
    for a in L:
        if a.c not in ACC: continue
        b = min((c for c in out if c.c not in ACC and c.c[0].isalpha() and abs(c.cx - a.cx) < .32 * c.z and -.1 * c.z < c.y - a.y < .55 * c.z and .6 * a.z < c.z < 1.5 * a.z), key=lambda c: (c.z < .87 * z, abs(c.cx - a.cx)), default=None)
        if b is None: continue
        q = Ch(unicodedata.normalize('NFC', b.c + ACC[a.c]), b.x0, b.x1, b.y, b.z, b.f, b.m, b.st, b.top, b.bot, b.k)
        out = [q if c is b else c for c in out if c is not a]
    return out
def inorder(L):
    """left to right, but characters of one piece keep their order (the parts of a ligature overlap the next letter)"""
    mx = {}; K = []
    for i, c in enumerate(L): k = (c.k, '\x00' in c.c); x = mx[k] = max(mx.get(k, -1e9), c.x0); K.append((x, c.k, i, c))
    return [k[3] for k in sorted(K, key=lambda k: k[:3])]
def chars(L): return ''.join(c.c for c in L if c.c.strip() and '\x00' not in c.c)
BR = set('()[]{}|‖∣∥⟨⟩〈〉⌊⌋⌈⌉/\\�.,;:')
SAME = {'ϵ': 'ε', 'ϕ': 'φ', 'ϑ': 'θ', 'ϱ': 'ρ', 'ϖ': 'π', 'ς': 'σ', '-': '−', '–': '−', '*': '∗', '⋆': '∗', '′': "'", '’': "'", '∼': '~', '˜': '~', '∆': 'Δ', '△': 'Δ', '⋯': '…', '⋅': '·', '∣': '|', 'ℓ': 'l', '⩽': '≤', '⩾': '≥', '\u2062': '', '\u2061': '', '\u2063': '', '\u200b': '', 'ı': 'i', 'ȷ': 'j', '∖': '\\', '⟶': '→', '⟵': '←', '⟹': '⇒', '⟺': '⇔', '∅': '⌀', '◦': '∘', '•': '∙'}
def norm(t, roots=0):
    """characters that must agree between print and transcript. Brackets, dots and accents are left out: big ones have no Unicode in the PDF"""
    t = unicodedata.normalize('NFKD', t.replace('…', '').replace('⋯', '').replace('⋮', '').replace('⋱', '').replace('·', '').replace('⋅', '')); o = C()
    for c in t:
        c = SAME.get(c, c); c = unicodedata.normalize('NFKC', c)
        if c and c.strip() and c not in BR and c not in '.·…' and not unicodedata.combining(c) and c not in ACC and c not in '¯˙¨ˆ˜´`ˇ' and unicodedata.category(c)[0] != 'C': o[c] += 1
    if roots: o['√'] += roots
    return o
def mathml(tex, display):
    """-> (MathML, None) or (None, reason)"""
    try: from latex2mathml.converter import convert
    except ImportError: return None, 'latex2mathml is missing - run setup.sh again'
    t = re.sub(r'\\begin\{(aligned|align\*?|split)\}', r'\\begin{array}{rlrlrl}', tex); t = re.sub(r'\\end\{(aligned|align\*?|split)\}', r'\\end{array}', t); t = re.sub(r'\\begin\{gather(ed|\*)?\}', r'\\begin{array}{c}', t); t = re.sub(r'\\end\{gather(ed|\*)?\}', r'\\end{array}', t)
    t = re.sub(r'\\(nonumber|notag|displaystyle|textstyle|label\{.*?\}|tag\{.*?\})', '', t)
    try: m = convert(t, display='block' if display else 'inline')
    except Exception as e: return None, f'TeX not understood: {type(e).__name__} {e}'
    m = re.sub(r'<mi>([^\w<>&\s]|&#x0*2[12][0-9A-F]{2};)</mi>', lambda k: k.group(0) if unicodedata.category(html.unescape(k.group(1)))[0] == 'L' or html.unescape(k.group(1)) == '∞' else f'<mo>{k.group(1)}</mo>', m)
    try: x = ET.fromstring(m)
    except ET.ParseError as e: return None, f'TeX not understood, broken MathML: {e}'
    if '\\' in re.sub(r'\\setminus|\\backslash', '', ''.join(x.itertext())): return None, 'TeX command not known: ' + ' '.join(re.findall(r'\\\w*', ''.join(x.itertext()))[:4])
    return m.replace('<math ', f'<math alttext="{html.escape(tex)}" ', 1), None
TEXC = {'−': '-', '∗': '*', '∥': r'\|', '‖': r'\|', '{': r'\{', '}': r'\}', '%': r'\%', '&': r'\&', '#': r'\#', '√': r'\surd ', '�': ''}
def linear(L, R):
    """a small formula from the places of its characters -> (HTML in one line, TeX). R = rules (x0, x1, y)"""
    L = [c for c in L if c.c.strip()]
    if not L: return '', ''
    for r in sorted(R, key=lambda r: r[0] - r[1]):
        x0, x1, y = r; rad = next((c for c in L if c.c == '√' and abs(c.x1 - x0) < 2.5), None); In = [c for c in L if x0 - 1 < c.cx < x1 + 1 and c is not rad]; Rr = [q for q in R if q is not r]
        le = [c for c in L if c.cx <= (rad.x0 if rad else x0 - 1) and c is not rad]; ri = [c for c in L if c.cx >= x1 + 1]
        if rad and In: a = linear(In, [q for q in Rr if q[2] > y]); mid = f'√({a[0]})' if len(In) > 1 else f'√{a[0]}', r'\sqrt{%s}' % a[1]
        else:
            up = [c for c in In if c.cy < y]; dn = [c for c in In if c.cy >= y]
            if not up or not dn: continue
            p, q = linear(up, [k for k in Rr if k[2] < y]), linear(dn, [k for k in Rr if k[2] > y]); w = lambda t, k: f'({t})' if len(k) > 1 and not re.fullmatch(r'[\d.]+|(<em>)?\w(</em>)?(<su[bp]>[^+−]*</su[bp]>)*|√\([^()]*\)|√.*', t) else t
            mid = f'{w(p[0], up)}/{w(q[0], dn)}', r'\frac{%s}{%s}' % (p[1], q[1])
        f = [q for q in Rr if q[1] <= x0 + 1]; g = [q for q in Rr if q[0] >= x1 - 1]; a, b = linear(le, f), linear(ri, g); return a[0] + mid[0] + b[0], a[1] + mid[1] + b[1]
    z = max(c.z for c in L); b = C(round(c.y, 1) for c in L if c.z > .87 * z).most_common(1)[0][0]; H = T = ''; lo = []; up = []
    def flush():
        nonlocal H, T, lo, up
        for k, h, t in ((lo, 'sub', '_'), (up, 'sup', '^')):
            if k: q = linear(k, []); H += f'<{h}>{q[0]}</{h}>'; T += f'{t}{{{q[1]}}}'
        lo = []; up = []
    for c in accents(sorted(L, key=lambda c: c.x0), z):
        d = b - c.y; sm = c.z < .87 * z
        if sm and d > .1 * z or d > .25 * z: up.append(c); continue
        if sm and d < -.03 * z or d < -.25 * z: lo.append(c); continue
        flush(); k = unicodedata.normalize('NFD', c.c); a = {'\u0302': r'\hat', '\u0303': r'\tilde', '\u0304': r'\bar', '\u0307': r'\dot', '\u0308': r'\ddot', '\u20d7': r'\vec'}.get(k[1:2]); H += f'<em>{esc(c.c)}</em>' if 'i' in c.st and c.c[0].isalpha() else esc(c.c); T += f'{a}{{{k[0]}}}' if a else TEXC.get(c.c, c.c)
    flush(); return H.replace('</em><em>', ''), T
